"""Local project auditor and verified cleaner-alternative recommender."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from boycott_claude.collectors.references import (
    inspect_doc_content,
    inspect_mcp_content,
    inspect_workflow_content,
    scan_tree_for_claude_artifacts,
)
from boycott_claude.config import ALTERNATIVES_FILE, DATA_DIR_NAME
from boycott_claude.github_client import GitHubClient
from boycott_claude.manifests import (
    IGNORED_DIRS,
    normalize_package_name,
    scan_local_project_manifests,
)
from boycott_claude.models import ReferencesEvidence, RepoReport
from boycott_claude.pipeline import score_repository
from boycott_claude.registries import (
    RegistryClient,
    load_anthropic_packages,
    match_anthropic_package,
)
from boycott_claude.scoring import grade_for_score, noisy_or, score_references


@dataclass
class AlternativeSuggestion:
    repo: str
    score: int | None
    grade: str | None
    category: str
    source: str  # "curated" | "category_index"


@dataclass
class AuditedDependency:
    ecosystem: str
    name: str
    scope: str
    is_transitive: bool
    manifest_path: str
    status: str  # "anthropic_sdk" | "indexed" | "live_scored" | "unindexed"
    repo: str | None = None
    score: int | None = None
    grade: str | None = None
    penalty: int = 0
    reasons: list[str] = field(default_factory=list)
    alternatives: list[AlternativeSuggestion] = field(default_factory=list)


@dataclass
class AuditResult:
    project_path: str
    project_score: int
    project_grade: str
    project_label: str
    manifests_scanned: list[str]
    total_dependencies: int
    flagged_dependencies: list[AuditedDependency]
    unindexed_direct_dependencies: list[str]
    local_references_penalty: int
    local_references_reasons: list[str]
    newly_scored_reports: list[RepoReport] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["newly_scored_reports"] = [r.repo for r in self.newly_scored_reports]
        return data


def load_alternatives_catalog(index_root: Path) -> dict[str, Any]:
    path = index_root / DATA_DIR_NAME / ALTERNATIVES_FILE
    if not path.exists():
        return {"schema_version": 1, "categories": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def find_alternatives(
    target_repo: str | None,
    *,
    target_score: int | None,
    reports_by_slug: dict[str, RepoReport],
    alternatives_catalog: dict[str, Any],
    min_alternative_score: int = 60,
) -> list[AlternativeSuggestion]:
    """
    Return verified higher-score (cleaner) open-source alternatives for a repo.

    Only uses explicitly curated functional peer groups from `data/alternatives.json`
    (human- or agent-curated) so unrelated repos sharing a programming language are
    never suggested as replacements. Never recommends another D/F-tier repo
    (`score < min_alternative_score`) as a viable alternative.
    """
    if not target_repo:
        return []
    target_l = target_repo.lower()
    target_report = reports_by_slug.get(target_l)
    baseline = target_score if target_score is not None else (
        target_report.scores.score if target_report else 0
    )

    curated_cats = alternatives_catalog.get("categories") or {}
    matched_categories: set[str] = set()

    for cat_name, repos in curated_cats.items():
        if isinstance(repos, list) and any(str(r).lower() == target_l for r in repos):
            matched_categories.add(str(cat_name))

    if target_report:
        for cat in target_report.categories:
            if cat in curated_cats and not str(cat).startswith("lang-"):
                matched_categories.add(str(cat))

    suggestions: dict[str, AlternativeSuggestion] = {}

    for cat in sorted(matched_categories):
        for cand in curated_cats.get(cat, []):
            cand_slug = str(cand)
            if cand_slug.lower() == target_l:
                continue
            cand_rep = reports_by_slug.get(cand_slug.lower())
            if cand_rep is not None:
                if cand_rep.scores.score <= baseline or cand_rep.scores.score < min_alternative_score:
                    continue
                suggestions[cand_slug.lower()] = AlternativeSuggestion(
                    repo=cand_rep.repo,
                    score=cand_rep.scores.score,
                    grade=cand_rep.scores.grade,
                    category=cat,
                    source="curated",
                )
            else:
                suggestions.setdefault(
                    cand_slug.lower(),
                    AlternativeSuggestion(
                        repo=cand_slug,
                        score=None,
                        grade=None,
                        category=cat,
                        source="curated",
                    ),
                )

    return sorted(
        suggestions.values(),
        key=lambda s: (-(s.score if s.score is not None else -1), s.repo.lower()),
    )[:5]


def find_alternative_gaps(
    reports: list[RepoReport],
    alternatives_catalog: dict[str, Any],
    *,
    max_score: int = 59,
    ecosystem: str | None = None,
    sort_by: str = "stars",
) -> list[dict[str, Any]]:
    """
    List lower-scoring indexed repositories that currently have no curated cleaner alternatives.

    Intended for human contributors and agents adding functional peer groups to `data/alternatives.json`.
    """
    reports_by_slug = {r.repo.lower(): r for r in reports}
    curated_cats = alternatives_catalog.get("categories") or {}
    eco_filter = ecosystem.lower().strip() if ecosystem else None

    gaps: list[dict[str, Any]] = []
    for rep in reports:
        if rep.scores.score > max_score:
            continue
        if eco_filter:
            ecos_l = {e.lower() for e in rep.ecosystems}
            lang_l = (rep.primary_language or "").lower()
            eco_lang_aliases = {
                "pypi": {"python"},
                "npm": {"typescript", "javascript"},
                "cargo": {"rust"},
                "go": {"go"},
            }
            if eco_filter not in ecos_l and lang_l not in eco_lang_aliases.get(eco_filter, set()):
                continue

        alts = find_alternatives(
            rep.repo,
            target_score=rep.scores.score,
            reports_by_slug=reports_by_slug,
            alternatives_catalog=alternatives_catalog,
        )
        if alts:
            continue

        slug_l = rep.repo.lower()
        existing_cats = sorted(
            str(cat_name)
            for cat_name, repos in curated_cats.items()
            if isinstance(repos, list) and any(str(x).lower() == slug_l for x in repos)
        )
        gaps.append(
            {
                "repo": rep.repo,
                "url": rep.url,
                "score": rep.scores.score,
                "grade": rep.scores.grade,
                "stars": rep.stars,
                "ecosystems": rep.ecosystems,
                "primary_language": rep.primary_language,
                "description": (rep.description or "")[:140],
                "existing_categories": existing_cats,
                "top_reason": rep.scores.reasons[0] if rep.scores.reasons else "",
            }
        )

    if sort_by == "score":
        gaps.sort(key=lambda g: (g["score"], -g["stars"], g["repo"].lower()))
    else:
        gaps.sort(key=lambda g: (-g["stars"], g["score"], g["repo"].lower()))
    return gaps


def scan_local_references(project_root: Path) -> tuple[int, list[str]]:
    """Scan local project tree for .claude/, CLAUDE.md, Claude workflows, and doc refs."""
    tree_entries: list[dict[str, Any]] = []
    for dirpath, dirnames, filenames in project_root.walk():
        # Intentionally DO NOT skip `.claude` or `.github`!
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
        rel_dir = dirpath.relative_to(project_root)
        if len(rel_dir.parts) > 3:
            dirnames[:] = []
            continue
        for d in dirnames:
            rel = str((rel_dir / d)) if str(rel_dir) != "." else d
            tree_entries.append({"path": rel, "type": "tree"})
        for f in filenames:
            rel = str((rel_dir / f)) if str(rel_dir) != "." else f
            tree_entries.append({"path": rel, "type": "blob"})

    hits = scan_tree_for_claude_artifacts(tree_entries)
    workflow_hits = []
    for wf in hits["workflow_paths"]:
        try:
            text = (project_root / wf).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        res = inspect_workflow_content(wf, text)
        if res:
            workflow_hits.append(res)

    mcp_hits = []
    for mp in hits["mcp_paths"]:
        try:
            text = (project_root / mp).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        res = inspect_mcp_content(mp, text)
        if res:
            mcp_hits.append(res)

    doc_hits = []
    for dp in hits["doc_paths"]:
        try:
            text = (project_root / dp).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        res = inspect_doc_content(dp, text)
        if res:
            doc_hits.append(res)

    ref_ev = ReferencesEvidence(
        dot_claude_paths=hits["dot_claude_paths"],
        claude_md_paths=hits["claude_md_paths"],
        mcp_config_hits=mcp_hits,
        workflow_hits=workflow_hits,
        doc_ref_hits=doc_hits,
    )
    return score_references(ref_ev)


def audit_project(
    project_path: Path,
    *,
    index_root: Path,
    reports_by_slug: dict[str, RepoReport],
    package_to_repo: dict[str, str],
    score_missing: bool = False,
    max_live: int = 10,
    github_client: GitHubClient | None = None,
    registry_client: RegistryClient | None = None,
) -> AuditResult:
    """Audit a local project for Claude/Anthropic exposure across tooling & dependencies."""
    project_root = project_path.resolve()
    anthropic_registry = load_anthropic_packages(index_root)
    alternatives_catalog = load_alternatives_catalog(index_root)

    local_ref_pen, local_ref_reasons = scan_local_references(project_root)
    manifests_scanned, all_deps, own_published = scan_local_project_manifests(project_root)
    own_pkg_keys = {(p.ecosystem, p.name) for p in own_published}

    # Deduplicate dependencies, preferring direct over transitive and stricter scope
    scope_rank = {"required": 3, "optional": 2, "dev": 1}
    deduped: dict[tuple[str, str], Any] = {}
    for dep in all_deps:
        key = (dep.ecosystem, normalize_package_name(dep.ecosystem, dep.name))
        if key in own_pkg_keys:
            continue
        prev = deduped.get(key)
        if prev is None:
            deduped[key] = dep
        else:
            # Prefer direct over transitive, then stricter scope
            prev_rank = (0 if prev.is_transitive else 1, scope_rank.get(prev.scope, 0))
            curr_rank = (0 if dep.is_transitive else 1, scope_rank.get(dep.scope, 0))
            if curr_rank > prev_rank:
                deduped[key] = dep

    flagged: list[AuditedDependency] = []
    unindexed_direct: list[str] = []
    newly_scored: list[RepoReport] = []
    live_reports_cache: dict[str, RepoReport] = dict(reports_by_slug)
    live_used = 0

    own_reg = registry_client is None and score_missing
    own_gh = github_client is None and score_missing
    reg = registry_client or (RegistryClient() if score_missing else None)
    gh = github_client or (GitHubClient() if score_missing else None)

    try:
        for (eco, norm_name), dep in sorted(deduped.items()):
            pkg_key = f"{eco}:{norm_name}"
            tier = match_anthropic_package(eco, norm_name, anthropic_registry)
            if tier:
                if dep.is_transitive:
                    pen = 12 if dep.scope in ("optional", "dev") else 45
                elif dep.scope == "required":
                    pen = 80 if tier == "core_sdk" else 65
                elif dep.scope == "optional":
                    pen = 25
                else:
                    pen = 10
                dep_score = max(0, 100 - pen)
                grade, _ = grade_for_score(dep_score)
                repo_slug = package_to_repo.get(pkg_key)
                alts = find_alternatives(
                    repo_slug,
                    target_score=dep_score,
                    reports_by_slug=live_reports_cache,
                    alternatives_catalog=alternatives_catalog,
                )
                flagged.append(
                    AuditedDependency(
                        ecosystem=eco,
                        name=norm_name,
                        scope=dep.scope,
                        is_transitive=dep.is_transitive,
                        manifest_path=dep.manifest_path,
                        status="anthropic_sdk",
                        repo=repo_slug,
                        score=dep_score,
                        grade=grade,
                        penalty=pen,
                        reasons=[
                            f"{'Transitive' if dep.is_transitive else 'Direct'} {dep.scope} Anthropic/Claude package ({tier})"
                        ],
                        alternatives=alts,
                    )
                )
                continue

            repo_slug = package_to_repo.get(pkg_key)
            report = live_reports_cache.get(repo_slug.lower()) if repo_slug else None
            status = "indexed"

            if report is None and score_missing and not dep.is_transitive and live_used < max_live:
                assert reg is not None and gh is not None
                resolved_repo = repo_slug or reg.resolve_package_to_github_repo(eco, norm_name)
                if resolved_repo:
                    if resolved_repo.lower() in live_reports_cache:
                        report = live_reports_cache[resolved_repo.lower()]
                        repo_slug = report.repo
                    else:
                        try:
                            report = score_repository(
                                resolved_repo,
                                index_root=index_root,
                                github_client=gh,
                                registry_client=reg,
                            )
                            live_reports_cache[report.repo.lower()] = report
                            newly_scored.append(report)
                            repo_slug = report.repo
                            status = "live_scored"
                            live_used += 1
                        except Exception:
                            report = None

            if report is not None:
                upstream_pen = 100 - report.scores.score
                if upstream_pen > 0:
                    depth_att = 0.50 if not dep.is_transitive else 0.25
                    scope_att = 1.0 if dep.scope == "required" else 0.25
                    eff_pen = max(1, round(upstream_pen * depth_att * scope_att))
                    alts = find_alternatives(
                        report.repo,
                        target_score=report.scores.score,
                        reports_by_slug=live_reports_cache,
                        alternatives_catalog=alternatives_catalog,
                    )
                    flagged.append(
                        AuditedDependency(
                            ecosystem=eco,
                            name=norm_name,
                            scope=dep.scope,
                            is_transitive=dep.is_transitive,
                            manifest_path=dep.manifest_path,
                            status=status,
                            repo=report.repo,
                            score=report.scores.score,
                            grade=report.scores.grade,
                            penalty=eff_pen,
                            reasons=report.scores.reasons[:3],
                            alternatives=alts,
                        )
                    )
            elif not dep.is_transitive:
                unindexed_direct.append(pkg_key)
    finally:
        if own_reg and reg is not None:
            reg.close()
        if own_gh and gh is not None:
            gh.close()

    flagged.sort(key=lambda d: (-d.penalty, d.ecosystem, d.name))

    all_penalties: list[float] = []
    if local_ref_pen > 0:
        all_penalties.append(float(local_ref_pen))
    for item in flagged:
        all_penalties.append(float(item.penalty))

    total_pen = round(noisy_or(all_penalties)) if all_penalties else 0
    project_score = max(0, min(100, 100 - total_pen))
    project_grade, project_label = grade_for_score(project_score)

    return AuditResult(
        project_path=str(project_root),
        project_score=project_score,
        project_grade=project_grade,
        project_label=project_label,
        manifests_scanned=manifests_scanned,
        total_dependencies=len(deduped),
        flagged_dependencies=flagged,
        unindexed_direct_dependencies=sorted(unindexed_direct),
        local_references_penalty=local_ref_pen,
        local_references_reasons=local_ref_reasons,
        newly_scored_reports=newly_scored,
    )
