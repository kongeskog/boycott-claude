"""Pillar 3 collector: Transitive dependency exposure (SBOM DAG + registries + Pass-2 index propagation)."""

from __future__ import annotations

import urllib.parse
from collections import deque
from typing import Any

from boycott_claude.config import MAX_TRANSITIVE_DEPTH
from boycott_claude.github_client import GitHubClient
from boycott_claude.manifests import ParsedDependency, normalize_package_name
from boycott_claude.models import (
    PublishedPackage,
    RepoReport,
    TransitiveDepsEvidence,
    TransitiveSdkHit,
    UpstreamIndexHit,
)
from boycott_claude.registries import RegistryClient, match_anthropic_package

PURL_SYSTEM_MAP = {
    "npm": "npm",
    "pypi": "pypi",
    "cargo": "cargo",
    "golang": "go",
}

# Build/test/lint tooling packages that frequently appear in repo dev lockfiles/SBOMs
# even though library consumers do not install them at runtime.
DEV_TOOLING_PACKAGES: dict[str, frozenset[str]] = {
    "pypi": frozenset(
        {"pytest", "ruff", "uv", "mypy", "flake8", "black", "isort", "tox", "nox", "pre-commit"}
    ),
}


def parse_purl(purl: str) -> tuple[str, str] | None:
    """Parse an SPDX PURL into `(ecosystem, normalized_name)` or `('githubactions', action)`."""
    if not purl.startswith("pkg:"):
        return None
    body = purl[4:]
    # Strip qualifiers (?...) and subpath (#...)
    body = body.split("?", 1)[0].split("#", 1)[0]
    if "/" not in body:
        return None
    purl_type, rest = body.split("/", 1)
    purl_type_l = purl_type.lower()

    # Strip @version suffix (careful with scoped npm @scope/pkg@1.0.0)
    if "@" in rest:
        if rest.startswith("@") or rest.startswith("%40"):
            decoded = urllib.parse.unquote(rest)
            at_idx = decoded.rfind("@")
            if at_idx > 0:
                name_part = decoded[:at_idx]
            else:
                name_part = decoded
        else:
            name_part = urllib.parse.unquote(rest.rsplit("@", 1)[0])
    else:
        name_part = urllib.parse.unquote(rest)

    if purl_type_l == "githubactions":
        return "githubactions", name_part.lower()

    eco = PURL_SYSTEM_MAP.get(purl_type_l)
    if not eco:
        return None
    return eco, normalize_package_name(eco, name_part)


