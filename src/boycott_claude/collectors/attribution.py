"""Pillar 1 collector: Contributor & commit attribution (Claude AI & Anthropic staff)."""

from __future__ import annotations

import re
from typing import Any

from boycott_claude.config import DIRECT_ANTHROPIC_ORGS, TOP_CONTRIBUTORS_LIMIT
from boycott_claude.github_client import GitHubClient
from boycott_claude.models import AttributionEvidence, MatchedContributor

# Matches Co-Authored-By trailers identifying Claude AI while ignoring unrelated humans named Claude.
CLAUDE_COAUTHOR_RE = re.compile(
    r"^Co-Authored-By:\s*(?:"
    r"[^\n]*\bclaude\b[^\n]*<[^>]*@anthropic\.com>|"
    r"[^\n]*<noreply@anthropic\.com>|"
    r"[^\n]*<claude@anthropic\.com>|"
    r"[^\n]*\bclaude(?:[\s\-]+(?:code|opus|sonnet|haiku|[34](?:\.\d)?)|\[bot\])\b"
    r")",
    re.IGNORECASE | re.MULTILINE,
)

GENERATED_WITH_CLAUDE_RE = re.compile(
    r"Generated\s+with\s+\[?Claude(?:\s+Code)?\]?",
    re.IGNORECASE,
)

ANTHROPIC_WORD_RE = re.compile(r"\banthropic\b", re.IGNORECASE)

CLAUDE_BOT_EMAILS = frozenset({"noreply@anthropic.com", "claude@anthropic.com"})
CLAUDE_BOT_LOGINS = frozenset({"claude[bot]", "anthropic-bot", "anthropic[bot]"})


def is_claude_commit(
    message: str,
    *,
    author_email: str = "",
    author_login: str = "",
    committer_email: str = "",
    committer_login: str = "",
) -> bool:
    """Return True if a commit is authored or co-authored by Claude AI."""
    ae = (author_email or "").strip().lower()
    ce = (committer_email or "").strip().lower()
    al = (author_login or "").strip().lower()
    cl = (committer_login or "").strip().lower()

    if ae in CLAUDE_BOT_EMAILS or ce in CLAUDE_BOT_EMAILS:
        return True
    if al in CLAUDE_BOT_LOGINS or cl in CLAUDE_BOT_LOGINS:
        return True
    if message and (CLAUDE_COAUTHOR_RE.search(message) or GENERATED_WITH_CLAUDE_RE.search(message)):
        return True
    return False


def is_anthropic_staff_commit(
    *,
    author_email: str = "",
    author_company: str | None = None,
) -> bool:
    """Return True if a commit was authored by a human Anthropic employee."""
    ae = (author_email or "").strip().lower()
    if ae in CLAUDE_BOT_EMAILS:
        return False
    if ae.endswith("@anthropic.com"):
        return True
    if author_company and ANTHROPIC_WORD_RE.search(author_company):
        return True
    return False


def analyze_recent_commits(commits: list[dict[str, Any]]) -> dict[str, Any]:
    """Analyze a list of GraphQL commit nodes for Claude AI and Anthropic staff authorship."""
    sampled = len(commits)
    claude_count = 0
    staff_count = 0
    claude_shas: list[str] = []
    seen_profiles: dict[str, dict[str, Any]] = {}

    for node in commits:
        msg = str(node.get("message") or "")
        author = node.get("author") or {}
        committer = node.get("committer") or {}
        author_user = author.get("user") or {}
        committer_user = committer.get("user") or {}

        author_email = str(author.get("email") or "")
        author_login = str(author_user.get("login") or "")
        author_company = author_user.get("company")
        committer_email = str(committer.get("email") or "")
        committer_login = str(committer_user.get("login") or "")

        if author_login and author_login not in seen_profiles:
            seen_profiles[author_login] = {
                "company": author_company,
                "bio": author_user.get("bio"),
            }

        if is_claude_commit(
            msg,
            author_email=author_email,
            author_login=author_login,
            committer_email=committer_email,
            committer_login=committer_login,
        ):
            claude_count += 1
            oid = str(node.get("oid") or "")
            if oid and len(claude_shas) < 10:
                claude_shas.append(oid[:12])
        elif is_anthropic_staff_commit(
            author_email=author_email,
            author_company=author_company,
        ):
            staff_count += 1

    return {
        "sampled": sampled,
        "claude_commits": claude_count,
        "claude_ratio": round(claude_count / sampled, 4) if sampled else 0.0,
        "claude_shas": claude_shas,
        "staff_commits": staff_count,
        "staff_ratio": round(staff_count / sampled, 4) if sampled else 0.0,
        "seen_profiles": seen_profiles,
    }


