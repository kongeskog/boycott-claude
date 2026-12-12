"""Pillar 4 collector: .claude/, CLAUDE.md, Claude CI workflows, MCP configs, and code/doc references."""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any

from boycott_claude.collectors.direct_deps import is_test_or_doc_path
from boycott_claude.config import MAX_DOC_FILES_TO_INSPECT, MAX_WORKFLOW_FILES_TO_INSPECT
from boycott_claude.github_client import GitHubClient
from boycott_claude.models import ReferencesEvidence, TextRefHit, WorkflowRefHit

CLAUDE_ACTION_RE = re.compile(
    r"anthropics/claude-code(?:-[a-z0-9-]+)?",
    re.IGNORECASE,
)

ANTHROPIC_SECRET_RE = re.compile(
    r"\b(?:ANTHROPIC_API_KEY|CLAUDE_CODE_OAUTH_TOKEN|ANTHROPIC_AUTH_TOKEN)\b"
)

CLAUDE_CLI_WORKFLOW_RE = re.compile(
    r"(?:@anthropic-ai/claude-code|\bclaude\s+(?:--print|-p|code)\b)",
    re.IGNORECASE,
)

CLAUDE_MODEL_OR_BRAND_RE = re.compile(
    r"(?:"
    r"\bclaude-(?:sonnet|opus|haiku|instant|[234](?:[.\-]\d)?)\b|"
    r"\bclaude[\s\-]+code\b|"
    r"\banthropic\.com\b|"
    r"\bclaude\.ai\b|"
    r"\bANTHROPIC_API_KEY\b|"
    r"\bCLAUDE_CODE_OAUTH_TOKEN\b|"
    r"@anthropic-ai/[a-z0-9\-]+"
    r")",
    re.IGNORECASE,
)

DOC_BROAD_ANTHROPIC_RE = re.compile(
    r"(?:"
    r"\bclaude[\s\-]+code\b|"
    r"\bclaude-(?:sonnet|opus|haiku|[34](?:[.\-]\d)?)\b|"
    r"\banthropic\.com\b|"
    r"\bclaude\.ai\b|"
    r"\banthropic\b|"
    r"\bANTHROPIC_API_KEY\b|"
    r"\.claude/|"
    r"\bCLAUDE\.md\b"
    r")",
    re.IGNORECASE,
)

DOC_FILENAMES = frozenset(
    {
        "readme.md",
        "readme.rst",
        "readme.txt",
        "agents.md",
        "contributing.md",
        "development.md",
    }
)


