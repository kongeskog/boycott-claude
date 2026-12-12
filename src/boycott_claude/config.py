"""Configuration, path resolution, and scoring constants."""

from __future__ import annotations

import os
from pathlib import Path

SCHEMA_VERSION = 1

# Only Anthropic's official corporate GitHub org auto-drops to score 0.
# All other orgs are scored strictly from observable commits, contributors,
# dependencies, and Claude/Anthropic references.
DIRECT_ANTHROPIC_ORGS: frozenset[str] = frozenset({"anthropics"})

# Sampling and traversal limits
RECENT_COMMIT_WINDOW = 200
TOP_CONTRIBUTORS_LIMIT = 30
MAX_TRANSITIVE_DEPTH = 3
MAX_WORKFLOW_FILES_TO_INSPECT = 20
MAX_DOC_FILES_TO_INSPECT = 6
MAX_MANIFEST_FILES_TO_INSPECT = 25
DEFAULT_CACHE_TTL_SECONDS = 6 * 3600  # 6 hours

# Scoring constants
TRANSITIVE_COMPOSITE_WEIGHT = 0.75
REFERENCES_PENALTY_CAP = 45
TRANSITIVE_UPSTREAM_PENALTY_CAP = 75

# Paths relative to the index root
DATA_DIR_NAME = "data"
INDEX_DIR_NAME = "index"
REPOS_DIR_NAME = "repos"
ANTHROPIC_PACKAGES_FILE = "anthropic_packages.json"
ALTERNATIVES_FILE = "alternatives.json"
WATCHLIST_FILE = "watchlist.json"
CRAWL_STATE_FILE = "crawl_state.json"
LIBRARIES_INDEX_FILE = "libraries.json"
LEADERBOARD_FILE = "LEADERBOARD.md"
README_FILE = "README.md"


def resolve_index_root(explicit: str | Path | None = None) -> Path:
    """Resolve the boycott-claude repository / index root directory."""
    if explicit is not None:
        return Path(explicit).expanduser().resolve()

    env_path = os.environ.get("BOYCOTT_CLAUDE_INDEX")
    if env_path:
        return Path(env_path).expanduser().resolve()

    # Editable install: <repo>/src/boycott_claude/config.py -> parents[2] is <repo>
    pkg_repo_root = Path(__file__).resolve().parents[2]
    if (pkg_repo_root / DATA_DIR_NAME / ANTHROPIC_PACKAGES_FILE).exists():
        return pkg_repo_root

    return Path.cwd().resolve()


def get_cache_dir() -> Path:
    """Return the local HTTP/metadata cache directory."""
    env_cache = os.environ.get("BOYCOTT_CLAUDE_CACHE_DIR")
    if env_cache:
        return Path(env_cache).expanduser().resolve()
    return Path.home() / ".cache" / "boycott-claude"
