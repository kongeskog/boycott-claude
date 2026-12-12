"""Package registry lookup, Anthropic package matching, and transitive fallback resolution."""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.parse
from collections import deque
from pathlib import Path
from typing import Any

import httpx
from packaging.requirements import InvalidRequirement, Requirement

from boycott_claude.config import (
    ANTHROPIC_PACKAGES_FILE,
    DATA_DIR_NAME,
    DEFAULT_CACHE_TTL_SECONDS,
    MAX_TRANSITIVE_DEPTH,
    get_cache_dir,
)
from boycott_claude.manifests import normalize_package_name

GITHUB_REPO_RE = re.compile(
    r"(?:https?://|git\+https?://|git://|ssh://git@|git@)github\.com[:/]([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+)",
    re.IGNORECASE,
)


def load_anthropic_packages(index_root: Path) -> dict[str, dict[str, str]]:
    """Load and normalize `data/anthropic_packages.json`."""
    path = index_root / DATA_DIR_NAME / ANTHROPIC_PACKAGES_FILE
    raw = json.loads(path.read_text(encoding="utf-8"))
    ecosystems = raw.get("ecosystems") or {}
    normalized: dict[str, dict[str, str]] = {}
    for eco, pkgs in ecosystems.items():
        eco_l = eco.lower()
        normalized[eco_l] = {
            normalize_package_name(eco_l, name): str(tier)
            for name, tier in pkgs.items()
        }
    return normalized


def match_anthropic_package(
    ecosystem: str,
    name: str,
    registry: dict[str, dict[str, str]],
) -> str | None:
    """Return tier (`core_sdk` | `integration_wrapper`) if package is an Anthropic/Claude package."""
    eco = ecosystem.lower()
    norm = normalize_package_name(eco, name)
    eco_map = registry.get(eco, {})
    if norm in eco_map:
        return eco_map[norm]
    # Any package under official npm @anthropic-ai/* scope or Go anthropics/* module
    if eco == "npm" and norm.startswith("@anthropic-ai/"):
        return "core_sdk"
    if eco == "go" and norm.startswith("github.com/anthropics/"):
        return "core_sdk"
    return None


def extract_github_repo_from_url(url: str | None) -> str | None:
    """Extract canonical `owner/repo` from a GitHub URL or git remote."""
    if not url or not isinstance(url, str):
        return None
    match = GITHUB_REPO_RE.search(url.strip())
    if not match:
        return None
    owner, repo = match.group(1), match.group(2)
    repo = repo.removesuffix(".git").rstrip("/")
    if not owner or not repo:
        return None
    return f"{owner}/{repo}"


