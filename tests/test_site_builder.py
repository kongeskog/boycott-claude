"""Unit tests for static GitHub Pages site data export (`site_builder.py`)."""

from __future__ import annotations

import json
from pathlib import Path

from boycott_claude.index_store import propagate_and_rebuild, save_report
from boycott_claude.models import (
    AttributionEvidence,
    PublishedPackage,
    ReferencesEvidence,
    RepoEvidence,
    RepoReport,
)
from boycott_claude.scoring import compute_score
from boycott_claude.site_builder import build_site_payload, export_site_data


def test_build_site_payload_computes_live_summary_and_alternatives(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir(parents=True)
    (tmp_path / "index" / "repos").mkdir(parents=True)
    (tmp_path / "site").mkdir(parents=True)
    (tmp_path / "site" / "index.html").write_text("<html></html>", encoding="utf-8")
    (tmp_path / ".agents" / "skills" / "boycott-claude" / "references").mkdir(parents=True)
    (tmp_path / ".agents" / "skills" / "boycott-claude" / "SKILL.md").write_text("# skill\n", encoding="utf-8")
    (tmp_path / ".agents" / "skills" / "boycott-claude" / "references" / "scoring-rubric.md").write_text(
        "# rubric\n", encoding="utf-8"
    )

    (tmp_path / "data" / "anthropic_packages.json").write_text(
        json.dumps({"schema_version": 1, "ecosystems": {"npm": {}, "pypi": {}, "cargo": {}, "go": {}}}),
        encoding="utf-8",
    )
    (tmp_path / "data" / "alternatives.json").write_text(
        json.dumps({"schema_version": 1, "categories": {"coding-agent": ["anthropics/cc", "clean/agent"]}}),
        encoding="utf-8",
    )

    ev_clean = RepoEvidence()
    rep_clean = RepoReport(
        repo="clean/agent",
        url="https://github.com/clean/agent",
        scored_at="2026-12-12T03:00:00Z",
        description="Clean coding agent",
        primary_language="Rust",
        stars=5000,
        archived=False,
        default_branch="main",
        ecosystems=["cargo"],
        categories=["coding-agent"],
        published_packages=[PublishedPackage(ecosystem="cargo", name="clean-agent")],
        scores=compute_score(ev_clean),
        evidence=ev_clean,
    )

    ev_heavy = RepoEvidence(
        attribution=AttributionEvidence(
            owner_login="anthropics",
            is_anthropic_org=True,
            recent_commits_sampled=100,
            recent_claude_commits=40,
            recent_claude_commit_ratio=0.4,
            all_time_claude_commits=120,
            merged_claude_prs=25,
        ),
        references=ReferencesEvidence(claude_md_paths=["CLAUDE.md"]),
    )
    rep_heavy = RepoReport(
        repo="anthropics/cc",
        url="https://github.com/anthropics/cc",
        scored_at="2026-12-12T03:05:00Z",
        description="Anthropic CLI",
        primary_language="TypeScript",
        stars=10000,
        archived=False,
        default_branch="main",
        ecosystems=["npm"],
        categories=["coding-agent"],
        published_packages=[PublishedPackage(ecosystem="npm", name="@anthropic-ai/claude-code")],
        scores=compute_score(ev_heavy),
        evidence=ev_heavy,
    )

    save_report(tmp_path, rep_clean)
    save_report(tmp_path, rep_heavy)
    propagate_and_rebuild(tmp_path)

    payload, details = build_site_payload(tmp_path)
    assert payload["summary"]["total_libraries"] == 2
    assert payload["summary"]["grade_counts"]["A"] == 1
    assert payload["summary"]["grade_counts"]["F"] == 1
    assert payload["summary"]["signal_counts"]["dot_claude_or_md"] == 1
    assert payload["summary"]["signal_counts"]["clean_100"] == 1
    assert len(payload["category_comparisons"]) == 1
    assert payload["category_comparisons"][0]["spread"] == 100
    heavy_row = next(r for r in payload["libraries"] if r["repo"] == "anthropics/cc")
    assert heavy_row["alternatives"][0]["repo"] == "clean/agent"
    assert heavy_row["alternatives"][0]["score"] == 100
    assert "repos/anthropics/cc.json" in details
    assert details["repos/anthropics/cc.json"]["references"]["claude_md_paths"] == ["CLAUDE.md"]

    out_dir = tmp_path / "_site"
    out_json = export_site_data(tmp_path, output_dir=out_dir)
    assert out_json.exists()
    assert (out_dir / "index.html").exists()
    assert (out_dir / "data" / "repos" / "anthropics" / "cc.json").exists()
    assert (out_dir / "skill" / "SKILL.md").exists()
    assert (out_dir / "skill" / "references" / "scoring-rubric.md").exists()
    assert (out_dir / "badges" / "no-claude.svg").exists()
    assert (out_dir / "badges" / "open-weights-endorsed.svg").exists()
    assert (out_dir / "badges" / "clean" / "agent.svg").exists()
    assert (out_dir / "badges" / "clean" / "agent.json").exists()
    assert "certified 100/100" in (out_dir / "badges" / "clean" / "agent.svg").read_text(encoding="utf-8")
    assert "0/100" in (out_dir / "badges" / "anthropics" / "cc.svg").read_text(encoding="utf-8")
    written = json.loads(out_json.read_text(encoding="utf-8"))
    assert written["summary"]["total_libraries"] == 2
