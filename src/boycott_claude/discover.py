"""Continuous star-window GitHub repository discovery, cursor persistence, and watchlist loader."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from boycott_claude.config import CRAWL_STATE_FILE, DATA_DIR_NAME, SCHEMA_VERSION, WATCHLIST_FILE
from boycott_claude.github_client import GitHubClient
from boycott_claude.pipeline import parse_repo_slug

DEFAULT_DISCOVERY_LANGUAGES: tuple[str, ...] = (
    "Python",
    "TypeScript",
    "JavaScript",
    "Rust",
    "Go",
)

# Skip curated list / awesome / tutorial / book repos that aren't reusable libraries
NON_LIBRARY_TOPICS = frozenset(
    {
        "awesome",
        "awesome-list",
        "book",
        "books",
        "cheatsheet",
        "course",
        "curated-list",
        "directory",
        "interview",
        "interview-questions",
        "learning",
        "list",
        "lists",
        "public-apis",
        "resources",
        "roadmap",
        "tutorial",
        "tutorials",
    }
)


def load_watchlist(index_root: Path) -> list[tuple[str, list[str]]]:
    """Load curated `(owner/repo, categories)` targets from `data/watchlist.json`."""
    path = index_root / DATA_DIR_NAME / WATCHLIST_FILE
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    entries = raw.get("repos") if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        return []

    results: list[tuple[str, list[str]]] = []
    seen: set[str] = set()
    for entry in entries:
        if isinstance(entry, str):
            owner, name = parse_repo_slug(entry)
            cats: list[str] = []
        elif isinstance(entry, dict) and entry.get("repo"):
            owner, name = parse_repo_slug(str(entry["repo"]))
            cats = [str(c).strip() for c in entry.get("categories", []) if str(c).strip()]
        else:
            continue
        slug = f"{owner}/{name}"
        if slug.lower() not in seen:
            seen.add(slug.lower())
            results.append((slug, cats))
    return results


def _is_likely_library_repo(item: dict[str, Any]) -> bool:
    """Filter out awesome-lists, books, tutorials, and archived/forked repos."""
    if item.get("archived") or item.get("fork") or item.get("disabled"):
        return False
    name = str(item.get("name") or "").lower()
    if name.startswith("awesome-") or name in (
        "awesome",
        "free-programming-books",
        "developer-roadmap",
        "public-apis",
    ):
        return False
    topics = {str(t).lower() for t in (item.get("topics") or [])}
    if topics & NON_LIBRARY_TOPICS:
        return False
    return True


def default_crawl_state(
    *,
    min_stars: int = 100,
    languages: tuple[str, ...] = DEFAULT_DISCOVERY_LANGUAGES,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "min_stars": int(min_stars),
        "next_language_index": 0,
        "languages": {
            lang: {
                "max_stars": None,
                "page": 1,
                "exhausted": False,
                "discovered_count": 0,
            }
            for lang in languages
        },
        "pending_queue": [],
        "total_batches_completed": 0,
        "last_batch_at": None,
    }


def crawl_state_path(index_root: Path) -> Path:
    return index_root / DATA_DIR_NAME / CRAWL_STATE_FILE


def load_crawl_state(
    index_root: Path,
    *,
    min_stars: int | None = None,
    languages: tuple[str, ...] = DEFAULT_DISCOVERY_LANGUAGES,
) -> dict[str, Any]:
    """Load `data/crawl_state.json`, initializing missing languages cleanly."""
    path = crawl_state_path(index_root)
    if path.exists():
        state = json.loads(path.read_text(encoding="utf-8"))
    else:
        state = default_crawl_state(
            min_stars=min_stars if min_stars is not None else 100,
            languages=languages,
        )

    if min_stars is not None:
        prev_min = int(state.get("min_stars", 100))
        if min_stars < prev_min:
            # Lowering the floor un-exhausts languages so crawling resumes downward
            for lang_state in (state.get("languages") or {}).values():
                lang_state["exhausted"] = False
                lang_state["page"] = 1
        state["min_stars"] = int(min_stars)

    lang_map = state.setdefault("languages", {})
    for lang in languages:
        lang_map.setdefault(
            lang,
            {
                "max_stars": None,
                "page": 1,
                "exhausted": False,
                "discovered_count": 0,
            },
        )
    state.setdefault("pending_queue", [])
    state.setdefault("next_language_index", 0)
    state.setdefault("total_batches_completed", 0)
    state.setdefault("last_batch_at", None)
    return state


def save_crawl_state(index_root: Path, state: dict[str, Any]) -> Path:
    path = crawl_state_path(index_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    return path


def is_crawl_exhausted(state: dict[str, Any], languages: tuple[str, ...] | None = None) -> bool:
    if state.get("pending_queue"):
        return False
    lang_map = state.get("languages") or {}
    targets = languages or tuple(lang_map.keys())
    return all(bool((lang_map.get(lang) or {}).get("exhausted", False)) for lang in targets)


def _advance_language_cursor(
    client: GitHubClient,
    lang: str,
    lang_state: dict[str, Any],
    *,
    min_stars: int,
    known_slugs: set[str],
    topic: str | None = None,
) -> list[dict[str, Any]]:
    """
    Fetch one 100-item page for `lang` using star-window partitioning so discovery
    never stops at GitHub Search's 1,000-result cap.
    """
    if lang_state.get("exhausted"):
        return []

    max_stars = lang_state.get("max_stars")
    page = int(lang_state.get("page") or 1)

    if max_stars is not None and int(max_stars) < min_stars:
        lang_state["exhausted"] = True
        return []

    star_expr = f"stars:>={min_stars}" if max_stars is None else f"stars:{min_stars}..{int(max_stars)}"
    query = f"language:{lang} {star_expr} archived:false fork:false is:public"
    if topic:
        query += f" topic:{topic}"

    items = client.search_repositories(query, sort="stars", order="desc", per_page=100, page=page)
    if not items:
        lang_state["exhausted"] = True
        return []

    star_counts = [int(it.get("stargazers_count") or 0) for it in items]
    lowest_stars = min(star_counts) if star_counts else None

    fresh: list[dict[str, Any]] = []
    for item in items:
        full_name = str(item.get("full_name") or "").strip()
        if not full_name or "/" not in full_name:
            continue
        if full_name.lower() in known_slugs:
            continue
        if not _is_likely_library_repo(item):
            continue
        cats = [topic.lower()] if topic else []
        fresh.append(
            {
                "repo": full_name,
                "categories": cats,
                "stars": int(item.get("stargazers_count") or 0),
                "language": lang,
            }
        )
        known_slugs.add(full_name.lower())

    # Advance cursor monotonically past the 1,000-result (page 10) boundary
    if len(items) < 100:
        if max_stars is None or lowest_stars is None or lowest_stars <= min_stars:
            lang_state["exhausted"] = True
        else:
            lang_state["max_stars"] = lowest_stars - 1
            lang_state["page"] = 1
    elif page >= 10:
        if lowest_stars is None:
            lang_state["exhausted"] = True
        elif max_stars is None or lowest_stars < int(max_stars):
            lang_state["max_stars"] = lowest_stars
            lang_state["page"] = 1
        else:
            # All 1,000 results in this window share the exact same star count; step strictly downward
            next_max = lowest_stars - 1
            if next_max < min_stars:
                lang_state["exhausted"] = True
            else:
                lang_state["max_stars"] = next_max
                lang_state["page"] = 1
    else:
        lang_state["page"] = page + 1

    lang_state["discovered_count"] = int(lang_state.get("discovered_count") or 0) + len(fresh)
    return fresh


def pull_next_crawl_batch(
    client: GitHubClient,
    state: dict[str, Any],
    *,
    existing_slugs: set[str],
    batch_size: int = 25,
    languages: tuple[str, ...] = DEFAULT_DISCOVERY_LANGUAGES,
    topic: str | None = None,
    max_search_calls: int = 15,
) -> list[tuple[str, list[str]]]:
    """
    Pop up to `batch_size` unindexed repositories using `state["pending_queue"]`
    and round-robin star-window cursor queries across `languages`.
    Mutates `state` in place so callers can persist it after scoring.
    """
    min_stars = int(state.get("min_stars") or 100)
    known = {s.lower() for s in existing_slugs}

    # Prune any already-indexed repos from persisted queue
    queue: list[dict[str, Any]] = []
    for entry in state.get("pending_queue") or []:
        slug = str(entry.get("repo") or "").strip()
        if slug and slug.lower() not in known:
            known.add(slug.lower())
            queue.append(entry)

    lang_map = state.setdefault("languages", {})
    lang_list = list(languages)
    idx = int(state.get("next_language_index") or 0) % max(1, len(lang_list))
    search_calls = 0

    while len(queue) < batch_size and search_calls < max_search_calls:
        active = [l for l in lang_list if not (lang_map.get(l) or {}).get("exhausted", False)]
        if not active:
            break

        # Advance to next non-exhausted language round-robin
        lang = lang_list[idx % len(lang_list)]
        idx = (idx + 1) % len(lang_list)
        lang_state = lang_map.setdefault(
            lang,
            {"max_stars": None, "page": 1, "exhausted": False, "discovered_count": 0},
        )
        if lang_state.get("exhausted"):
            continue

        fresh = _advance_language_cursor(
            client,
            lang,
            lang_state,
            min_stars=min_stars,
            known_slugs=known,
            topic=topic,
        )
        search_calls += 1
        if fresh:
            # Interleave freshly discovered items cleanly at the tail of the queue
            queue.extend(fresh)

    selected_entries = queue[:batch_size]
    state["pending_queue"] = queue[batch_size:]
    state["next_language_index"] = idx
    state["last_batch_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    return [(str(e["repo"]), list(e.get("categories") or [])) for e in selected_entries]


def discover_github_repos(
    client: GitHubClient,
    *,
    existing_slugs: set[str],
    limit: int = 10,
    languages: tuple[str, ...] = DEFAULT_DISCOVERY_LANGUAGES,
    min_stars: int = 2000,
    topic: str | None = None,
    max_pages_per_language: int = 3,
) -> list[tuple[str, list[str]]]:
    """
    Stateless helper to discover up to `limit` unindexed popular open-source repositories
    round-robin across languages.
    """
    if limit <= 0 or not languages:
        return []

    known = {s.lower() for s in existing_slugs}
    selected: list[tuple[str, list[str]]] = []

    lang_queues: dict[str, list[tuple[str, list[str]]]] = {lang: [] for lang in languages}
    lang_pages: dict[str, int] = {lang: 1 for lang in languages}
    exhausted: set[str] = set()

    def _refill(lang: str) -> None:
        while lang not in exhausted and not lang_queues[lang]:
            page = lang_pages[lang]
            if page > max_pages_per_language:
                exhausted.add(lang)
                return
            lang_pages[lang] = page + 1
            query = f"language:{lang} stars:>={min_stars} archived:false fork:false is:public"
            if topic:
                query += f" topic:{topic}"
            items = client.search_repositories(query, sort="stars", order="desc", per_page=30, page=page)
            if not items:
                exhausted.add(lang)
                return
            for item in items:
                full_name = str(item.get("full_name") or "").strip()
                if not full_name or "/" not in full_name:
                    continue
                if full_name.lower() in known:
                    continue
                if not _is_likely_library_repo(item):
                    continue
                cats = [topic.lower()] if topic else []
                lang_queues[lang].append((full_name, cats))
            if len(items) < 30:
                exhausted.add(lang)

    while len(selected) < limit and (len(exhausted) < len(languages) or any(lang_queues.values())):
        progressed = False
        for lang in languages:
            if len(selected) >= limit:
                break
            if lang in exhausted and not lang_queues[lang]:
                continue
            if not lang_queues[lang]:
                _refill(lang)
            while lang_queues[lang]:
                slug, cats = lang_queues[lang].pop(0)
                if slug.lower() in known:
                    continue
                known.add(slug.lower())
                selected.append((slug, cats))
                progressed = True
                break
        if not progressed:
            break

    return selected
