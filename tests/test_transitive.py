"""Unit tests for Pillar 3 SBOM graph analysis and Pass-2 upstream propagation."""

from __future__ import annotations

from boycott_claude.collectors.transitive_deps import (
    analyze_sbom,
    compute_upstream_index_hits,
    parse_purl,
)
from boycott_claude.models import (
    AttributionEvidence,
    PublishedPackage,
    RepoEvidence,
    RepoReport,
    TransitiveDepsEvidence,
)
from boycott_claude.scoring import compute_score

SAMPLE_REGISTRY = {
    "npm": {"@anthropic-ai/sdk": "core_sdk"},
    "pypi": {"anthropic": "core_sdk"},
    "cargo": {},
    "go": {},
}


def test_parse_purl_variants() -> None:
    assert parse_purl("pkg:pypi/anthropic@2.17.0") == ("pypi", "anthropic")
    assert parse_purl("pkg:npm/%40anthropic-ai/sdk@1.2.0") == ("npm", "@anthropic-ai/sdk")
    assert parse_purl("pkg:cargo/serde_json@1.0.120") == ("cargo", "serde-json")
    assert parse_purl("pkg:golang/github.com/gin-gonic/gin@v1.10.0") == (
        "go",
        "github.com/gin-gonic/gin",
    )
    assert parse_purl("pkg:githubactions/anthropics/claude-code-action@v1") == (
        "githubactions",
        "anthropics/claude-code-action",
    )


def test_analyze_sbom_separates_githubactions_and_finds_transitive_sdk() -> None:
    sbom = {
        "sbom": {
            "packages": [
                {"SPDXID": "SPDXRef-github-acme-app", "name": "acme/app"},
                {
                    "SPDXID": "SPDXRef-npm-mid",
                    "name": "mid-lib",
                    "externalRefs": [{"referenceLocator": "pkg:npm/mid-lib@1.0.0"}],
                },
                {
                    "SPDXID": "SPDXRef-npm-anthropic",
                    "name": "@anthropic-ai/sdk",
                    "externalRefs": [{"referenceLocator": "pkg:npm/%40anthropic-ai/sdk@1.0.0"}],
                },
                {
                    "SPDXID": "SPDXRef-gha-claude",
                    "name": "anthropics/claude-code-action",
                    "externalRefs": [
                        {"referenceLocator": "pkg:githubactions/anthropics/claude-code-action@v1"}
                    ],
                },
            ],
            "relationships": [
                {
                    "spdxElementId": "SPDXRef-DOCUMENT",
                    "relationshipType": "DESCRIBES",
                    "relatedSpdxElement": "SPDXRef-github-acme-app",
                },
                {
                    "spdxElementId": "SPDXRef-github-acme-app",
                    "relationshipType": "DEPENDS_ON",
                    "relatedSpdxElement": "SPDXRef-npm-mid",
                },
                {
                    "spdxElementId": "SPDXRef-npm-mid",
                    "relationshipType": "DEPENDS_ON",
                    "relatedSpdxElement": "SPDXRef-npm-anthropic",
                },
            ],
        }
    }

    res = analyze_sbom(
        sbom,
        SAMPLE_REGISTRY,
        direct_manifest_keys={("npm", "mid-lib")},
    )
    assert res["sbom_claude_actions"] == ["anthropics/claude-code-action"]
    assert len(res["sdk_hits"]) == 1
    hit = res["sdk_hits"][0]
    assert hit.package == "@anthropic-ai/sdk"
    assert hit.depth == 2
    assert hit.chain == ["acme/app", "mid-lib", "@anthropic-ai/sdk"]


def test_analyze_sbom_skips_own_published_packages() -> None:
    sbom = {
        "sbom": {
            "packages": [
                {"SPDXID": "SPDXRef-github-anthropics-sdk", "name": "anthropics/anthropic-sdk-python"},
                {
                    "SPDXID": "SPDXRef-pypi-anthropic",
                    "name": "anthropic",
                    "externalRefs": [{"referenceLocator": "pkg:pypi/anthropic@1.0.0"}],
                },
            ],
            "relationships": [
                {
                    "spdxElementId": "SPDXRef-DOCUMENT",
                    "relationshipType": "DESCRIBES",
                    "relatedSpdxElement": "SPDXRef-github-anthropics-sdk",
                },
                {
                    "spdxElementId": "SPDXRef-github-anthropics-sdk",
                    "relationshipType": "DEPENDS_ON",
                    "relatedSpdxElement": "SPDXRef-pypi-anthropic",
                },
            ],
        }
    }
    res = analyze_sbom(
        sbom,
        SAMPLE_REGISTRY,
        direct_manifest_keys={("pypi", "httpx")},
        own_package_keys={("pypi", "anthropic")},
    )
    assert res["sdk_hits"] == []
    assert res["total_seen"] == 0


