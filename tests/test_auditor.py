"""Unit tests for the local project auditor and verified alternative recommender."""

from __future__ import annotations

import json
from pathlib import Path

from boycott_claude.auditor import audit_project
from boycott_claude.models import (
    AttributionEvidence,
    PublishedPackage,
    RepoEvidence,
    RepoReport,
)
from boycott_claude.scoring import compute_score


def _make_report(slug: str, pkg: str, *, claude_ratio: float, categories: list[str]) -> RepoReport:
    ev = RepoEvidence(
        attribution=AttributionEvidence(
            owner_login=slug.split("/")[0],
            recent_commits_sampled=100,
            recent_claude_commits=int(claude_ratio * 100),
            recent_claude_commit_ratio=claude_ratio,
        )
    )
    return RepoReport(
        repo=slug,
        url=f"https://github.com/{slug}",
        scored_at="2026-12-12T00:00:00Z",
        description="",
        primary_language="Python",
        stars=1000,
        archived=False,
        default_branch="main",
        ecosystems=["pypi"],
        categories=categories,
        published_packages=[PublishedPackage(ecosystem="pypi", name=pkg)],
        scores=compute_score(ev),
        evidence=ev,
    )


def test_audit_detects_local_dot_claude_direct_sdk_and_indexed_alternatives(tmp_path: Path) -> None:
    index_root = tmp_path / "index_repo"
    (index_root / "data").mkdir(parents=True)
    (index_root / "data" / "anthropic_packages.json").write_text(
        json.dumps({"schema_version": 1, "ecosystems": {"pypi": {"anthropic": "core_sdk"}, "npm": {}, "cargo": {}, "go": {}}}),
        encoding="utf-8",
    )
    (index_root / "data" / "alternatives.json").write_text(
        json.dumps({"schema_version": 1, "categories": {"http-client": ["org/heavy-http", "org/clean-http"]}}),
        encoding="utf-8",
    )

    heavy = _make_report("org/heavy-http", "heavy-http", claude_ratio=0.70, categories=["http-client"])
    clean = _make_report("org/clean-http", "clean-http", claude_ratio=0.0, categories=["http-client"])
    reports_by_slug = {"org/heavy-http": heavy, "org/clean-http": clean}
    pkg_to_repo = {"pypi:heavy-http": "org/heavy-http", "pypi:clean-http": "org/clean-http"}

    # Build synthetic project to audit
    proj = tmp_path / "sample_app"
    (proj / ".claude").mkdir(parents=True)
    (proj / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
    (proj / "CLAUDE.md").write_text("# Instructions\n", encoding="utf-8")
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "sample-app"\ndependencies = ["anthropic>=0.40", "heavy-http>=1.0", "unindexed-pkg>=1"]\n',
        encoding="utf-8",
    )

    result = audit_project(
        proj,
        index_root=index_root,
        reports_by_slug=reports_by_slug,
        package_to_repo=pkg_to_repo,
        score_missing=False,
    )

    assert result.local_references_penalty > 0
    assert result.project_score < 20
    flagged_names = {d.name: d for d in result.flagged_dependencies}
    assert "anthropic" in flagged_names
    assert flagged_names["anthropic"].status == "anthropic_sdk"
    assert "heavy-http" in flagged_names
    assert len(flagged_names["heavy-http"].alternatives) == 1
    assert flagged_names["heavy-http"].alternatives[0].repo == "org/clean-http"
    assert flagged_names["heavy-http"].alternatives[0].score == 100
    assert "pypi:unindexed-pkg" in result.unindexed_direct_dependencies


def test_find_alternatives_never_matches_unrelated_language_tags() -> None:
    from boycott_claude.auditor import find_alternatives

    video_dl = _make_report("yt-dlp/yt-dlp", "yt-dlp", claude_ratio=0.0, categories=["lang-python"])
    ai_flow = _make_report("langflow-ai/langflow", "langflow", claude_ratio=0.6, categories=["lang-python"])

    alts = find_alternatives(
        "langflow-ai/langflow",
        target_score=ai_flow.scores.score,
        reports_by_slug={
            "yt-dlp/yt-dlp": video_dl,
            "langflow-ai/langflow": ai_flow,
        },
        alternatives_catalog={"schema_version": 1, "categories": {}},
    )
    assert alts == []


def test_find_alternative_gaps_returns_only_uncurated_low_scoring_repos() -> None:
    from boycott_claude.auditor import find_alternative_gaps

    clean = _make_report("org/clean-http", "clean-http", claude_ratio=0.0, categories=[])
    curated_low = _make_report("org/heavy-http", "heavy-http", claude_ratio=0.70, categories=[])
    uncurated_low = _make_report("org/heavy-orm", "heavy-orm", claude_ratio=0.80, categories=[])
    uncurated_low.stars = 5000

    catalog = {
        "schema_version": 1,
        "categories": {
            "http-client-python": ["org/heavy-http", "org/clean-http"],
        },
    }
    gaps = find_alternative_gaps(
        [clean, curated_low, uncurated_low],
        catalog,
        max_score=59,
    )
    assert [g["repo"] for g in gaps] == ["org/heavy-orm"]
    assert gaps[0]["score"] < 59


def test_find_alternatives_never_recommends_d_or_f_tier_peers() -> None:
    from boycott_claude.auditor import find_alternatives

    worst = _make_report("org/f-tool", "f-tool", claude_ratio=0.95, categories=[])
    still_bad = _make_report("org/d-tool", "d-tool", claude_ratio=0.35, categories=[])
    assert still_bad.scores.score < 60
    assert still_bad.scores.score > worst.scores.score

    alts = find_alternatives(
        "org/f-tool",
        target_score=worst.scores.score,
        reports_by_slug={
            "org/f-tool": worst,
            "org/d-tool": still_bad,
        },
        alternatives_catalog={"schema_version": 1, "categories": {"tools": ["org/f-tool", "org/d-tool"]}},
    )
    assert alts == []