def analyze_sbom(
    sbom_payload: dict[str, Any] | None,
    anthropic_registry: dict[str, dict[str, str]],
    *,
    direct_manifest_keys: set[tuple[str, str]] | None = None,
    direct_manifest_scopes: dict[tuple[str, str], str] | None = None,
    own_package_keys: set[tuple[str, str]] | None = None,
    manifest_ecosystems: set[str] | None = None,
) -> dict[str, Any]:
    """
    Analyze GitHub SPDX SBOM payload.

    Returns a dict with:
      - direct_deps: list[{"ecosystem", "name", "scope"}]
      - depth2_deps: list[{"ecosystem", "name", "scope"}]
      - sdk_hits: list[TransitiveSdkHit]
      - sbom_claude_actions: list[str]
      - total_seen: int
    """
    empty = {
        "direct_deps": [],
        "depth2_deps": [],
        "sdk_hits": [],
        "sbom_claude_actions": [],
        "total_seen": 0,
    }
    if not sbom_payload or not isinstance(sbom_payload.get("sbom"), dict):
        return empty

    sbom = sbom_payload["sbom"]
    packages = sbom.get("packages") or []
    relationships = sbom.get("relationships") or []
    if not packages:
        return empty

    direct_manifest_keys = direct_manifest_keys or set()
    direct_manifest_scopes = direct_manifest_scopes or {}
    own_package_keys = own_package_keys or set()

    spdx_info: dict[str, tuple[str, str]] = {}
    spdx_label: dict[str, str] = {}
    claude_actions: set[str] = set()
    root_id: str | None = None

    for pkg in packages:
        if not isinstance(pkg, dict):
            continue
        spdx_id = str(pkg.get("SPDXID") or "")
        pkg_name = str(pkg.get("name") or "")
        if not spdx_id:
            continue
        spdx_label[spdx_id] = pkg_name

        parsed_purl: tuple[str, str] | None = None
        for ref in pkg.get("externalRefs") or []:
            loc = ref.get("referenceLocator")
            if isinstance(loc, str) and loc.startswith("pkg:"):
                parsed_purl = parse_purl(loc)
                if parsed_purl:
                    break

        if parsed_purl:
            eco, norm = parsed_purl
            if eco == "githubactions":
                if norm.startswith("anthropics/") or "claude" in norm:
                    claude_actions.add(norm)
                continue
            spdx_info[spdx_id] = (eco, norm)
        elif spdx_id.startswith("SPDXRef-github-"):
            root_id = spdx_id

    adj: dict[str, list[str]] = {}
    for rel in relationships:
        if not isinstance(rel, dict):
            continue
        rtype = rel.get("relationshipType")
        src = str(rel.get("spdxElementId") or "")
        dst = str(rel.get("relatedSpdxElement") or "")
        if rtype == "DESCRIBES" and dst:
            root_id = dst
        elif rtype == "DEPENDS_ON" and src and dst:
            adj.setdefault(src, []).append(dst)

    # Compute shortest path & depth from root via BFS
    depths: dict[str, int] = {}
    chains: dict[str, list[str]] = {}
    if root_id:
        root_label = spdx_label.get(root_id, "repo")
        queue: deque[tuple[str, int, list[str]]] = deque([(root_id, 0, [root_label])])
        depths[root_id] = 0
        chains[root_id] = [root_label]
        while queue:
            curr, d, chain = queue.popleft()
            for nxt in adj.get(curr, []):
                if nxt in depths:
                    continue
                depths[nxt] = d + 1
                lbl = spdx_info[nxt][1] if nxt in spdx_info else spdx_label.get(nxt, nxt)
                nxt_chain = [*chain, lbl]
                chains[nxt] = nxt_chain
                queue.append((nxt, d + 1, nxt_chain))

    direct_deps_map: dict[tuple[str, str], str] = {}
    depth2_deps_map: dict[tuple[str, str], str] = {}
    sdk_hits: list[TransitiveSdkHit] = []
    seen_sdk: set[tuple[str, str, int]] = set()
    unique_pkgs: set[tuple[str, str]] = set()

    for spdx_id, (eco, norm) in spdx_info.items():
        if (eco, norm) in own_package_keys:
            continue
        unique_pkgs.add((eco, norm))
        bfs_depth = depths.get(spdx_id)

        # Distinguish direct vs transitive using BFS depth AND direct manifest cross-check
        in_direct_manifests = (eco, norm) in direct_manifest_keys
        if direct_manifest_keys:
            if in_direct_manifests:
                eff_depth = 1
            elif bfs_depth is not None and bfs_depth >= 2:
                eff_depth = bfs_depth
            else:
                eff_depth = 2  # Present in SBOM/lockfile but not a direct manifest dependency
        else:
            eff_depth = bfs_depth if bfs_depth is not None else 1

        scope = direct_manifest_scopes.get((eco, norm), "runtime")
        if scope == "required":
            scope = "runtime"
        # If the repo's real library manifests belong to specific ecosystems (e.g. pypi+cargo),
        # SBOM packages from a completely different ecosystem (e.g. an npm lockfile inside ci/ or docs/)
        # are treated as dev/tooling scope rather than runtime library dependencies.
        if manifest_ecosystems and eco not in manifest_ecosystems:
            scope = "dev"
        if not in_direct_manifests and norm in DEV_TOOLING_PACKAGES.get(eco, frozenset()):
            scope = "dev"

        if eff_depth == 1:
            direct_deps_map.setdefault((eco, norm), scope)
        elif eff_depth == 2:
            depth2_deps_map.setdefault((eco, norm), scope)

        if eff_depth >= 2:
            tier = match_anthropic_package(eco, norm, anthropic_registry)
            if tier:
                sdk_key = (eco, norm, eff_depth)
                if sdk_key not in seen_sdk:
                    seen_sdk.add(sdk_key)
                    chain = chains.get(spdx_id) or [spdx_label.get(root_id or "", "repo"), norm]
                    sdk_hits.append(
                        TransitiveSdkHit(
                            ecosystem=eco,
                            package=norm,
                            tier=tier,
                            depth=eff_depth,
                            scope=scope,
                            chain=chain[:6],
                        )
                    )

    direct_deps = [
        {"ecosystem": eco, "name": norm, "scope": scope}
        for (eco, norm), scope in sorted(direct_deps_map.items())[:250]
    ]
    depth2_deps = [
        {"ecosystem": eco, "name": norm, "scope": scope}
        for (eco, norm), scope in sorted(depth2_deps_map.items())[:400]
    ]

    return {
        "direct_deps": direct_deps,
        "depth2_deps": depth2_deps,
        "sdk_hits": sdk_hits,
        "sbom_claude_actions": sorted(claude_actions),
        "total_seen": len(unique_pkgs),
    }