def collect_attribution(
    client: GitHubClient,
    owner: str,
    name: str,
    repo_meta: dict[str, Any],
    recent_commits: list[dict[str, Any]],
) -> AttributionEvidence:
    """Collect Pillar 1 attribution evidence for `owner/name`."""
    owner_login = str((repo_meta.get("owner") or {}).get("login") or owner)
    is_org = owner_login.lower() in DIRECT_ANTHROPIC_ORGS

    branch_ref = repo_meta.get("defaultBranchRef") or {}
    total_commits = int(((branch_ref.get("target") or {}).get("history") or {}).get("totalCount") or 0)
    total_merged_prs = int((repo_meta.get("pullRequests") or {}).get("totalCount") or 0)

    commit_stats = analyze_recent_commits(recent_commits)
    seen_profiles: dict[str, dict[str, Any]] = commit_stats["seen_profiles"]

    # All-time search counts (skipped if already owned by `anthropics` to save search quota)
    all_time_claude_commits = commit_stats["claude_commits"]
    merged_claude_prs = 0
    if not is_org:
        coauthor_hits = client.search_commits_count(
            f'repo:{owner}/{name} "Co-Authored-By: Claude"'
        )
        noreply_hits = client.search_commits_count(
            f'repo:{owner}/{name} "noreply@anthropic.com"'
        )
        all_time_claude_commits = max(
            commit_stats["claude_commits"],
            coauthor_hits,
            noreply_hits,
        )

        if total_merged_prs > 0:
            gen_pr_hits = client.search_issues_count(
                f'repo:{owner}/{name} is:pr is:merged "Generated with Claude Code"'
            )
            bot_pr_hits = client.search_issues_count(
                f"repo:{owner}/{name} is:pr is:merged author:app/claude"
            )
            merged_claude_prs = max(gen_pr_hits, bot_pr_hits)

    merged_claude_pr_ratio = (
        round(min(1.0, merged_claude_prs / total_merged_prs), 4)
        if total_merged_prs > 0 and merged_claude_prs > 0
        else 0.0
    )

    # Top contributors profile audit
    matched_contributors: list[MatchedContributor] = []
    top_total_commits = 0
    staff_commits_sum = 0
    if not is_org:
        contributors = client.get_contributors(owner, name, limit=TOP_CONTRIBUTORS_LIMIT)
        top_total_commits = sum(int(c.get("contributions") or 0) for c in contributors)
        profile_lookups = 0

        for contrib in contributors:
            login = str(contrib.get("login") or "")
            count = int(contrib.get("contributions") or 0)
            if not login or count <= 0:
                continue
            share = round(count / top_total_commits, 4) if top_total_commits else 0.0

            if login.lower() in CLAUDE_BOT_LOGINS:
                matched_contributors.append(
                    MatchedContributor(
                        login=login,
                        commits=count,
                        commit_share=share,
                        match_reason="claude_bot_contributor",
                    )
                )
                continue

            if contrib.get("type") == "Bot" or login.endswith("[bot]"):
                continue

            profile = seen_profiles.get(login)
            if profile is None and profile_lookups < 20:
                raw_profile = client.get_user_profile(login)
                profile_lookups += 1
                if raw_profile:
                    profile = {
                        "company": raw_profile.get("company"),
                        "bio": raw_profile.get("bio"),
                    }

            if profile:
                company = str(profile.get("company") or "")
                bio = str(profile.get("bio") or "")
                if company and ANTHROPIC_WORD_RE.search(company):
                    staff_commits_sum += count
                    matched_contributors.append(
                        MatchedContributor(
                            login=login,
                            commits=count,
                            commit_share=share,
                            match_reason="profile_company_anthropic",
                            company=company.strip(),
                        )
                    )
                elif bio and re.search(r"(?:at|@)\s*anthropic\b|anthropic\s+(?:engineer|researcher|staff|team)", bio, re.IGNORECASE):
                    staff_commits_sum += count
                    matched_contributors.append(
                        MatchedContributor(
                            login=login,
                            commits=count,
                            commit_share=share,
                            match_reason="profile_bio_anthropic",
                            company=company.strip() or None,
                        )
                    )

    staff_contributor_share = (
        round(staff_commits_sum / top_total_commits, 4) if top_total_commits else 0.0
    )

    return AttributionEvidence(
        is_anthropic_org=is_org,
        owner_login=owner_login,
        recent_commits_sampled=commit_stats["sampled"],
        recent_claude_commits=commit_stats["claude_commits"],
        recent_claude_commit_ratio=commit_stats["claude_ratio"],
        recent_claude_commit_shas=commit_stats["claude_shas"],
        recent_staff_commits=commit_stats["staff_commits"],
        recent_staff_commit_ratio=commit_stats["staff_ratio"],
        total_commits_default_branch=total_commits,
        all_time_claude_commits=all_time_claude_commits,
        total_merged_prs=total_merged_prs,
        merged_claude_prs=merged_claude_prs,
        merged_claude_pr_ratio=merged_claude_pr_ratio,
        top_contributors_total_commits=top_total_commits,
        matched_staff_contributors=matched_contributors,
        staff_contributor_share=staff_contributor_share,
    )
