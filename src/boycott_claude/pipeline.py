"""End-to-end repository scoring pipeline coordinating all four collectors."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from boycott_claude.collectors.attribution import collect_attribution
from boycott_claude.collectors.direct_deps import collect_direct_deps
from boycott_claude.collectors.references import collect_references
from boycott_claude.collectors.transitive_deps import collect_transitive_deps
from boycott_claude.config import RECENT_COMMIT_WINDOW, SCHEMA_VERSION
from boycott_claude.github_client import GitHubClient
from boycott_claude.models import RepoEvidence, RepoReport
from boycott_claude.registries import (
    RegistryClient,
    extract_github_repo_from_url,
    load_anthropic_packages,
)
from boycott_claude.scoring import compute_score

SLUG_RE = re.compile(r"^([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+)$")


def parse_repo_slug(raw: str) -> tuple[str, str]:
    """Parse either `owner/repo` or a GitHub URL into `(owner, repo)`."""
    cleaned = raw.strip().rstrip("/")
    from_url = extract_github_repo_from_url(cleaned)
    if from_url:
        owner, repo = from_url.split("/", 1)
        return owner, repo
    match = SLUG_RE.match(cleaned)
    if not match:
        raise ValueError(f"Invalid GitHub repository slug or URL: {raw!r}")
    return match.group(1), match.group(2)


def score_repository(
    repo_spec: str,
    *,
    index_root: Path,
    github_client: GitHubClient | None = None,
    registry_client: RegistryClient | None = None,
    categories: list[str] | None = None,
    use_cache: bool = True,
) -> RepoReport:
    """Run all four evidence collectors on `owner/repo` and return a scored RepoReport."""
    owner, name = parse_repo_slug(repo_spec)
    anthropic_registry = load_anthropic_packages(index_root)

    own_gh = github_client is None
    own_reg = registry_client is None
    gh = github_client or GitHubClient(use_cache=use_cache)
    reg = registry_client or RegistryClient(use_cache=use_cache)

    try:
        repo_meta, recent_commits = gh.get_repo_overview_and_commits(
            owner, name, commit_window=RECENT_COMMIT_WINDOW
        )
        canonical_slug = str(repo_meta.get("nameWithOwner") or f"{owner}/{name}")
        canonical_owner, canonical_name = canonical_slug.split("/", 1)
        default_branch = str((repo_meta.get("defaultBranchRef") or {}).get("name") or "main")

        tree_entries = gh.get_git_tree(canonical_owner, canonical_name, default_branch)

        # Pillar 1: Attribution
        attr_ev = collect_attribution(
            gh, canonical_owner, canonical_name, repo_meta, recent_commits
        )

        # Shared single code search for Pillars 2 & 4 (halves code-search rate usage)
        broad_code_items: list[dict] | None = None
        if not attr_ev.is_anthropic_org:
            broad_code_items = gh.search_code(
                f'repo:{canonical_owner}/{canonical_name} ("claude-sonnet" OR "claude-opus" '
                f'OR "claude-haiku" OR "claude-3-" OR "anthropic.com" OR "ANTHROPIC_API_KEY")',
                per_page=15,
            )

        # Pillar 2: Direct dependencies
        direct_ev, parsed_deps, published_pkgs = collect_direct_deps(
            gh,
            canonical_owner,
            canonical_name,
            default_branch,
            tree_entries,
            anthropic_registry,
            is_anthropic_org=attr_ev.is_anthropic_org,
            prefetched_code_items=broad_code_items,
        )

        # Pillar 3: Transitive dependencies (Pass 1)
        trans_ev, sbom_claude_actions = collect_transitive_deps(
            gh,
            reg,
            canonical_owner,
            canonical_name,
            parsed_deps,
            published_pkgs,
            anthropic_registry,
        )

        # Pillar 4: Tooling, config & references (.claude/, CLAUDE.md, CI workflows, code/docs)
        already_scored_api = {h.path for h in direct_ev.api_reference_hits}
        refs_ev = collect_references(
            gh,
            canonical_owner,
            canonical_name,
            default_branch,
            tree_entries,
            sbom_claude_actions=sbom_claude_actions,
            already_scored_api_paths=already_scored_api,
            is_anthropic_org=attr_ev.is_anthropic_org,
            prefetched_code_items=broad_code_items,
        )

        evidence = RepoEvidence(
            attribution=attr_ev,
            direct_deps=direct_ev,
            transitive_deps=trans_ev,
            references=refs_ev,
        )
        scores = compute_score(evidence)

        ecosystems = sorted(
            {p.ecosystem for p in published_pkgs}
            | {d.ecosystem for d in parsed_deps}
        )

        return RepoReport(
            schema_version=SCHEMA_VERSION,
            repo=canonical_slug,
            url=str(repo_meta.get("url") or f"https://github.com/{canonical_slug}"),
            scored_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            description=str(repo_meta.get("description") or ""),
            primary_language=((repo_meta.get("primaryLanguage") or {}).get("name")),
            stars=int(repo_meta.get("stargazerCount") or 0),
            archived=bool(repo_meta.get("isArchived") or False),
            default_branch=default_branch,
            ecosystems=ecosystems,
            categories=sorted(set(categories or [])),
            published_packages=published_pkgs,
            scores=scores,
            evidence=evidence,
        )
    finally:
        if own_gh:
            gh.close()
        if own_reg:
            reg.close()
