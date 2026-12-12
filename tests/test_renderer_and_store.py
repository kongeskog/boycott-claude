"""Unit tests for index store, Pass-2 rebuild, leaderboard rendering, and validation."""

from __future__ import annotations

import json
from pathlib import Path

from boycott_claude.index_store import propagate_and_rebuild, save_report, validate_index
from boycott_claude.models import (
    AttributionEvidence,
    PublishedPackage,
    RepoEvidence,
    RepoReport,
    TransitiveDepsEvidence,
)
from boycott_claude.renderer import render_leaderboard, write_rendered_docs
from boycott_claude.scoring import compute_score


def _init_empty_repo(root: Path) -> None:
    (root / "data").mkdir(parents=True)
    (root / "index" / "repos").mkdir(parents=True)
    (root / "data" / "anthropic_packages.json").write_text(
        json.dumps({"schema_version": 1, "ecosystems": {"npm": {}, "pypi": {}, "cargo": {}, "go": {}}}),
        encoding="utf-8",
    )
    (root / "data" / "alternatives.json").write_text(
        json.dumps({"schema_version": 1, "categories": {}}),
        encoding="utf-8",
    )
    (root / "README.md").write_text(
        "# Demo\n\n<!-- LEADERBOARD:START -->\nold\n<!-- LEADERBOARD:END -->\n",
        encoding="utf-8",
    )


def test_empty_index_validates_and_renders_cleanly(tmp_path: Path) -> None:
    _init_empty_repo(tmp_path)
    reports = propagate_and_rebuild(tmp_path)
    write_rendered_docs(tmp_path, reports)
    assert reports == []
    assert validate_index(tmp_path) == []
    assert "_No libraries have been indexed yet._" in (tmp_path / "LEADERBOARD.md").read_text()


def test_populated_index_sorts_cleanest_first_and_validates(tmp_path: Path) -> None:
    _init_empty_repo(tmp_path)

    ev_clean = RepoEvidence()
    rep_clean = RepoReport(
        repo="clean/lib",
        url="https://github.com/clean/lib",
        scored_at="2026-12-12T01:00:00Z",
        description="",
        primary_language="Rust",
        stars=500,
        archived=False,
        default_branch="main",
        ecosystems=["cargo"],
        categories=[],
        published_packages=[PublishedPackage(ecosystem="cargo", name="clean-lib")],
        scores=compute_score(ev_clean),
        evidence=ev_clean,
    )

    ev_org = RepoEvidence(
        attribution=AttributionEvidence(is_anthropic_org=True, owner_login="anthropics")
    )
    rep_org = RepoReport(
        repo="anthropics/sdk",
        url="https://github.com/anthropics/sdk",
        scored_at="2026-12-12T01:05:00Z",
        description="",
        primary_language="Python",
        stars=2000,
        archived=False,
        default_branch="main",
        ecosystems=["pypi"],
        categories=[],
        published_packages=[PublishedPackage(ecosystem="pypi", name="anthropic")],
        scores=compute_score(ev_org),
        evidence=ev_org,
    )

    ev_mid = RepoEvidence(
        transitive_deps=TransitiveDepsEvidence(
            direct_dependencies=[{"ecosystem": "pypi", "name": "anthropic", "scope": "runtime"}]
        )
    )
    rep_mid = RepoReport(
        repo="mid/wrapper",
        url="https://github.com/mid/wrapper",
        scored_at="2026-12-12T01:06:00Z",
        description="",
        primary_language="Python",
        stars=100,
        archived=False,
        default_branch="main",
        ecosystems=["pypi"],
        categories=[],
        published_packages=[PublishedPackage(ecosystem="pypi", name="mid-wrapper")],
        scores=compute_score(ev_mid),
        evidence=ev_mid,
    )

    save_report(tmp_path, rep_org)
    save_report(tmp_path, rep_clean)
    save_report(tmp_path, rep_mid)

    reports = propagate_and_rebuild(tmp_path)
    write_rendered_docs(tmp_path, reports)

    assert validate_index(tmp_path) == []

    # Check ordering in LEADERBOARD.md: clean (100) -> mid (~62) -> anthropics/sdk (0)
    lb = render_leaderboard(reports)
    assert lb.index("clean/lib") < lb.index("mid/wrapper") < lb.index("anthropics/sdk")
    assert "mid/wrapper" in (tmp_path / "README.md").read_text()

    # Verify mid/wrapper picked up inherited Pass-2 penalty from anthropics/sdk
    reloaded_mid = next(r for r in reports if r.repo == "mid/wrapper")
    assert reloaded_mid.scores.score < 100
    assert reloaded_mid.evidence.transitive_deps.upstream_index_hits[0].repo == "anthropics/sdk"


def test_validate_alternatives_catalog_rejects_bad_categories_and_slugs() -> None:
    from boycott_claude.index_store import validate_alternatives_catalog

    good = {
        "schema_version": 1,
        "categories": {
            "http-client-python": ["psf/requests", "encode/httpx"],
        },
    }
    assert validate_alternatives_catalog(good) == []

    bad = {
        "schema_version": 1,
        "categories": {
            "lang-python": ["psf/requests", "yt-dlp/yt-dlp"],
            "Bad_Name": ["a/b", "c/d"],
            "solo-category": ["only/one"],
            "valid-cat": ["https://github.com/foo/bar", "foo/baz", "FOO/BAZ"],
        },
    }
    errs = validate_alternatives_catalog(bad)
    assert any("lang-python" in e for e in errs)
    assert any("Bad_Name" in e for e in errs)
    assert any("solo-category" in e for e in errs)
    assert any("invalid repo slug" in e for e in errs)
    assert any("duplicate entry" in e for e in errs)