def scan_tree_for_claude_artifacts(tree_entries: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Classify repository tree entries for .claude/, CLAUDE.md, MCP configs, workflows, and root docs."""
    dot_claude: list[str] = []
    claude_md: list[str] = []
    mcp_configs: list[str] = []
    workflows: list[str] = []
    root_docs: list[str] = []

    for entry in tree_entries:
        path = str(entry.get("path") or "")
        etype = entry.get("type")
        if not path:
            continue
        parts = PurePosixPath(path).parts
        lower_parts = [p.lower() for p in parts]
        basename_l = lower_parts[-1]

        if ".claude" in lower_parts:
            dot_claude.append(path)

        if etype == "blob":
            if basename_l in ("claude.md", "claude.local.md"):
                claude_md.append(path)
            elif basename_l in (".mcp.json", "mcp.json"):
                mcp_configs.append(path)
            elif (
                len(parts) == 3
                and lower_parts[0] == ".github"
                and lower_parts[1] == "workflows"
                and (basename_l.endswith(".yml") or basename_l.endswith(".yaml"))
            ):
                workflows.append(path)
            elif len(parts) == 1 and basename_l in DOC_FILENAMES:
                root_docs.append(path)

    return {
        "dot_claude_paths": sorted(dot_claude)[:50],
        "claude_md_paths": sorted(claude_md)[:20],
        "mcp_paths": sorted(mcp_configs)[:10],
        "workflow_paths": sorted(workflows)[:MAX_WORKFLOW_FILES_TO_INSPECT],
        "doc_paths": sorted(root_docs)[:MAX_DOC_FILES_TO_INSPECT],
    }


def inspect_workflow_content(path: str, text: str) -> WorkflowRefHit | None:
    """Inspect a GitHub Actions YAML workflow for Claude actions, CLI calls, or Anthropic secrets."""
    matches: list[str] = []
    uses_action = False
    uses_secret = False

    for m in CLAUDE_ACTION_RE.findall(text):
        uses_action = True
        if m not in matches:
            matches.append(m)

    for m in CLAUDE_CLI_WORKFLOW_RE.findall(text):
        uses_action = True
        cleaned = m.strip()
        if cleaned not in matches:
            matches.append(cleaned)

    for m in ANTHROPIC_SECRET_RE.findall(text):
        uses_secret = True
        if m not in matches:
            matches.append(m)

    if not matches:
        return None
    return WorkflowRefHit(
        path=path,
        matches=matches[:10],
        uses_claude_action=uses_action,
        uses_anthropic_secret=uses_secret,
    )


def inspect_doc_content(path: str, text: str) -> TextRefHit | None:
    """Inspect documentation / README / AGENTS.md for Claude or Anthropic references."""
    found = sorted({m.group(0).strip() for m in DOC_BROAD_ANTHROPIC_RE.finditer(text)})
    if not found:
        return None
    return TextRefHit(path=path, category="docs", matches=found[:10])


def inspect_mcp_content(path: str, text: str) -> TextRefHit | None:
    """Inspect .mcp.json for Anthropic or Claude references."""
    found = sorted({m.group(0).strip() for m in DOC_BROAD_ANTHROPIC_RE.finditer(text)})
    if not found:
        return None
    return TextRefHit(path=path, category="mcp", matches=found[:10])


def collect_references(
    client: GitHubClient,
    owner: str,
    name: str,
    branch: str,
    tree_entries: list[dict[str, Any]],
    *,
    sbom_claude_actions: list[str] | None = None,
    already_scored_api_paths: set[str] | None = None,
    is_anthropic_org: bool = False,
    prefetched_code_items: list[dict[str, Any]] | None = None,
) -> ReferencesEvidence:
    """Collect Pillar 4 evidence: .claude/, CLAUDE.md, CI workflows, MCP configs, and code/doc refs."""
    tree_hits = scan_tree_for_claude_artifacts(tree_entries)
    already_scored = already_scored_api_paths or set()

    workflow_hits: list[WorkflowRefHit] = []
    for wf_path in tree_hits["workflow_paths"]:
        text = client.get_raw_file(owner, name, branch, wf_path)
        if not text:
            continue
        hit = inspect_workflow_content(wf_path, text)
        if hit:
            workflow_hits.append(hit)

    mcp_hits: list[TextRefHit] = []
    for mcp_path in tree_hits["mcp_paths"]:
        text = client.get_raw_file(owner, name, branch, mcp_path)
        if not text:
            continue
        hit = inspect_mcp_content(mcp_path, text)
        if hit:
            mcp_hits.append(hit)

    doc_hits: list[TextRefHit] = []
    seen_doc_paths: set[str] = set()
    for doc_path in tree_hits["doc_paths"]:
        text = client.get_raw_file(owner, name, branch, doc_path)
        if not text:
            continue
        hit = inspect_doc_content(doc_path, text)
        if hit:
            doc_hits.append(hit)
            seen_doc_paths.add(doc_path)

    source_hits: list[TextRefHit] = []
    if not is_anthropic_org:
        if prefetched_code_items is not None:
            items = prefetched_code_items
        else:
            query = (
                f'repo:{owner}/{name} ("claude-sonnet" OR "claude-opus" OR "claude-haiku" '
                f'OR "claude-3-" OR "anthropic.com" OR "ANTHROPIC_API_KEY")'
            )
            items = client.search_code(query, per_page=15)
        seen_src: set[str] = set()
        for item in items:
            path = str(item.get("path") or "")
            if not path or path in already_scored or path in seen_src or path in seen_doc_paths:
                continue
            # Avoid double-counting .claude/, CLAUDE.md, and workflow files already tracked above
            lower_parts = [p.lower() for p in PurePosixPath(path).parts]
            if ".claude" in lower_parts or lower_parts[-1] in ("claude.md", "claude.local.md"):
                continue
            if len(lower_parts) >= 2 and lower_parts[0] == ".github" and lower_parts[1] == "workflows":
                continue

            if is_test_or_doc_path(path):
                doc_hits.append(TextRefHit(path=path, category="docs", matches=["code_search_match"]))
                seen_doc_paths.add(path)
            else:
                source_hits.append(TextRefHit(path=path, category="source", matches=["code_search_match"]))
                seen_src.add(path)

    return ReferencesEvidence(
        dot_claude_paths=tree_hits["dot_claude_paths"],
        claude_md_paths=tree_hits["claude_md_paths"],
        mcp_config_hits=mcp_hits,
        workflow_hits=workflow_hits,
        sbom_claude_actions=sorted(set(sbom_claude_actions or [])),
        source_ref_hits=source_hits[:15],
        doc_ref_hits=doc_hits[:15],
    )