def collect_transitive_deps(
    client: GitHubClient,
    registry_client: RegistryClient,
    owner: str,
    name: str,
    parsed_manifest_deps: list[ParsedDependency],
    published_packages: list[PublishedPackage],
    anthropic_registry: dict[str, dict[str, str]],
) -> tuple[TransitiveDepsEvidence, list[str]]:
    """
    Collect Pillar 3 transitive dependency evidence (Pass 1).

    Returns `(TransitiveDepsEvidence, sbom_claude_actions)` so Claude GitHub Actions
    discovered in SBOM are routed cleanly to Pillar 4 without double-counting.
    """
    direct_keys: set[tuple[str, str]] = set()
    direct_scopes: dict[tuple[str, str], str] = {}
    scope_rank = {"required": 3, "optional": 2, "dev": 1}

    for dep in parsed_manifest_deps:
        if dep.is_transitive:
            continue
        key = (dep.ecosystem, normalize_package_name(dep.ecosystem, dep.name))
        direct_keys.add(key)
        prev = direct_scopes.get(key)
        if prev is None or scope_rank.get(dep.scope, 0) > scope_rank.get(prev, 0):
            direct_scopes[key] = dep.scope

    own_package_keys = {
        (p.ecosystem.lower(), normalize_package_name(p.ecosystem, p.name))
        for p in published_packages
    }
    manifest_ecosystems = (
        {p.ecosystem.lower() for p in published_packages}
        | {d.ecosystem.lower() for d in parsed_manifest_deps}
    )

    sbom_payload = client.get_sbom(owner, name)
    sbom_res = analyze_sbom(
        sbom_payload,
        anthropic_registry,
        direct_manifest_keys=direct_keys,
        direct_manifest_scopes=direct_scopes,
        own_package_keys=own_package_keys,
        manifest_ecosystems=manifest_ecosystems or None,
    )

    source = "sbom" if sbom_res["total_seen"] > 0 else "none"
    direct_map: dict[tuple[str, str], str] = {
        (d["ecosystem"], d["name"]): d["scope"] for d in sbom_res["direct_deps"]
    }
    depth2_map: dict[tuple[str, str], str] = {
        (d["ecosystem"], d["name"]): d["scope"] for d in sbom_res["depth2_deps"]
    }
    sdk_hits: list[TransitiveSdkHit] = list(sbom_res["sdk_hits"])
    total_seen = sbom_res["total_seen"]

    # Always include parsed direct manifest deps so Pass-2 propagation has complete coverage
    for (eco, pkg), sc in direct_scopes.items():
        direct_map.setdefault((eco, pkg), "runtime" if sc == "required" else sc)

    # Also capture indirect entries already parsed from go.mod
    for dep in parsed_manifest_deps:
        if dep.is_transitive:
            eco = dep.ecosystem
            norm = normalize_package_name(eco, dep.name)
            depth2_map.setdefault((eco, norm), "runtime")
            tier = match_anthropic_package(eco, norm, anthropic_registry)
            if tier and not any(h.ecosystem == eco and h.package == norm for h in sdk_hits):
                sdk_hits.append(
                    TransitiveSdkHit(
                        ecosystem=eco,
                        package=norm,
                        tier=tier,
                        depth=2,
                        scope="runtime",
                        chain=[f"{owner}/{name}", norm],
                    )
                )

    # Registry fallback if SBOM had no depth >= 2 packages
    if not depth2_map and published_packages:
        reg_seen = 0
        for pub in published_packages[:3]:
            nodes = registry_client.resolve_transitive_deps(
                pub.ecosystem,
                pub.name,
                max_depth=MAX_TRANSITIVE_DEPTH,
            )
            if not nodes:
                continue
            reg_seen += len(nodes)
            source = "sbom+registry" if source == "sbom" else "registry"
            for node in nodes:
                eco = node["ecosystem"]
                norm = node["name"]
                depth = int(node["depth"])
                scope = str(node.get("scope", "runtime"))
                if depth == 1:
                    direct_map.setdefault((eco, norm), scope)
                elif depth == 2:
                    depth2_map.setdefault((eco, norm), scope)
                if depth >= 2:
                    tier = match_anthropic_package(eco, norm, anthropic_registry)
                    if tier and not any(h.ecosystem == eco and h.package == norm for h in sdk_hits):
                        sdk_hits.append(
                            TransitiveSdkHit(
                                ecosystem=eco,
                                package=norm,
                                tier=tier,
                                depth=depth,
                                scope=scope,
                                chain=list(node.get("chain") or [pub.name, norm])[:6],
                            )
                        )
        total_seen = max(total_seen, reg_seen)

    evidence = TransitiveDepsEvidence(
        source=source,
        total_dependencies_seen=max(total_seen, len(direct_map) + len(depth2_map)),
        direct_dependencies=[
            {"ecosystem": eco, "name": pkg, "scope": sc}
            for (eco, pkg), sc in sorted(direct_map.items())[:250]
        ],
        depth2_dependencies=[
            {"ecosystem": eco, "name": pkg, "scope": sc}
            for (eco, pkg), sc in sorted(depth2_map.items())[:400]
        ],
        sdk_hits=sdk_hits,
        upstream_index_hits=[],
    )
    return evidence, sbom_res["sbom_claude_actions"]


