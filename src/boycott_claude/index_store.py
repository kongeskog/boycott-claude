"""Index storage, Pass-2 propagation, master compilation, and schema validation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from boycott_claude.collectors.transitive_deps import compute_upstream_index_hits
from boycott_claude.config import (
    ALTERNATIVES_FILE,
    ANTHROPIC_PACKAGES_FILE,
    DATA_DIR_NAME,
    INDEX_DIR_NAME,
    LEADERBOARD_FILE,
    LIBRARIES_INDEX_FILE,
    REPOS_DIR_NAME,
    SCHEMA_VERSION,
)
from boycott_claude.manifests import normalize_package_name
from boycott_claude.models import RepoReport
from boycott_claude.scoring import compute_score


def repo_report_path(index_root: Path, repo_slug: str) -> Path:
    owner, name = repo_slug.split("/", 1)
    return index_root / INDEX_DIR_NAME / REPOS_DIR_NAME / owner.lower() / f"{name.lower()}.json"


def save_report(index_root: Path, report: RepoReport) -> Path:
    path = repo_report_path(index_root, report.repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    return path


def load_all_reports(index_root: Path) -> list[RepoReport]:
    repos_dir = index_root / INDEX_DIR_NAME / REPOS_DIR_NAME
    if not repos_dir.exists():
        return []
    reports: list[RepoReport] = []
    for path in sorted(repos_dir.rglob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        reports.append(RepoReport.from_dict(data))
    reports.sort(key=lambda r: r.repo.lower())
    return reports


def _package_ownership_rank(report: RepoReport, ecosystem: str, norm_name: str) -> tuple[int, int, str]:
    """Higher tuple wins when multiple repos declare the same package name."""
    repo_name = report.repo.split("/", 1)[1].lower()
    exact_repo_match = 1 if repo_name == norm_name or repo_name.replace("_", "-") == norm_name else 0
    lang_map = {"pypi": "python", "cargo": "rust", "go": "go", "npm": "typescript"}
    primary_l = (report.primary_language or "").lower()
    lang_match = 1 if (
        primary_l == lang_map.get(ecosystem)
        or (ecosystem == "npm" and primary_l in ("typescript", "javascript"))
    ) else 0
    return (exact_repo_match, lang_match, report.repo.lower())


def build_package_index(reports: list[RepoReport]) -> dict[str, str]:
    mapping: dict[str, tuple[tuple[int, int, str], str]] = {}
    for rep in sorted(reports, key=lambda r: r.repo.lower()):
        for pkg in rep.published_packages:
            eco = pkg.ecosystem.lower()
            norm = normalize_package_name(eco, pkg.name)
            key = f"{eco}:{norm}"
            rank = _package_ownership_rank(rep, eco, norm)
            prev = mapping.get(key)
            if prev is None or rank[:2] > prev[0][:2]:
                mapping[key] = (rank, rep.repo)
    return {k: v[1] for k, v in sorted(mapping.items())}


def compile_master_index_payload(reports: list[RepoReport]) -> dict[str, Any]:
    """Compile the deterministic master `index/libraries.json` payload."""
    ordered = sorted(reports, key=lambda r: (-r.scores.score, r.repo.lower()))
    updated_at = max((r.scored_at for r in reports), default=None)

    libraries: list[dict[str, Any]] = []
    for rep in ordered:
        owner, name = rep.repo.split("/", 1)
        libraries.append(
            {
                "repo": rep.repo,
                "url": rep.url,
                "score": rep.scores.score,
                "grade": rep.scores.grade,
                "label": rep.scores.label,
                "penalties": {
                    "attribution": rep.scores.penalties.attribution,
                    "direct_deps": rep.scores.penalties.direct_deps,
                    "transitive_deps": rep.scores.penalties.transitive_deps,
                    "references": rep.scores.penalties.references,
                    "total": rep.scores.penalties.total,
                },
                "ecosystems": rep.ecosystems,
                "categories": rep.categories,
                "primary_language": rep.primary_language,
                "stars": rep.stars,
                "scored_at": rep.scored_at,
                "top_reason": rep.scores.reasons[0] if rep.scores.reasons else "",
                "report_path": f"{INDEX_DIR_NAME}/{REPOS_DIR_NAME}/{owner.lower()}/{name.lower()}.json",
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "updated_at": updated_at,
        "repo_count": len(ordered),
        "libraries": libraries,
        "package_index": build_package_index(reports),
    }


def write_master_index(index_root: Path, reports: list[RepoReport]) -> Path:
    index_dir = index_root / INDEX_DIR_NAME
    index_dir.mkdir(parents=True, exist_ok=True)
    payload = compile_master_index_payload(reports)
    out = index_dir / LIBRARIES_INDEX_FILE
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return out


def propagate_and_rebuild(index_root: Path) -> list[RepoReport]:
    """Run Pass-2 index-wide transitive penalty propagation and rewrite index files."""
    reports = load_all_reports(index_root)
    reports_by_slug = {r.repo.lower(): r for r in reports}
    package_to_repo = build_package_index(reports)

    # First ensure every report's Pass-1 intrinsic score is fresh before propagating
    for rep in reports:
        rep.evidence.transitive_deps.upstream_index_hits = []
        rep.scores = compute_score(rep.evidence)

    # Pass 2a: compute all inherited hits against the uniform Pass-1 snapshot (order-independent)
    hits_by_slug = {
        rep.repo.lower(): compute_upstream_index_hits(rep, reports_by_slug, package_to_repo)
        for rep in reports
    }

    # Pass 2b: apply hits, recompute final scores, and persist
    for rep in reports:
        rep.evidence.transitive_deps.upstream_index_hits = hits_by_slug[rep.repo.lower()]
        rep.scores = compute_score(rep.evidence)
        save_report(index_root, rep)

    write_master_index(index_root, reports)
    return reports


def load_index_state(index_root: Path) -> tuple[dict[str, RepoReport], dict[str, str]]:
    """Load `(reports_by_slug, package_to_repo)` from the index root."""
    reports = load_all_reports(index_root)
    return {r.repo.lower(): r for r in reports}, build_package_index(reports)


_CATEGORY_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def validate_alternatives_catalog(data: Any) -> list[str]:
    """Validate structure and curation rules for `data/alternatives.json`."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["data/alternatives.json must be a JSON object."]
    categories = data.get("categories")
    if not isinstance(categories, dict):
        return ["data/alternatives.json must contain a 'categories' object."]

    for cat_key, repos in categories.items():
        if not isinstance(cat_key, str) or not _CATEGORY_KEY_RE.match(cat_key):
            errors.append(
                f"data/alternatives.json: category key {cat_key!r} must be lowercase kebab-case (e.g. 'http-client-python')."
            )
            continue
        if cat_key.startswith("lang-"):
            errors.append(
                f"data/alternatives.json: category {cat_key!r} cannot use broad 'lang-*' buckets; use a functional domain name."
            )
        if not isinstance(repos, list) or len(repos) < 2:
            errors.append(
                f"data/alternatives.json: category {cat_key!r} must list at least 2 functionally equivalent 'owner/repo' entries."
            )
            continue
        seen: set[str] = set()
        for item in repos:
            if not isinstance(item, str) or not _REPO_SLUG_RE.match(item):
                errors.append(
                    f"data/alternatives.json: category {cat_key!r} has invalid repo slug {item!r} (expected 'owner/repo')."
                )
                continue
            low = item.lower()
            if low in seen:
                errors.append(
                    f"data/alternatives.json: category {cat_key!r} contains duplicate entry {item!r}."
                )
            seen.add(low)
    return errors


