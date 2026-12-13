"""Unit tests for GitHub README SVG and Shields.io endpoint badge generation."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from boycott_claude.badges import (
    badge_spec_for_report,
    export_badges,
    render_repo_badge_svg,
    static_pledge_badges,
)
from boycott_claude.models import AttributionEvidence, RepoEvidence, RepoReport
from boycott_claude.scoring import compute_score


def _make_rep(slug: str, *, org_anthropic: bool = False, claude_ratio: float = 0.0) -> RepoReport:
    ev = RepoEvidence(
        attribution=AttributionEvidence(
            owner_login=slug.split("/")[0],
            is_anthropic_org=org_anthropic,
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
        primary_language="Rust",
        stars=1000,
        archived=False,
        default_branch="main",
        ecosystems=["cargo"],
        categories=[],
        published_packages=[],
        scores=compute_score(ev),
        evidence=ev,
    )


def test_static_pledge_badges_are_valid_xml_and_json() -> None:
    pledges = static_pledge_badges()
    assert "no-claude.svg" in pledges
    assert "open-weights-endorsed.svg" in pledges
    assert "no-claude-lg.svg" in pledges
    assert "open-weights-endorsed-lg.svg" in pledges
    assert "no-claude-mono.svg" in pledges

    for name, content in pledges.items():
        if name.endswith(".svg"):
            root = ET.fromstring(content)
            assert root.tag.endswith("svg")
            assert int(root.attrib["width"]) > 80
        elif name.endswith(".json"):
            payload = json.loads(content)
            assert payload["schemaVersion"] == 1
            assert payload["label"]
            assert payload["message"]


def test_repo_badge_tiers_and_export(tmp_path: Path) -> None:
    clean = _make_rep("BurntSushi/ripgrep", claude_ratio=0.0)
    minimal = _make_rep("org/minimal", claude_ratio=0.01)
    native = _make_rep("anthropics/claude-code", org_anthropic=True)

    assert badge_spec_for_report(clean)["message"] == "certified 100/100"
    assert badge_spec_for_report(clean)["label"] == "no claude"
    assert badge_spec_for_report(minimal)["label"] == "claude-free"
    assert "0/100" in badge_spec_for_report(native)["message"]

    for rep in (clean, minimal, native):
        svg = render_repo_badge_svg(rep)
        root = ET.fromstring(svg)
        assert root.attrib["height"] == "20"

    written = export_badges([clean, minimal, native], tmp_path / "badges")
    assert written == len(static_pledge_badges()) + 6
    assert (tmp_path / "badges" / "burntsushi" / "ripgrep.svg").exists()
    endpoint = json.loads((tmp_path / "badges" / "burntsushi" / "ripgrep.json").read_text(encoding="utf-8"))
    assert endpoint["schemaVersion"] == 1
    assert endpoint["message"] == "certified 100/100"
