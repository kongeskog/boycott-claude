"""Authenticated GitHub API client with rate-limit pacing and TTL disk caching."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx

from boycott_claude.config import DEFAULT_CACHE_TTL_SECONDS, RECENT_COMMIT_WINDOW, get_cache_dir

GITHUB_API_BASE = "https://api.github.com"

REPO_OVERVIEW_QUERY = """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    nameWithOwner
    url
    description
    stargazerCount
    isArchived
    primaryLanguage { name }
    owner { login __typename }
    pullRequests(states: MERGED) { totalCount }
    defaultBranchRef {
      name
      target {
        ... on Commit {
          history(first: 100, after: $cursor) {
            totalCount
            pageInfo { hasNextPage endCursor }
            nodes {
              oid
              authoredDate
              message
              author {
                name
                email
                user { login company bio }
              }
              committer {
                name
                email
                user { login }
              }
            }
          }
        }
      }
    }
  }
}
"""


def resolve_github_token(explicit: str | None = None) -> str | None:
    """Resolve a GitHub token from argument, environment, or `gh auth token`."""
    if explicit:
        return explicit.strip()
    for env_var in ("GITHUB_TOKEN", "GH_TOKEN"):
        val = os.environ.get(env_var)
        if val and val.strip():
            return val.strip()
    try:
        res = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return None


class GitHubClient:
    """Thin, rate-limit-aware GitHub REST + GraphQL client with disk caching."""

    def __init__(
        self,
        token: str | None = None,
        cache_dir: Path | None = None,
        cache_ttl: int = DEFAULT_CACHE_TTL_SECONDS,
        use_cache: bool = True,
        timeout: float = 20.0,
        max_rate_wait: float = 65.0,
    ) -> None:
        self.token = resolve_github_token(token)
        self.use_cache = use_cache
        self.cache_ttl = cache_ttl
        self.max_rate_wait = max_rate_wait
        self.cache_dir = (cache_dir or get_cache_dir()) / "github"
        if self.use_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "boycott-claude/0.1.0",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        self._client = httpx.Client(base_url=GITHUB_API_BASE, headers=headers, timeout=timeout)
        self._last_bucket_call: dict[str, float] = {}
        self._bucket_limits: dict[str, tuple[int, float]] = {}
        self._min_interval: dict[str, float] = {
            "core": 0.0,
            "graphql": 0.0,
            "search": 0.5,
            "code_search": 1.3,
        }

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> GitHubClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _cache_path(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def _read_cache(self, key: str) -> tuple[bool, Any]:
        if not self.use_cache:
            return False, None
        path = self._cache_path(key)
        if not path.exists():
            return False, None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if time.time() - float(payload.get("ts", 0)) <= self.cache_ttl:
                return True, payload.get("data")
        except (OSError, ValueError, TypeError):
            return False, None
        return False, None

    def _write_cache(self, key: str, data: Any) -> None:
        if not self.use_cache:
            return
        try:
            self._cache_path(key).write_text(
                json.dumps({"ts": time.time(), "data": data}),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _pace(self, bucket: str) -> None:
        # Respect live remaining quota from prior GitHub rate-limit headers
        if bucket in self._bucket_limits:
            remaining, reset_ts = self._bucket_limits[bucket]
            if remaining <= 1:
                wait = reset_ts - time.time() + 1.0
                if 0 < wait <= self.max_rate_wait:
                    time.sleep(wait)

        min_gap = self._min_interval.get(bucket, 0.0)
        if min_gap <= 0:
            return
        last = self._last_bucket_call.get(bucket, 0.0)
        elapsed = time.monotonic() - last
        if elapsed < min_gap:
            time.sleep(min_gap - elapsed)
        self._last_bucket_call[bucket] = time.monotonic()

    def _record_rate_headers(self, bucket: str, resp: httpx.Response) -> None:
        rem = resp.headers.get("X-RateLimit-Remaining")
        rst = resp.headers.get("X-RateLimit-Reset")
        if rem is not None and rst is not None and rem.isdigit() and rst.isdigit():
            self._bucket_limits[bucket] = (int(rem), float(rst))

    def _request_with_retry(
        self,
        method: str,
        url: str,
        *,
        bucket: str = "core",
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response | None:
        for attempt in range(3):
            self._pace(bucket)
            try:
                resp = self._client.request(
                    method,
                    url,
                    params=params,
                    json=json_body,
                    headers=headers,
                )
            except httpx.HTTPError:
                if attempt == 2:
                    return None
                time.sleep(1.5 * (attempt + 1))
                continue

            self._record_rate_headers(bucket, resp)

            if resp.status_code in (403, 429):
                remaining = resp.headers.get("X-RateLimit-Remaining")
                retry_after = resp.headers.get("Retry-After")
                reset_ts = resp.headers.get("X-RateLimit-Reset")
                wait_seconds = 0.0
                if retry_after and retry_after.isdigit():
                    wait_seconds = float(retry_after)
                elif remaining == "0" and reset_ts and reset_ts.isdigit():
                    wait_seconds = max(1.0, float(reset_ts) - time.time() + 1.0)
                elif "rate limit" in resp.text.lower():
                    wait_seconds = 5.0 * (attempt + 1)

                if 0 < wait_seconds <= self.max_rate_wait and attempt < 2:
                    time.sleep(wait_seconds)
                    continue
                return resp

            return resp
        return None

    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        cache_key = f"gql:{query}:{json.dumps(variables, sort_keys=True)}"
        hit, cached = self._read_cache(cache_key)
        if hit:
            return cached

        resp = self._request_with_retry(
            "POST",
            "/graphql",
            bucket="graphql",
            json_body={"query": query, "variables": variables},
        )
        if resp is None or resp.status_code != 200:
            status = resp.status_code if resp is not None else "network_error"
            detail = resp.text[:300] if resp is not None else "request failed"
            raise RuntimeError(f"GitHub GraphQL error ({status}): {detail}")

        payload = resp.json()
        if payload.get("errors") and not payload.get("data"):
            raise RuntimeError(f"GitHub GraphQL errors: {payload['errors']}")

        self._write_cache(cache_key, payload)
        return payload

    def rest_get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        bucket: str = "core",
    ) -> Any | None:
        cache_key = f"rest:{path}:{json.dumps(params or {}, sort_keys=True)}"
        hit, cached = self._read_cache(cache_key)
        if hit:
            return cached

        resp = self._request_with_retry("GET", path, bucket=bucket, params=params)
        if resp is None or resp.status_code in (404, 410, 422, 451):
            return None
        if resp.status_code != 200:
            return None

        data = resp.json()
        self._write_cache(cache_key, data)
        return data

    def get_raw_file(
        self,
        owner: str,
        name: str,
        branch: str,
        path: str,
        max_bytes: int = 200_000,
    ) -> str | None:
        """Fetch raw file text from a GitHub repository via Contents API."""
        cache_key = f"raw:{owner}/{name}@{branch}:{path}"
        hit, cached = self._read_cache(cache_key)
        if hit:
            return cached

        resp = self._request_with_retry(
            "GET",
            f"/repos/{owner}/{name}/contents/{path}",
            bucket="core",
            params={"ref": branch},
            headers={"Accept": "application/vnd.github.raw+json"},
        )
        if resp is None or resp.status_code != 200:
            return None
        if len(resp.content) > max_bytes:
            text = resp.content[:max_bytes].decode("utf-8", errors="replace")
        else:
            text = resp.text
        self._write_cache(cache_key, text)
        return text

    def get_repo_overview_and_commits(
        self,
        owner: str,
        name: str,
        commit_window: int = RECENT_COMMIT_WINDOW,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Fetch repository metadata, merged PR count, and up to `commit_window` recent commits."""
        commits: list[dict[str, Any]] = []
        cursor: str | None = None
        repo_meta: dict[str, Any] | None = None

        pages = max(1, (commit_window + 99) // 100)
        for _ in range(pages):
            payload = self.graphql(
                REPO_OVERVIEW_QUERY,
                {"owner": owner, "name": name, "cursor": cursor},
            )
            repo = (payload.get("data") or {}).get("repository")
            if not repo:
                raise ValueError(f"Repository not found or inaccessible: {owner}/{name}")
            if repo_meta is None:
                repo_meta = repo

            branch_ref = repo.get("defaultBranchRef") or {}
            history = (branch_ref.get("target") or {}).get("history") or {}
            nodes = history.get("nodes") or []
            commits.extend(nodes)
            if len(commits) >= commit_window:
                commits = commits[:commit_window]
                break

            page_info = history.get("pageInfo") or {}
            if not page_info.get("hasNextPage") or not page_info.get("endCursor"):
                break
            cursor = page_info["endCursor"]

        assert repo_meta is not None
        return repo_meta, commits

    def get_contributors(self, owner: str, name: str, limit: int = 30) -> list[dict[str, Any]]:
        data = self.rest_get(
            f"/repos/{owner}/{name}/contributors",
            params={"per_page": min(100, limit)},
            bucket="core",
        )
        return data if isinstance(data, list) else []

    def get_user_profile(self, login: str) -> dict[str, Any] | None:
        data = self.rest_get(f"/users/{login}", bucket="core")
        return data if isinstance(data, dict) else None

    def get_git_tree(self, owner: str, name: str, branch: str) -> list[dict[str, Any]]:
        data = self.rest_get(
            f"/repos/{owner}/{name}/git/trees/{branch}",
            params={"recursive": "1"},
            bucket="core",
        )
        if not isinstance(data, dict):
            return []
        tree = data.get("tree")
        return tree if isinstance(tree, list) else []

    def get_sbom(self, owner: str, name: str) -> dict[str, Any] | None:
        data = self.rest_get(f"/repos/{owner}/{name}/dependency-graph/sbom", bucket="core")
        return data if isinstance(data, dict) else None

    def search_commits_count(self, query: str) -> int:
        data = self.rest_get(
            "/search/commits",
            params={"q": query, "per_page": 1},
            bucket="search",
        )
        if isinstance(data, dict):
            return int(data.get("total_count", 0))
        return 0

    def search_issues_count(self, query: str) -> int:
        data = self.rest_get(
            "/search/issues",
            params={"q": query, "per_page": 1},
            bucket="search",
        )
        if isinstance(data, dict):
            return int(data.get("total_count", 0))
        return 0

    def search_code(self, query: str, per_page: int = 15) -> list[dict[str, Any]]:
        data = self.rest_get(
            "/search/code",
            params={"q": query, "per_page": per_page},
            bucket="code_search",
        )
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data["items"]
        return []

    def search_repositories(
        self,
        query: str,
        *,
        sort: str = "stars",
        order: str = "desc",
        per_page: int = 30,
        page: int = 1,
    ) -> list[dict[str, Any]]:
        data = self.rest_get(
            "/search/repositories",
            params={
                "q": query,
                "sort": sort,
                "order": order,
                "per_page": min(100, per_page),
                "page": page,
            },
            bucket="search",
        )
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data["items"]
        return []
