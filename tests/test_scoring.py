"""Unit tests for the 100-to-0 Claude-independence scoring engine."""

from __future__ import annotations

from boycott_claude.models import (
    ApiReferenceHit,
    AttributionEvidence,
    DirectDepsEvidence,
    MatchedContributor,
    PackageMatch,
    ReferencesEvidence,
    RepoEvidence,
    TextRefHit,
    TransitiveDepsEvidence,
    TransitiveSdkHit,
    UpstreamIndexHit,
    WorkflowRefHit,
)
from boycott_claude.scoring import compute_score, grade_for_score


def test_clean_repo_scores_100() -> None:
    res = compute_score(RepoEvidence())
    assert res.score == 100
    assert res.grade == "A"
    assert res.label == "Clean"
    assert res.penalties.total == 0
    assert res.penalties.intrinsic_total == 0


def test_anthropic_org_scores_zero() -> None:
    ev = RepoEvidence(
        attribution=AttributionEvidence(is_anthropic_org=True, owner_login="anthropics")
    )
    res = compute_score(ev)
    assert res.score == 0
    assert res.grade == "F"
    assert res.penalties.attribution == 100
    assert res.penalties.total == 100


def test_heavy_claude_commits_not_diluted() -> None:
    ev = RepoEvidence(
        attribution=AttributionEvidence(
            owner_login="someorg",
            recent_commits_sampled=200,
            recent_claude_commits=160,
            recent_claude_commit_ratio=0.80,
        )
    )
    res = compute_score(ev)
    assert res.penalties.attribution >= 80
    assert res.score <= 20
    assert res.grade == "F"


def test_required_core_sdk_drops_score_sharply() -> None:
    ev = RepoEvidence(
        direct_deps=DirectDepsEvidence(
            required_packages=[
                PackageMatch(
                    ecosystem="npm",
                    name="@anthropic-ai/sdk",
                    tier="core_sdk",
                    scope="required",
                    manifest_path="package.json",
                )
            ]
        )
    )
    res = compute_score(ev)
    assert res.penalties.direct_deps == 80
    assert res.score == 20
    assert res.grade == "F"


def test_optional_sdk_penalty_is_moderate() -> None:
    ev = RepoEvidence(
        direct_deps=DirectDepsEvidence(
            optional_packages=[
                PackageMatch(
                    ecosystem="pypi",
                    name="anthropic",
                    tier="core_sdk",
                    scope="optional",
                    manifest_path="pyproject.toml",
                )
            ]
        )
    )
    res = compute_score(ev)
    assert res.penalties.direct_deps == 25
    assert res.score == 75
    assert res.grade == "C"


def test_dot_claude_and_claude_md_lower_score() -> None:
    only_doc = compute_score(
        RepoEvidence(
            references=ReferencesEvidence(
                doc_ref_hits=[TextRefHit(path="README.md", category="docs", matches=["Claude Code"])]
            )
        )
    )
    only_claude_md = compute_score(
        RepoEvidence(
            references=ReferencesEvidence(claude_md_paths=["CLAUDE.md"])
        )
    )
    full_tooling = compute_score(
        RepoEvidence(
            references=ReferencesEvidence(
                dot_claude_paths=[".claude/settings.json", ".claude/skills/foo/SKILL.md"],
                claude_md_paths=["CLAUDE.md"],
                workflow_hits=[
                    WorkflowRefHit(
                        path=".github/workflows/claude.yml",
                        matches=["anthropics/claude-code-action", "ANTHROPIC_API_KEY"],
                        uses_claude_action=True,
                        uses_anthropic_secret=True,
                    )
                ],
            )
        )
    )

    assert only_doc.score == 95
    assert only_claude_md.score == 85
    assert full_tooling.score < only_claude_md.score < only_doc.score < 100
    assert full_tooling.penalties.references <= 45


def test_transitive_sdk_and_upstream_propagation_decoupled_from_intrinsic() -> None:
    ev = RepoEvidence(
        transitive_deps=TransitiveDepsEvidence(
            sdk_hits=[
                TransitiveSdkHit(
                    ecosystem="npm",
                    package="@anthropic-ai/sdk",
                    tier="core_sdk",
                    depth=2,
                    scope="runtime",
                    chain=["my-lib", "helper", "@anthropic-ai/sdk"],
                )
            ],
            upstream_index_hits=[
                UpstreamIndexHit(
                    repo="some/claude-heavy-dep",
                    ecosystem="npm",
                    package="claude-heavy-dep",
                    depth=1,
                    scope="runtime",
                    upstream_score=10,
                    upstream_intrinsic_penalty=90,
                    penalty_added=45.0,
                )
            ],
        )
    )
    res = compute_score(ev)
    # Intrinsic total reflects SDK hit only (0.75 * 45 = 34); total adds upstream propagation
    assert res.penalties.intrinsic_total == 34
    assert res.penalties.total > res.penalties.intrinsic_total
    assert res.score == 100 - res.penalties.total


def test_direct_api_reference_single_vs_multi_provider() -> None:
    single = compute_score(
        RepoEvidence(
            direct_deps=DirectDepsEvidence(
                api_reference_hits=[ApiReferenceHit(path="src/client.py", is_test_or_doc=False, multi_provider=False)]
            )
        )
    )
    multi = compute_score(
        RepoEvidence(
            direct_deps=DirectDepsEvidence(
                api_reference_hits=[ApiReferenceHit(path="src/client.py", is_test_or_doc=False, multi_provider=True)],
                has_other_llm_providers=True,
            )
        )
    )
    assert single.score == 45
    assert multi.score == 75
    assert multi.score > single.score


def test_staff_contributor_lowers_score_proportionally() -> None:
    tiny = compute_score(
        RepoEvidence(
            attribution=AttributionEvidence(
                matched_staff_contributors=[
                    MatchedContributor(
                        login="emp1", commits=2, commit_share=0.01, match_reason="profile_company_anthropic"
                    )
                ],
                staff_contributor_share=0.01,
            )
        )
    )
    dominant = compute_score(
        RepoEvidence(
            attribution=AttributionEvidence(
                matched_staff_contributors=[
                    MatchedContributor(
                        login="emp1", commits=400, commit_share=0.80, match_reason="profile_company_anthropic"
                    )
                ],
                staff_contributor_share=0.80,
            )
        )
    )
    assert tiny.score >= 95
    assert dominant.score <= 30
    assert dominant.score < tiny.score


def test_grade_boundaries() -> None:
    assert grade_for_score(100) == ("A", "Clean")
    assert grade_for_score(99) == ("B", "Minimal")
    assert grade_for_score(85) == ("B", "Minimal")
    assert grade_for_score(84) == ("C", "Moderate")
    assert grade_for_score(60) == ("C", "Moderate")
    assert grade_for_score(59) == ("D", "Heavy")
    assert grade_for_score(30) == ("D", "Heavy")
    assert grade_for_score(29) == ("F", "Anthropic-Native")
    assert grade_for_score(0) == ("F", "Anthropic-Native")