class RegistryClient:
    """HTTP client for deps.dev, npm, PyPI, and crates.io with disk caching."""

    def __init__(
        self,
        cache_dir: Path | None = None,
        cache_ttl: int = DEFAULT_CACHE_TTL_SECONDS,
        use_cache: bool = True,
        timeout: float = 12.0,
    ) -> None:
        self.use_cache = use_cache
        self.cache_ttl = cache_ttl
        self.cache_dir = (cache_dir or get_cache_dir()) / "registries"
        if self.use_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._client = httpx.Client(
            headers={"User-Agent": "boycott-claude/0.1.0 (+https://github.com/kongeskog/boycott-claude)"},
            timeout=timeout,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> RegistryClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _get_json(self, url: str) -> dict[str, Any] | None:
        cache_file = self.cache_dir / f"{hashlib.sha256(url.encode()).hexdigest()}.json"
        if self.use_cache and cache_file.exists():
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                if time.time() - float(cached.get("ts", 0)) <= self.cache_ttl:
                    return cached.get("data")
            except (OSError, ValueError):
                pass
        try:
            resp = self._client.get(url)
            if resp.status_code != 200:
                return None
            data = resp.json()
        except (httpx.HTTPError, ValueError):
            return None

        if self.use_cache:
            try:
                cache_file.write_text(json.dumps({"ts": time.time(), "data": data}), encoding="utf-8")
            except OSError:
                pass
        return data if isinstance(data, dict) else None

    def resolve_package_to_github_repo(self, ecosystem: str, name: str) -> str | None:
        """Map an ecosystem package name to its upstream GitHub `owner/repo`."""
        eco = ecosystem.lower()
        norm = normalize_package_name(eco, name)

        if eco == "go":
            if norm.startswith("github.com/"):
                parts = norm.split("/")
                if len(parts) >= 3:
                    return f"{parts[1]}/{parts[2]}"
            return None

        if eco == "npm":
            encoded = urllib.parse.quote(norm, safe="")
            data = self._get_json(f"https://registry.npmjs.org/{encoded}/latest")
            if data:
                repo_field = data.get("repository")
                if isinstance(repo_field, dict):
                    found = extract_github_repo_from_url(repo_field.get("url"))
                    if found:
                        return found
                elif isinstance(repo_field, str):
                    found = extract_github_repo_from_url(repo_field)
                    if found:
                        return found
                found = extract_github_repo_from_url(data.get("homepage"))
                if found:
                    return found

        elif eco == "pypi":
            data = self._get_json(f"https://pypi.org/pypi/{urllib.parse.quote(norm)}/json")
            if data and isinstance(data.get("info"), dict):
                info = data["info"]
                urls = info.get("project_urls") or {}
                for key in ("Source", "Source Code", "Repository", "Code", "GitHub", "Homepage"):
                    for k, v in urls.items():
                        if k.lower() == key.lower():
                            found = extract_github_repo_from_url(v)
                            if found:
                                return found
                for v in urls.values():
                    found = extract_github_repo_from_url(v)
                    if found:
                        return found
                found = extract_github_repo_from_url(info.get("home_page"))
                if found:
                    return found

        elif eco == "cargo":
            data = self._get_json(f"https://crates.io/api/v1/crates/{urllib.parse.quote(norm)}")
            if data and isinstance(data.get("crate"), dict):
                crate = data["crate"]
                for field in ("repository", "homepage"):
                    found = extract_github_repo_from_url(crate.get(field))
                    if found:
                        return found

        # deps.dev fallback
        sys_map = {"npm": "npm", "pypi": "pypi", "cargo": "cargo", "go": "go"}
        deps_sys = sys_map.get(eco)
        if deps_sys:
            encoded = urllib.parse.quote(norm, safe="")
            pkg_data = self._get_json(f"https://api.deps.dev/v3/systems/{deps_sys}/packages/{encoded}")
            if pkg_data and isinstance(pkg_data.get("versions"), list):
                default_versions = [
                    v["versionKey"]["version"]
                    for v in pkg_data["versions"]
                    if v.get("isDefault") and v.get("versionKey", {}).get("version")
                ]
                if default_versions:
                    ver = urllib.parse.quote(default_versions[-1], safe="")
                    vdata = self._get_json(
                        f"https://api.deps.dev/v3/systems/{deps_sys}/packages/{encoded}/versions/{ver}"
                    )
                    if vdata:
                        for link in vdata.get("links") or []:
                            found = extract_github_repo_from_url(link.get("url"))
                            if found:
                                return found
        return None

    def resolve_transitive_deps(
        self,
        ecosystem: str,
        package_name: str,
        *,
        max_depth: int = MAX_TRANSITIVE_DEPTH,
        max_nodes: int = 80,
    ) -> list[dict[str, Any]]:
        """
        Return resolved dependency graph entries as:
        [{"ecosystem": eco, "name": norm_name, "depth": int, "scope": "runtime"|"optional", "chain": [root, ..., pkg]}]
        """
        eco = ecosystem.lower()
        norm = normalize_package_name(eco, package_name)

        if eco == "npm":
            deps_dev = self._deps_dev_graph("npm", norm, max_depth=max_depth)
            if deps_dev:
                return deps_dev
            return self._npm_bfs(norm, max_depth=max_depth, max_nodes=max_nodes)

        if eco == "pypi":
            return self._pypi_bfs(norm, max_depth=max_depth, max_nodes=max_nodes)

        if eco == "cargo":
            return self._cargo_bfs(norm, max_depth=max_depth, max_nodes=max_nodes)

        return []

    def _deps_dev_graph(
        self,
        system: str,
        package_name: str,
        *,
        max_depth: int = MAX_TRANSITIVE_DEPTH,
    ) -> list[dict[str, Any]]:
        encoded = urllib.parse.quote(package_name, safe="")
        pkg_data = self._get_json(f"https://api.deps.dev/v3/systems/{system}/packages/{encoded}")
        if not pkg_data or not isinstance(pkg_data.get("versions"), list):
            return []

        versions = pkg_data["versions"]
        candidates: list[str] = [
            v["versionKey"]["version"]
            for v in versions
            if v.get("isDefault") and v.get("versionKey", {}).get("version")
        ]
        # Fallback to up to 3 most recent non-prerelease versions if latest lacks a solved graph
        for v in reversed(versions[-10:]):
            ver = (v.get("versionKey") or {}).get("version")
            if ver and "-" not in ver and ver not in candidates:
                candidates.append(ver)
            if len(candidates) >= 4:
                break

        graph: dict[str, Any] | None = None
        for ver in candidates:
            ver_enc = urllib.parse.quote(ver, safe="")
            res = self._get_json(
                f"https://api.deps.dev/v3/systems/{system}/packages/{encoded}/versions/{ver_enc}:dependencies"
            )
            if res and res.get("nodes"):
                graph = res
                break

        if not graph:
            return []

        nodes = graph.get("nodes") or []
        edges = graph.get("edges") or []
        adj: dict[int, list[int]] = {}
        for edge in edges:
            src = edge.get("fromNode")
            dst = edge.get("toNode")
            if isinstance(src, int) and isinstance(dst, int):
                adj.setdefault(src, []).append(dst)

        if not nodes:
            return []

        root_name = normalize_package_name(system, nodes[0]["versionKey"]["name"])
        results: list[dict[str, Any]] = []
        visited: set[int] = {0}
        queue: deque[tuple[int, int, list[str]]] = deque([(0, 0, [root_name])])

        while queue:
            idx, depth, chain = queue.popleft()
            if depth >= max_depth:
                continue
            for nxt in adj.get(idx, []):
                if nxt in visited or nxt >= len(nodes):
                    continue
                visited.add(nxt)
                vk = nodes[nxt].get("versionKey") or {}
                nxt_name = normalize_package_name(system, str(vk.get("name", "")))
                if not nxt_name:
                    continue
                nxt_chain = [*chain, nxt_name]
                results.append(
                    {
                        "ecosystem": system,
                        "name": nxt_name,
                        "depth": depth + 1,
                        "scope": "runtime",
                        "chain": nxt_chain,
                    }
                )
                queue.append((nxt, depth + 1, nxt_chain))

        return results

    def _npm_bfs(self, root: str, *, max_depth: int, max_nodes: int) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        visited: set[str] = {root}
        queue: deque[tuple[str, int, str, list[str]]] = deque([(root, 0, "runtime", [root])])

        while queue and len(visited) < max_nodes:
            curr, depth, curr_scope, chain = queue.popleft()
            if depth >= max_depth:
                continue
            encoded = urllib.parse.quote(curr, safe="")
            data = self._get_json(f"https://registry.npmjs.org/{encoded}/latest")
            if not data:
                continue
            for section, sec_scope in (("dependencies", "runtime"), ("optionalDependencies", "optional")):
                dep_map = data.get(section)
                if not isinstance(dep_map, dict):
                    continue
                for dep_name in dep_map:
                    norm = normalize_package_name("npm", dep_name)
                    if norm in visited:
                        continue
                    visited.add(norm)
                    scope = "optional" if curr_scope == "optional" or sec_scope == "optional" else "runtime"
                    nxt_chain = [*chain, norm]
                    results.append(
                        {
                            "ecosystem": "npm",
                            "name": norm,
                            "depth": depth + 1,
                            "scope": scope,
                            "chain": nxt_chain,
                        }
                    )
                    if len(visited) >= max_nodes:
                        break
                    queue.append((norm, depth + 1, scope, nxt_chain))
        return results

    def _pypi_bfs(self, root: str, *, max_depth: int, max_nodes: int) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        visited: set[str] = {root}
        queue: deque[tuple[str, int, str, list[str]]] = deque([(root, 0, "runtime", [root])])

        while queue and len(visited) < max_nodes:
            curr, depth, curr_scope, chain = queue.popleft()
            if depth >= max_depth:
                continue
            data = self._get_json(f"https://pypi.org/pypi/{urllib.parse.quote(curr)}/json")
            if not data or not isinstance(data.get("info"), dict):
                continue
            reqs = data["info"].get("requires_dist") or []
            for spec in reqs:
                if not isinstance(spec, str):
                    continue
                try:
                    req = Requirement(spec)
                except InvalidRequirement:
                    continue
                norm = normalize_package_name("pypi", req.name)
                if norm in visited:
                    continue
                is_extra = req.marker is not None and "extra ==" in str(req.marker)
                scope = "optional" if curr_scope == "optional" or is_extra else "runtime"
                visited.add(norm)
                nxt_chain = [*chain, norm]
                results.append(
                    {
                        "ecosystem": "pypi",
                        "name": norm,
                        "depth": depth + 1,
                        "scope": scope,
                        "chain": nxt_chain,
                    }
                )
                if len(visited) >= max_nodes:
                    break
                # Only recurse through unconditional runtime dependencies to keep BFS focused
                if scope == "runtime":
                    queue.append((norm, depth + 1, scope, nxt_chain))
        return results

    def _cargo_bfs(self, root: str, *, max_depth: int, max_nodes: int) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        visited: set[str] = {root}
        queue: deque[tuple[str, int, str, list[str]]] = deque([(root, 0, "runtime", [root])])

        while queue and len(visited) < max_nodes:
            curr, depth, curr_scope, chain = queue.popleft()
            if depth >= max_depth:
                continue
            meta = self._get_json(f"https://crates.io/api/v1/crates/{urllib.parse.quote(curr)}")
            if not meta or not isinstance(meta.get("crate"), dict):
                continue
            ver = meta["crate"].get("max_stable_version") or meta["crate"].get("newest_version")
            if not ver:
                continue
            dep_data = self._get_json(
                f"https://crates.io/api/v1/crates/{urllib.parse.quote(curr)}/{urllib.parse.quote(str(ver))}/dependencies"
            )
            if not dep_data or not isinstance(dep_data.get("dependencies"), list):
                continue
            for item in dep_data["dependencies"]:
                if not isinstance(item, dict) or item.get("kind") in ("dev", "build"):
                    continue
                crate_id = item.get("crate_id")
                if not isinstance(crate_id, str):
                    continue
                norm = normalize_package_name("cargo", crate_id)
                if norm in visited:
                    continue
                scope = "optional" if curr_scope == "optional" or item.get("optional") else "runtime"
                visited.add(norm)
                nxt_chain = [*chain, norm]
                results.append(
                    {
                        "ecosystem": "cargo",
                        "name": norm,
                        "depth": depth + 1,
                        "scope": scope,
                        "chain": nxt_chain,
                    }
                )
                if len(visited) >= max_nodes:
                    break
                if scope == "runtime":
                    queue.append((norm, depth + 1, scope, nxt_chain))
        return results
