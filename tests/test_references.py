"""Unit tests for Pillar 4 (.claude/, CLAUDE.md, CI workflows, MCP, and doc references)."""

from __future__ import annotations

from boycott_claude.collectors.references import (
    inspect_doc_content,
    inspect_mcp_content,
    inspect_workflow_content,
    scan_tree_for_claude_artifacts,
)


def test_scan_tree_detects_dot_claude_and_claude_md() -> None:
    tree = [
        {"path": ".claude", "type": "tree"},
        {"path": ".claude/settings.json", "type": "blob"},
        {"path": ".claude/skills/foo/SKILL.md", "type": "blob"},
        {"path": "CLAUDE.md", "type": "blob"},
        {"path": "packages/app/CLAUDE.local.md", "type": "blob"},
        {"path": ".mcp.json", "type": "blob"},
        {"path": ".github/workflows/ci.yml", "type": "blob"},
        {"path": "README.md", "type": "blob"},
        {"path": "AGENTS.md", "type": "blob"},
        {"path": "src/index.ts", "type": "blob"},
    ]
    res = scan_tree_for_claude_artifacts(tree)
    assert ".claude/settings.json" in res["dot_claude_paths"]
    assert "CLAUDE.md" in res["claude_md_paths"]
    assert "packages/app/CLAUDE.local.md" in res["claude_md_paths"]
    assert res["mcp_paths"] == [".mcp.json"]
    assert res["workflow_paths"] == [".github/workflows/ci.yml"]
    assert set(res["doc_paths"]) == {"README.md", "AGENTS.md"}


def test_inspect_workflow_detects_action_and_secrets() -> None:
    wf = """
    name: Claude Review
    on: [pull_request]
    jobs:
      review:
        runs-on: ubuntu-latest
        steps:
          - uses: anthropics/claude-code-action@v1
            with:
              anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
    """
    hit = inspect_workflow_content(".github/workflows/claude.yml", wf)
    assert hit is not None
    assert hit.uses_claude_action is True
    assert hit.uses_anthropic_secret is True

    clean_wf = """
    name: Tests
    on: [push]
    jobs:
      test:
        runs-on: ubuntu-latest
        steps:
          - uses: actions/checkout@v4
          - run: pytest
    """
    assert inspect_workflow_content(".github/workflows/test.yml", clean_wf) is None


def test_inspect_doc_and_mcp_content() -> None:
    readme = "Install with npm. Works great with Claude Code and https://anthropic.com!"
    doc_hit = inspect_doc_content("README.md", readme)
    assert doc_hit is not None
    assert doc_hit.category == "docs"
    assert len(doc_hit.matches) >= 2

    clean_readme = "A fast open-source HTTP client written in Rust."
    assert inspect_doc_content("README.md", clean_readme) is None

    mcp_claude = '{"mcpServers": {"claude-helper": {"env": {"ANTHROPIC_API_KEY": "..."}}}}'
    assert inspect_mcp_content(".mcp.json", mcp_claude) is not None

    mcp_neutral = '{"mcpServers": {"postgres": {"command": "npx", "args": ["pg-mcp"]}}}'
    assert inspect_mcp_content(".mcp.json", mcp_neutral) is None