def compute_upstream_index_hits(
    report: RepoReport,
    reports_by_slug: dict[str, RepoReport],
    package_to_repo: dict[str, str],
) -> list[UpstreamIndexHit]:
    """
    Pass 2: Compute inherited transitive exposure from lower-scoring indexed upstream repos.

    Uses upstream Pass-1 `intrinsic_total` penalty (never post-propagation total)
    so graph propagation is strictly deterministic and cycle-safe.
    """
    self_slug = report.repo.lower()
    own_pkg_keys = {
        f"{p.ecosystem.lower()}:{normalize_package_name(p.ecosystem, p.name)}"
        for p in report.published_packages
    }
    best_by_upstream: dict[str, UpstreamIndexHit] = {}

    dep_tiers = [
        (report.evidence.transitive_deps.direct_dependencies, 1, 0.50),
        (report.evidence.transitive_deps.depth2_dependencies, 2, 0.25),
    ]

    for dep_list, depth, depth_factor in dep_tiers:
        for dep in dep_list:
            eco = dep.get("ecosystem", "").lower()
            name = normalize_package_name(eco, dep.get("name", ""))
            scope = dep.get("scope", "runtime")
            # Dev/test dependencies are not installed by library consumers; do not propagate them.
            if scope == "dev":
                continue
            pkg_key = f"{eco}:{name}"
            if pkg_key in own_pkg_keys:
                continue
            upstream_slug = package_to_repo.get(pkg_key)
            if not upstream_slug:
                continue
            upstream_slug_l = upstream_slug.lower()
            if upstream_slug_l == self_slug:
                continue
            upstream_report = reports_by_slug.get(upstream_slug_l)
            if not upstream_report:
                continue

            intrinsic_pen = upstream_report.scores.penalties.intrinsic_total
            if intrinsic_pen <= 0:
                continue

            scope_factor = 1.0 if scope in ("runtime", "required") else 0.25
            added = round(intrinsic_pen * depth_factor * scope_factor, 2)
            if added <= 0:
                continue

            hit = UpstreamIndexHit(
                repo=upstream_report.repo,
                ecosystem=eco,
                package=name,
                depth=depth,
                scope=scope,
                upstream_score=upstream_report.scores.score,
                upstream_intrinsic_penalty=intrinsic_pen,
                penalty_added=added,
            )
            prev = best_by_upstream.get(upstream_slug_l)
            if prev is None or hit.penalty_added > prev.penalty_added:
                best_by_upstream[upstream_slug_l] = hit

    return sorted(
        best_by_upstream.values(),
        key=lambda item: (-item.penalty_added, item.repo.lower()),
    )