def validate_index(index_root: Path) -> list[str]:
    """Validate data registries, per-repo reports, master index, and rendered leaderboard."""
    from boycott_claude.renderer import render_leaderboard

    errors: list[str] = []

    for rel in (
        Path(DATA_DIR_NAME) / ANTHROPIC_PACKAGES_FILE,
        Path(DATA_DIR_NAME) / ALTERNATIVES_FILE,
    ):
        fpath = index_root / rel
        if not fpath.exists():
            errors.append(f"Missing required data file: {rel}")
            continue
        try:
            parsed = json.loads(fpath.read_text(encoding="utf-8"))
        except ValueError as exc:
            errors.append(f"Invalid JSON in {rel}: {exc}")
            continue
        if rel.name == ALTERNATIVES_FILE:
            errors.extend(validate_alternatives_catalog(parsed))

    reports: list[RepoReport] = []
    repos_dir = index_root / INDEX_DIR_NAME / REPOS_DIR_NAME
    if repos_dir.exists():
        for path in sorted(repos_dir.rglob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                rep = RepoReport.from_dict(raw)
            except Exception as exc:
                errors.append(f"Failed to parse report {path.relative_to(index_root)}: {exc}")
                continue
            reports.append(rep)

            expected_path = repo_report_path(index_root, rep.repo)
            if path.resolve() != expected_path.resolve():
                errors.append(
                    f"Report path mismatch: {path.relative_to(index_root)} should be {expected_path.relative_to(index_root)}"
                )

            recomputed = compute_score(rep.evidence)
            if recomputed.score != rep.scores.score or recomputed.penalties != rep.scores.penalties:
                errors.append(
                    f"Score drift in {rep.repo}: stored score={rep.scores.score} ({rep.scores.penalties}), "
                    f"recomputed score={recomputed.score} ({recomputed.penalties}). Run `boycott-claude propagate`."
                )

    master_path = index_root / INDEX_DIR_NAME / LIBRARIES_INDEX_FILE
    if not master_path.exists():
        errors.append(f"Missing master index: {INDEX_DIR_NAME}/{LIBRARIES_INDEX_FILE}")
    else:
        try:
            stored_master = json.loads(master_path.read_text(encoding="utf-8"))
            expected_master = compile_master_index_payload(reports)
            if stored_master != expected_master:
                errors.append(
                    "index/libraries.json is out of sync with index/repos/. Run `boycott-claude propagate && boycott-claude render`."
                )
        except ValueError as exc:
            errors.append(f"Invalid JSON in index/libraries.json: {exc}")

    leaderboard_path = index_root / LEADERBOARD_FILE
    expected_lb = render_leaderboard(reports)
    if not leaderboard_path.exists():
        errors.append(f"Missing {LEADERBOARD_FILE}. Run `boycott-claude render`.")
    else:
        actual_lb = leaderboard_path.read_text(encoding="utf-8")
        if actual_lb != expected_lb:
            errors.append(f"{LEADERBOARD_FILE} is out of sync with index. Run `boycott-claude render`.")

    return errors
