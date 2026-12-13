"""Static site data exporter for GitHub Pages (`boycott-claude build-site`)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from boycott_claude.auditor import find_alternatives, load_alternatives_catalog
from boycott_claude.badges import export_badges
from boycott_claude.config import CRAWL_STATE_FILE, DATA_DIR_NAME
from boycott_claude.index_store import load_all_reports


def _load_crawl_state_summary(index_root: Path) -> dict[str, Any] | None:
    path = index_root / DATA_DIR_NAME / CRAWL_STATE_FILE
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    langs_out = {}
    for lang, cfg in (raw.get("languages") or {}).items():
        langs_out[lang] = {
            "max_stars": cfg.get("max_stars"),
            "page": cfg.get("page", 1),
            "exhausted": bool(cfg.get("exhausted", False)),
            "discovered_count": int(cfg.get("discovered_count") or 0),
        }
    return {
        "min_stars": int(raw.get("min_stars") or 100),
        "pending_queue_size": len(raw.get("pending_queue") or []),
        "total_batches_completed": int(raw.get("total_batches_completed") or 0),
        "last_batch_at": raw.get("last_batch_at"),
        "languages": langs_out,
    }


def build_site_payload(
    index_root: Path,
    *,
    reports: list[Any] | None = None,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """
    Compile scalable JSON payloads for GitHub Pages from `index/` and `data/`.

    Returns `(master_payload, per_repo_details_by_relpath)`:
      - `master_payload` stays compact for instant client-side search & pagination even at 10,000+ repos.
      - `per_repo_details_by_relpath` holds detailed drawer evidence lazily fetched on row click.
    """
    reports = load_all_reports(index_root) if reports is None else reports
    reports_by_slug = {r.repo.lower(): r for r in reports}
    alternatives_catalog = load_alternatives_catalog(index_root)

    ordered = sorted(reports, key=lambda r: (-r.scores.score, r.repo.lower()))
    updated_at = max((r.scored_at for r in reports), default=None)

    grade_counts = {"A": 0, "B": 0, "C": 0, "D": 0, "F": 0}
    ecosystem_stats: dict[str, dict[str, Any]] = {}
    signal_counts = {
        "claude_commits": 0,
        "claude_prs": 0,
        "anthropic_staff": 0,
        "direct_sdk": 0,
        "transitive_exposure": 0,
        "dot_claude_or_md": 0,
        "claude_ci": 0,
        "clean_100": 0,
    }
    total_recent_commits_sampled = 0
    total_recent_claude_commits = 0
    total_all_time_claude_commits = 0
    total_merged_claude_prs = 0

    libraries_out: list[dict[str, Any]] = []
    details_by_path: dict[str, dict[str, Any]] = {}
    categories_set: set[str] = set()

    for rep in ordered:
        s = rep.scores
        p = s.penalties
        a = rep.evidence.attribution
        d = rep.evidence.direct_deps
        t = rep.evidence.transitive_deps
        r = rep.evidence.references

        grade_counts[s.grade] = grade_counts.get(s.grade, 0) + 1
        if s.score == 100:
            signal_counts["clean_100"] += 1

        has_claude_commits = a.recent_claude_commits > 0 or a.all_time_claude_commits > 0
        has_claude_prs = a.merged_claude_prs > 0
        has_staff = a.recent_staff_commits > 0 or any(
            c.match_reason != "claude_bot_contributor" for c in a.matched_staff_contributors
        )
        has_direct_sdk = bool(d.required_packages or d.optional_packages or d.dev_packages)
        has_transitive = p.transitive_deps > 0
        has_dot_claude = bool(r.dot_claude_paths or r.claude_md_paths)
        has_claude_ci = bool(r.sbom_claude_actions) or any(
            w.uses_claude_action or w.uses_anthropic_secret for w in r.workflow_hits
        )

        if has_claude_commits:
            signal_counts["claude_commits"] += 1
        if has_claude_prs:
            signal_counts["claude_prs"] += 1
        if has_staff:
            signal_counts["anthropic_staff"] += 1
        if has_direct_sdk:
            signal_counts["direct_sdk"] += 1
        if has_transitive:
            signal_counts["transitive_exposure"] += 1
        if has_dot_claude:
            signal_counts["dot_claude_or_md"] += 1
        if has_claude_ci:
            signal_counts["claude_ci"] += 1

        total_recent_commits_sampled += a.recent_commits_sampled
        total_recent_claude_commits += a.recent_claude_commits
        total_all_time_claude_commits += a.all_time_claude_commits
        total_merged_claude_prs += a.merged_claude_prs

        ecos = rep.ecosystems if rep.ecosystems else (
            [rep.primary_language.lower()] if rep.primary_language else ["other"]
        )
        for eco in ecos:
            eco_key = eco.lower()
            if eco_key not in ("pypi", "npm", "cargo", "go"):
                continue
            bucket = ecosystem_stats.setdefault(
                eco_key,
                {
                    "ecosystem": eco_key,
                    "count": 0,
                    "score_sum": 0,
                    "clean_count": 0,
                    "heavy_or_f_count": 0,
                    "grades": {"A": 0, "B": 0, "C": 0, "D": 0, "F": 0},
                },
            )
            bucket["count"] += 1
            bucket["score_sum"] += s.score
            if s.score == 100:
                bucket["clean_count"] += 1
            if s.grade in ("D", "F"):
                bucket["heavy_or_f_count"] += 1
            bucket["grades"][s.grade] += 1

        categories_set.update(rep.categories)
        alts = find_alternatives(
            rep.repo,
            target_score=s.score,
            reports_by_slug=reports_by_slug,
            alternatives_catalog=alternatives_catalog,
        )

        owner, name = rep.repo.split("/", 1)
        rel_detail = f"repos/{owner.lower()}/{name.lower()}.json"
        github_report_url = f"https://github.com/kongeskog/boycott-claude/blob/main/index/repos/{owner.lower()}/{name.lower()}.json"

        # Compact table/search row stored in index-data.json
        compact_alts = [
            {
                "repo": alt.repo,
                "score": alt.score,
                "grade": alt.grade,
                "category": alt.category,
            }
            for alt in alts
            if alt.score is not None
        ][:3]
        lib_row: dict[str, Any] = {
            "repo": rep.repo,
            "url": rep.url,
            "description": (rep.description or "")[:180],
            "primary_language": rep.primary_language,
            "stars": rep.stars,
            "scored_at": rep.scored_at,
            "ecosystems": rep.ecosystems,
            "categories": rep.categories,
            "published_packages": [
                f"{pkg.ecosystem}:{pkg.name}" for pkg in rep.published_packages[:6]
            ],
            "score": s.score,
            "grade": s.grade,
            "label": s.label,
            "penalties": {
                "attribution": p.attribution,
                "direct_deps": p.direct_deps,
                "transitive_deps": p.transitive_deps,
                "references": p.references,
                "total": p.total,
            },
            "top_reason": s.reasons[0] if s.reasons else "",
            "recent_claude_commit_ratio": a.recent_claude_commit_ratio,
            "flags": {
                "anthropic_org": a.is_anthropic_org,
                "claude_commits": has_claude_commits,
                "claude_prs": has_claude_prs,
                "anthropic_staff": has_staff,
                "direct_sdk": has_direct_sdk,
                "transitive": has_transitive,
                "dot_claude_or_md": has_dot_claude,
                "claude_ci": has_claude_ci,
            },
            "detail_path": rel_detail,
            "report_github_url": github_report_url,
        }
        if compact_alts:
            lib_row["alternatives"] = compact_alts
        libraries_out.append(lib_row)

        # Full evidence drawer payload written lazily to data/repos/<owner>/<repo>.json
        details_by_path[rel_detail] = {
            "repo": rep.repo,
            "url": rep.url,
            "description": rep.description,
            "primary_language": rep.primary_language,
            "stars": rep.stars,
            "scored_at": rep.scored_at,
            "ecosystems": rep.ecosystems,
            "categories": rep.categories,
            "published_packages": [
                f"{pkg.ecosystem}:{pkg.name}" for pkg in rep.published_packages[:12]
            ],
            "score": s.score,
            "grade": s.grade,
            "label": s.label,
            "penalties": {
                "attribution": p.attribution,
                "direct_deps": p.direct_deps,
                "transitive_deps": p.transitive_deps,
                "references": p.references,
                "total": p.total,
            },
            "reasons": s.reasons,
            "attribution": {
                "owner_login": a.owner_login,
                "is_anthropic_org": a.is_anthropic_org,
                "recent_commits_sampled": a.recent_commits_sampled,
                "recent_claude_commits": a.recent_claude_commits,
                "recent_claude_commit_ratio": a.recent_claude_commit_ratio,
                "recent_staff_commits": a.recent_staff_commits,
                "all_time_claude_commits": a.all_time_claude_commits,
                "total_merged_prs": a.total_merged_prs,
                "merged_claude_prs": a.merged_claude_prs,
                "merged_claude_pr_ratio": a.merged_claude_pr_ratio,
                "matched_staff": [
                    {
                        "login": c.login,
                        "commits": c.commits,
                        "commit_share": c.commit_share,
                        "reason": c.match_reason,
                        "company": c.company,
                    }
                    for c in a.matched_staff_contributors[:8]
                ],
            },
            "direct_deps": {
                "required": [f"{x.ecosystem}:{x.name}" for x in d.required_packages],
                "optional": [f"{x.ecosystem}:{x.name}" for x in d.optional_packages],
                "dev": [f"{x.ecosystem}:{x.name}" for x in d.dev_packages],
                "api_hits": [h.path for h in d.api_reference_hits[:6]],
            },
            "transitive_deps": {
                "source": t.source,
                "total_seen": t.total_dependencies_seen,
                "sdk_hits": [
                    {
                        "package": f"{h.ecosystem}:{h.package}",
                        "depth": h.depth,
                        "scope": h.scope,
                        "chain": h.chain,
                    }
                    for h in t.sdk_hits[:6]
                ],
                "upstream_hits": [
                    {
                        "repo": u.repo,
                        "package": f"{u.ecosystem}:{u.package}",
                        "depth": u.depth,
                        "upstream_score": u.upstream_score,
                        "penalty_added": u.penalty_added,
                    }
                    for u in t.upstream_index_hits[:6]
                ],
            },
            "references": {
                "dot_claude_paths": r.dot_claude_paths[:10],
                "claude_md_paths": r.claude_md_paths[:8],
                "workflows": [
                    {
                        "path": w.path,
                        "matches": w.matches,
                        "uses_action": w.uses_claude_action,
                        "uses_secret": w.uses_anthropic_secret,
                    }
                    for w in r.workflow_hits[:6]
                ],
                "sbom_claude_actions": r.sbom_claude_actions[:6],
                "source_refs": [h.path for h in r.source_ref_hits[:6]],
                "doc_refs": [h.path for h in r.doc_ref_hits[:6]],
            },
            "alternatives": [
                {
                    "repo": alt.repo,
                    "score": alt.score,
                    "grade": alt.grade,
                    "category": alt.category,
                }
                for alt in alts
            ],
            "report_github_url": github_report_url,
        }

    ecosystems_out: list[dict[str, Any]] = []
    for eco_key in ("cargo", "go", "npm", "pypi"):
        b = ecosystem_stats.get(eco_key)
        if b and b["count"] > 0:
            ecosystems_out.append(
                {
                    "ecosystem": eco_key,
                    "count": b["count"],
                    "avg_score": round(b["score_sum"] / b["count"], 1),
                    "clean_count": b["clean_count"],
                    "heavy_or_f_count": b["heavy_or_f_count"],
                    "grades": b["grades"],
                }
            )

    category_comparisons: list[dict[str, Any]] = []
    curated_cats = alternatives_catalog.get("categories") or {}
    cat_labels = {
        "coding-agent": "Coding agents",
        "ai-sdk-python": "Python AI SDKs",
        "ai-sdk-js": "JS / TS AI SDKs",
        "llm-runtime": "LLM runtimes",
        "web-framework-python": "Python web frameworks",
        "web-framework-js": "JS / TS web frameworks",
        "orm-js": "JS / TS ORMs",
        "ui-framework-js": "JS UI frameworks",
        "web-framework-go": "Go web frameworks",
        "http-client-python": "Python HTTP clients",
    }
    for cat_key, repo_list in curated_cats.items():
        if not isinstance(repo_list, list):
            continue
        rows = []
        for slug in repo_list:
            rep = reports_by_slug.get(str(slug).lower())
            if rep is None:
                continue
            rows.append(
                {
                    "repo": rep.repo,
                    "score": rep.scores.score,
                    "grade": rep.scores.grade,
                    "label": rep.scores.label,
                    "top_reason": rep.scores.reasons[0] if rep.scores.reasons else "",
                    "penalties": {
                        "attribution": rep.scores.penalties.attribution,
                        "direct_deps": rep.scores.penalties.direct_deps,
                        "transitive_deps": rep.scores.penalties.transitive_deps,
                        "references": rep.scores.penalties.references,
                    },
                }
            )
        if len(rows) >= 2:
            rows.sort(key=lambda x: (-x["score"], x["repo"].lower()))
            category_comparisons.append(
                {
                    "key": cat_key,
                    "label": cat_labels.get(cat_key, cat_key.replace("-", " ").capitalize()),
                    "spread": rows[0]["score"] - rows[-1]["score"],
                    "items": rows,
                }
            )

    avg_score = round(sum(r.scores.score for r in ordered) / len(ordered), 1) if ordered else 0.0
    sorted_scores = sorted(r.scores.score for r in ordered)
    median_score = sorted_scores[len(sorted_scores) // 2] if sorted_scores else 0

    top_claude_authored = sorted(
        [
            {
                "repo": r.repo,
                "score": r.scores.score,
                "grade": r.scores.grade,
                "recent_claude_commits": r.evidence.attribution.recent_claude_commits,
                "recent_commits_sampled": r.evidence.attribution.recent_commits_sampled,
                "ratio_pct": round(r.evidence.attribution.recent_claude_commit_ratio * 100.0, 1),
                "merged_claude_prs": r.evidence.attribution.merged_claude_prs,
                "all_time_claude_commits": r.evidence.attribution.all_time_claude_commits,
            }
            for r in ordered
            if not r.evidence.attribution.is_anthropic_org
            and r.evidence.attribution.recent_claude_commits > 0
        ],
        key=lambda x: (-x["ratio_pct"], -x["recent_claude_commits"], x["repo"].lower()),
    )[:10]

    master = {
        "generated_from_updated_at": updated_at,
        "crawl_state": _load_crawl_state_summary(index_root),
        "summary": {
            "total_libraries": len(ordered),
            "avg_score": avg_score,
            "median_score": median_score,
            "grade_counts": grade_counts,
            "signal_counts": signal_counts,
            "total_recent_commits_sampled": total_recent_commits_sampled,
            "total_recent_claude_commits": total_recent_claude_commits,
            "total_all_time_claude_commits": total_all_time_claude_commits,
            "total_merged_claude_prs": total_merged_claude_prs,
        },
        "ecosystems": ecosystems_out,
        "categories": sorted(categories_set),
        "category_comparisons": category_comparisons,
        "top_claude_authored": top_claude_authored,
        "libraries": libraries_out,
    }
    return master, details_by_path


def export_site_data(index_root: Path, output_dir: Path | None = None) -> Path:
    """Write compact `data/index-data.json` and lazy-loaded `data/repos/<owner>/<repo>.json`."""
    site_src = index_root / "site"
    target_dir = output_dir.resolve() if output_dir else site_src
    if output_dir is not None and target_dir != site_src.resolve():
        if target_dir.exists():
            shutil.rmtree(target_dir)
        shutil.copytree(site_src, target_dir)

    data_dir = target_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    reports = load_all_reports(index_root)
    master, details = build_site_payload(index_root, reports=reports)

    out_file = data_dir / "index-data.json"
    out_file.write_text(json.dumps(master, separators=(",", ":")), encoding="utf-8")

    repos_out = data_dir / "repos"
    if repos_out.exists():
        shutil.rmtree(repos_out)
    for rel_path, detail in details.items():
        dest = data_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(detail, separators=(",", ":")), encoding="utf-8")

    # Export live SVG + Shields.io JSON badges for every indexed repo plus opt-in pledge badges
    badges_dest = target_dir / "badges"
    if badges_dest.exists():
        shutil.rmtree(badges_dest)
    export_badges(reports, badges_dest)

    # Export canonical universal skill files alongside the static site so install.sh and llms.txt
    # can install the skill directly without cloning the repository or installing Python.
    skill_src = index_root / ".agents" / "skills" / "boycott-claude"
    if skill_src.is_dir():
        skill_dest = target_dir / "skill"
        if skill_dest.exists():
            shutil.rmtree(skill_dest)
        shutil.copytree(skill_src, skill_dest)

    return out_file