def test_pass2_upstream_propagation_is_cycle_safe() -> None:
    # Repo A is heavily Claude-authored (intrinsic penalty ~83 -> score ~17)
    ev_a = RepoEvidence(
        attribution=AttributionEvidence(
            owner_login="org",
            recent_commits_sampled=100,
            recent_claude_commits=80,
            recent_claude_commit_ratio=0.80,
        ),
        transitive_deps=TransitiveDepsEvidence(
            direct_dependencies=[{"ecosystem": "pypi", "name": "lib-b", "scope": "runtime"}]
        ),
    )
    rep_a = RepoReport(
        repo="org/lib-a",
        url="https://github.com/org/lib-a",
        scored_at="2026-12-12T00:00:00Z",
        description="",
        primary_language="Python",
        stars=100,
        archived=False,
        default_branch="main",
        ecosystems=["pypi"],
        categories=[],
        published_packages=[PublishedPackage(ecosystem="pypi", name="lib-a")],
        scores=compute_score(ev_a),
        evidence=ev_a,
    )

    # Repo B is clean on its own, but depends directly on lib-a (and even forms a cycle with A)
    ev_b = RepoEvidence(
        transitive_deps=TransitiveDepsEvidence(
            direct_dependencies=[{"ecosystem": "pypi", "name": "lib-a", "scope": "runtime"}]
        )
    )
    rep_b = RepoReport(
        repo="org/lib-b",
        url="https://github.com/org/lib-b",
        scored_at="2026-12-12T00:00:00Z",
        description="",
        primary_language="Python",
        stars=50,
        archived=False,
        default_branch="main",
        ecosystems=["pypi"],
        categories=[],
        published_packages=[PublishedPackage(ecosystem="pypi", name="lib-b")],
        scores=compute_score(ev_b),
        evidence=ev_b,
    )

    reports_by_slug = {"org/lib-a": rep_a, "org/lib-b": rep_b}
    pkg_map = {"pypi:lib-a": "org/lib-a", "pypi:lib-b": "org/lib-b"}

    hits_b = compute_upstream_index_hits(rep_b, reports_by_slug, pkg_map)
    assert len(hits_b) == 1
    assert hits_b[0].repo == "org/lib-a"
    assert hits_b[0].penalty_added == round(rep_a.scores.penalties.intrinsic_total * 0.50, 2)

    # Repo A depends on B, whose Pass-1 intrinsic penalty is 0 -> no cyclic inflation!
    hits_a = compute_upstream_index_hits(rep_a, reports_by_slug, pkg_map)
    assert hits_a == []


def test_pass2_skips_dev_deps_and_own_published_packages() -> None:
    ev_up = RepoEvidence(
        attribution=AttributionEvidence(
            owner_login="org",
            recent_commits_sampled=100,
            recent_claude_commits=50,
            recent_claude_commit_ratio=0.50,
        )
    )
    rep_up = RepoReport(
        repo="org/test-tool",
        url="https://github.com/org/test-tool",
        scored_at="2026-12-12T00:00:00Z",
        description="",
        primary_language="Python",
        stars=100,
        archived=False,
        default_branch="main",
        ecosystems=["pypi"],
        categories=[],
        published_packages=[PublishedPackage(ecosystem="pypi", name="pytest")],
        scores=compute_score(ev_up),
        evidence=ev_up,
    )
    ev_consumer = RepoEvidence(
        transitive_deps=TransitiveDepsEvidence(
            direct_dependencies=[
                {"ecosystem": "pypi", "name": "pytest", "scope": "dev"},
                {"ecosystem": "cargo", "name": "ignore", "scope": "runtime"},
            ]
        )
    )
    rep_consumer = RepoReport(
        repo="clean/app",
        url="https://github.com/clean/app",
        scored_at="2026-12-12T00:00:00Z",
        description="",
        primary_language="Rust",
        stars=100,
        archived=False,
        default_branch="main",
        ecosystems=["cargo"],
        categories=[],
        published_packages=[PublishedPackage(ecosystem="cargo", name="ignore")],
        scores=compute_score(ev_consumer),
        evidence=ev_consumer,
    )
    hits = compute_upstream_index_hits(
        rep_consumer,
        {"org/test-tool": rep_up, "clean/app": rep_consumer},
        {"pypi:pytest": "org/test-tool", "cargo:ignore": "org/test-tool"},
    )
    assert hits == []
