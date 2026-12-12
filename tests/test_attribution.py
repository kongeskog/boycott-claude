"""Unit tests for Pillar 1 contributor & commit attribution detection."""

from __future__ import annotations

from boycott_claude.collectors.attribution import (
    analyze_recent_commits,
    is_anthropic_staff_commit,
    is_claude_commit,
)


def test_claude_coauthor_variants_match() -> None:
    messages = [
        "feat: parser\n\nCo-Authored-By: Claude <noreply@anthropic.com>",
        "fix: bug\n\nCo-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>",
        "chore: docs\n\nCo-Authored-By: Claude Sonnet 4.5 (1M context) <noreply@anthropic.com>",
        "refactor: loop\n\nCo-Authored-By: Claude Code <claude@example.com>",
        "feat: add endpoint\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)",
    ]
    for msg in messages:
        assert is_claude_commit(msg) is True, f"Expected Claude match for: {msg!r}"


def test_unrelated_human_named_claude_does_not_match() -> None:
    assert is_claude_commit(
        "fix: math\n\nCo-Authored-By: Claude Shannon <claude@mit.edu>",
        author_email="jean-claude@example.org",
        author_login="claude",
    ) is False
    assert is_claude_commit(
        "docs: mention Claude Monet painting",
        author_email="curator@museum.org",
        author_login="curator",
    ) is False


def test_claude_bot_email_and_login_match() -> None:
    assert is_claude_commit("simple commit", author_email="noreply@anthropic.com") is True
    assert is_claude_commit("simple commit", author_login="claude[bot]") is True
    assert is_claude_commit("simple commit", committer_email="claude@anthropic.com") is True


def test_anthropic_staff_vs_claude_bot_email() -> None:
    assert is_anthropic_staff_commit(author_email="jane@anthropic.com") is True
    assert is_anthropic_staff_commit(author_email="jane@gmail.com", author_company="@Anthropic") is True
    # Claude AI bot emails must NOT be double-counted as human staff
    assert is_anthropic_staff_commit(author_email="noreply@anthropic.com") is False
    assert is_anthropic_staff_commit(author_email="claude@anthropic.com") is False
    assert is_anthropic_staff_commit(author_email="dev@example.com", author_company="Acme Corp") is False


def test_analyze_recent_commits_counts_and_ratios() -> None:
    commits = [
        {
            "oid": "aaaa111122223333",
            "message": "feat: x\n\nCo-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>",
            "author": {"email": "dev@example.com", "user": {"login": "dev1", "company": None}},
            "committer": {"email": "dev@example.com", "user": {"login": "dev1"}},
        },
        {
            "oid": "bbbb111122223333",
            "message": "fix: y",
            "author": {"email": "alice@anthropic.com", "user": {"login": "alice", "company": "Anthropic"}},
            "committer": {"email": "alice@anthropic.com", "user": {"login": "alice"}},
        },
        {
            "oid": "cccc111122223333",
            "message": "chore: z",
            "author": {"email": "bob@example.com", "user": {"login": "bob", "company": "Independent"}},
            "committer": {"email": "bob@example.com", "user": {"login": "bob"}},
        },
        {
            "oid": "dddd111122223333",
            "message": "docs: w",
            "author": {"email": "claude@mit.edu", "user": {"login": "cshannon", "company": "MIT"}},
            "committer": {"email": "claude@mit.edu", "user": {"login": "cshannon"}},
        },
    ]
    res = analyze_recent_commits(commits)
    assert res["sampled"] == 4
    assert res["claude_commits"] == 1
    assert res["claude_ratio"] == 0.25
    assert res["claude_shas"] == ["aaaa11112222"]
    assert res["staff_commits"] == 1
    assert res["staff_ratio"] == 0.25
    assert "alice" in res["seen_profiles"]
