"""Pillar 2 collector: Direct package & runtime Anthropic/Claude dependencies."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from boycott_claude.config import MAX_MANIFEST_FILES_TO_INSPECT
from boycott_claude.github_client import GitHubClient
from boycott_claude.manifests import (
    ParsedDependency,
    is_supported_manifest,
    normalize_package_name,
    parse_manifest_content,
)
from boycott_claude.models import ApiReferenceHit, DirectDepsEvidence, PackageMatch, PublishedPackage
from boycott_claude.registries import match_anthropic_package

SKIP_MANIFEST_DIR_SEGMENTS = frozenset(
    {
        "test",
        "tests",
        "__tests__",
        "spec",
        "specs",
        "example",
        "examples",
        "fixture",
        "fixtures",
        "demo",
        "demos",
        "sample",
        "samples",
        "benchmark",
        "benchmarks",
        "docs",
        "doc",
        "node_modules",
        "vendor",
        "ci",
        ".github",
        "scripts",
        "script",
        "tools",
        "tool",
        "playground",
        "playgrounds",
        "integration",
        "integrations",
        "fuzz",
        "website",
        "site",
    }
)

OTHER_LLM_PROVIDER_PACKAGES: dict[str, frozenset[str]] = {
    "npm": frozenset(
        {
            "openai",
            "@ai-sdk/openai",
            "@ai-sdk/google",
            "@google/genai",
            "@google/generative-ai",
            "@langchain/openai",
            "@mistralai/mistralai",
            "cohere-ai",
            "groq-sdk",
            "ollama",
        }
    ),
    "pypi": frozenset(
        {
            "openai",
            "google-genai",
            "google-generativeai",
            "langchain-openai",
            "mistralai",
            "cohere",
            "groq",
            "ollama",
            "litellm",
        }
    ),
    "cargo": frozenset({"async-openai", "openai-api-rs", "ollama-rs"}),
    "go": frozenset(
        {
            "github.com/openai/openai-go",
            "github.com/sashabaranov/go-openai",
            "google.golang.org/genai",
        }
    ),
}


def is_test_or_doc_path(path: str) -> bool:
    """Return True if a file path appears to be test, fixture, example, or documentation."""
    lower = path.lower()
    parts = [p for p in PurePosixPath(lower).parts]
    if any(part in SKIP_MANIFEST_DIR_SEGMENTS for part in parts[:-1]):
        return True
    name = parts[-1] if parts else ""
    if name.endswith((".md", ".rst", ".txt", ".adoc")):
        return True
    if name.startswith("test_") or ".test." in name or ".spec." in name or name.endswith("_test.go"):
        return True
    return False


def select_repo_manifest_paths(tree_entries: list[dict[str, Any]]) -> list[str]:
    """Select root and top-level workspace manifest files from a GitHub Git tree."""
    candidates: list[tuple[int, str]] = []
    for entry in tree_entries:
        if entry.get("type") != "blob":
            continue
        path = str(entry.get("path") or "")
        if not path or not is_supported_manifest(path, include_lockfiles=False):
            continue
        parts = PurePosixPath(path).parts
        if len(parts) > 3:
            continue
        if any(seg.lower() in SKIP_MANIFEST_DIR_SEGMENTS for seg in parts[:-1]):
            continue
        candidates.append((len(parts), path))

    candidates.sort(key=lambda item: (item[0], item[1]))
    return [path for _, path in candidates[:MAX_MANIFEST_FILES_TO_INSPECT]]


def classify_direct_dependencies(
    deps: list[ParsedDependency],
    anthropic_registry: dict[str, dict[str, str]],
) -> tuple[list[PackageMatch], list[PackageMatch], list[PackageMatch], bool]:
    """Match parsed manifest dependencies against the Anthropic package registry."""
    required: list[PackageMatch] = []
    optional: list[PackageMatch] = []
    dev: list[PackageMatch] = []
    seen: set[tuple[str, str, str]] = set()
    has_other_providers = False

    for dep in deps:
        if dep.is_transitive:
            continue
        norm = normalize_package_name(dep.ecosystem, dep.name)
        if norm in OTHER_LLM_PROVIDER_PACKAGES.get(dep.ecosystem, frozenset()):
            has_other_providers = True

        tier = match_anthropic_package(dep.ecosystem, norm, anthropic_registry)
        if not tier:
            continue
        key = (dep.ecosystem, norm, dep.scope)
        if key in seen:
            continue
        seen.add(key)
        match = PackageMatch(
            ecosystem=dep.ecosystem,
            name=norm,
            tier=tier,
            scope=dep.scope,
            manifest_path=dep.manifest_path,
            version=dep.version,
        )
        if dep.scope == "required":
            required.append(match)
        elif dep.scope == "optional":
            optional.append(match)
        else:
            dev.append(match)

    return required, optional, dev, has_other_providers


def collect_direct_deps(
    client: GitHubClient,
    owner: str,
    name: str,
    branch: str,
    tree_entries: list[dict[str, Any]],
    anthropic_registry: dict[str, dict[str, str]],
    *,
    is_anthropic_org: bool = False,
    prefetched_code_items: list[dict[str, Any]] | None = None,
) -> tuple[DirectDepsEvidence, list[ParsedDependency], list[PublishedPackage]]:
    """Collect Pillar 2 direct dependencies, returning evidence plus parsed deps & published pkgs."""
    manifest_paths = select_repo_manifest_paths(tree_entries)
    pyproject_dirs = {
        str(PurePosixPath(p).parent)
        for p in manifest_paths
        if PurePosixPath(p).name.lower() == "pyproject.toml"
    }
    all_parsed: list[ParsedDependency] = []
    published_pkgs: list[PublishedPackage] = []
    seen_pub: set[tuple[str, str]] = set()

    for mpath in manifest_paths:
        text = client.get_raw_file(owner, name, branch, mpath)
        if text is None:
            continue
        deps, pub = parse_manifest_content(mpath, text)
        # When a directory already has a pyproject.toml, a companion requirements.txt
        # is typically a contributor/dev setup file rather than library runtime deps.
        p = PurePosixPath(mpath)
        if p.name.lower().startswith("requirements") and str(p.parent) in pyproject_dirs:
            deps = [
                ParsedDependency(
                    ecosystem=d.ecosystem,
                    name=d.name,
                    scope="dev",
                    manifest_path=d.manifest_path,
                    version=d.version,
                    is_transitive=d.is_transitive,
                )
                for d in deps
            ]
        all_parsed.extend(deps)
        if pub is not None:
            key = (pub.ecosystem, pub.name)
            if key not in seen_pub:
                seen_pub.add(key)
                published_pkgs.append(pub)

    required, optional, dev, has_other_providers = classify_direct_dependencies(
        all_parsed, anthropic_registry
    )

    api_hits: list[ApiReferenceHit] = []
    has_required_core = any(p.tier == "core_sdk" for p in required)

    # Search for direct `api.anthropic.com` calls when not already maxed out by org or core SDK.
    # If a broad superset search (`"anthropic.com" OR ...`) already returned 0 hits, skip cleanly.
    should_check_api = (
        not is_anthropic_org
        and not has_required_core
        and (prefetched_code_items is None or len(prefetched_code_items) > 0)
    )
    if should_check_api:
        items = client.search_code(f'repo:{owner}/{name} "api.anthropic.com"', per_page=10)
        if items:
            # If no manifests showed other providers, check quickly if OpenAI API also appears
            multi_provider = has_other_providers
            if not multi_provider:
                openai_items = client.search_code(
                    f'repo:{owner}/{name} "api.openai.com"', per_page=1
                )
                multi_provider = bool(openai_items)
                has_other_providers = has_other_providers or multi_provider

            for item in items:
                path = str(item.get("path") or "")
                if not path:
                    continue
                api_hits.append(
                    ApiReferenceHit(
                        path=path,
                        is_test_or_doc=is_test_or_doc_path(path),
                        multi_provider=multi_provider,
                    )
                )

    evidence = DirectDepsEvidence(
        manifests_scanned=manifest_paths,
        required_packages=required,
        optional_packages=optional,
        dev_packages=dev,
        api_reference_hits=api_hits,
        has_other_llm_providers=has_other_providers,
    )
    return evidence, all_parsed, published_pkgs
