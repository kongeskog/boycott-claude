"""Unit tests for automatic GitHub repo discovery and watchlist loading."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from boycott_claude.discover import (
    default_crawl_state,
    discover_github_repos,
    is_crawl_exhausted,
    load_watchlist,
    pull_next_crawl_batch,
)


class _FakeSearchClient:
    def __init__(self, pages: dict[tuple[str, int], list[dict[str, Any]]]) -> None:
        self.pages = pages

    def search_repositories(
        self,
        query: str,
        *,
        sort: str = "stars",
        order: str = "desc",
        per_page: int = 30,
        page: int = 1,
    ) -> list[dict[str, Any]]:
        for (lang, p), items in self.pages.items():
            if f"language:{lang}" in query and p == page:
                return items
        return []


def test_discover_round_robin_skips_indexed_and_awesome_lists() -> None:
    fake = _FakeSearchClient(
        {
            ("Python", 1): [
                {"full_name": "already/indexed", "name": "indexed", "topics": []},
                {"full_name": "vinta/awesome-python", "name": "awesome-python", "topics": ["awesome"]},
                {"full_name": "pallets/flask", "name": "flask", "topics": ["web"]},
                {"full_name": "encode/httpx", "name": "httpx", "topics": ["http"]},
            ],
            ("Rust", 1): [
                {"full_name": "serde-rs/serde", "name": "serde", "topics": ["serialization"]},
                {"full_name": "BurntSushi/ripgrep", "name": "ripgrep", "topics": ["cli"]},
            ],
        }
    )

    found = discover_github_repos(
        fake,  # type: ignore[arg-type]
        existing_slugs={"already/indexed"},
        limit=3,
        languages=("Python", "Rust"),
    )
    slugs = [slug for slug, _ in found]
    assert slugs == ["pallets/flask", "serde-rs/serde", "encode/httpx"]


def test_load_watchlist_parses_and_deduplicates(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "watchlist.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "repos": [
                    {"repo": "pallets/flask", "categories": ["web"]},
                    {"repo": "Pallets/Flask", "categories": ["dup"]},
                    "https://github.com/serde-rs/serde",
                ],
            }
        ),
        encoding="utf-8",
    )
    items = load_watchlist(tmp_path)
    assert items == [("pallets/flask", ["web"]), ("serde-rs/serde", [])]


def test_star_window_cursor_bypasses_1000_result_cap_and_exhausts_cleanly() -> None:
    class _StarWindowClient:
        def __init__(self) -> None:
            self.queries: list[tuple[str, int]] = []

        def search_repositories(
            self,
            query: str,
            *,
            sort: str = "stars",
            order: str = "desc",
            per_page: int = 100,
            page: int = 1,
        ) -> list[dict[str, Any]]:
            self.queries.append((query, page))
            if "stars:>=100" in query and page == 10:
                # Simulate hitting page 10 full 100 items with lowest star count 500
                return [
                    {
                        "full_name": f"org/repo-p10-{i}",
                        "name": f"repo-p10-{i}",
                        "stargazers_count": 600 - i,
                        "topics": [],
                    }
                    for i in range(100)
                ]
            if "stars:100..501" in query and page == 1:
                return [
                    {
                        "full_name": "org/repo-window2",
                        "name": "repo-window2",
                        "stargazers_count": 250,
                        "topics": [],
                    }
                ]
            return []

    client = _StarWindowClient()
    state = default_crawl_state(min_stars=100, languages=("Python",))
    state["languages"]["Python"]["page"] = 10

    batch1 = pull_next_crawl_batch(
        client,  # type: ignore[arg-type]
        state,
        existing_slugs=set(),
        batch_size=5,
        languages=("Python",),
    )
    assert len(batch1) == 5
    # Cursor moved past page 10 into star window <= 501 (lowest stars on page 10 was 501)
    assert state["languages"]["Python"]["max_stars"] == 501
    assert state["languages"]["Python"]["page"] == 1
    assert len(state["pending_queue"]) == 95
    assert is_crawl_exhausted(state, ("Python",)) is False

    # Drain remaining queue + fetch second window -> marks exhausted cleanly
    state["pending_queue"] = []
    batch2 = pull_next_crawl_batch(
        client,  # type: ignore[arg-type]
        state,
        existing_slugs=set(),
        batch_size=5,
        languages=("Python",),
    )
    assert [slug for slug, _ in batch2] == ["org/repo-window2"]
    assert state["languages"]["Python"]["max_stars"] == 249
    # Next pull sees empty results -> marks language exhausted
    batch3 = pull_next_crawl_batch(
        client,  # type: ignore[arg-type]
        state,
        existing_slugs=set(),
        batch_size=5,
        languages=("Python",),
    )
    assert batch3 == []
    assert is_crawl_exhausted(state, ("Python",)) is True
