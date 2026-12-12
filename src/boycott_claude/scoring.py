"""100-to-0 Claude-independence scoring engine across all four evidence pillars."""

from __future__ import annotations

import math

from boycott_claude.config import (
    REFERENCES_PENALTY_CAP,
    TRANSITIVE_COMPOSITE_WEIGHT,
    TRANSITIVE_UPSTREAM_PENALTY_CAP,
)
from boycott_claude.models import (
    AttributionEvidence,
    DirectDepsEvidence,
    PenaltyBreakdown,
    ReferencesEvidence,
    RepoEvidence,
    ScoreBreakdown,
    TransitiveDepsEvidence,
)


def noisy_or(penalties: list[float]) -> float:
    """Combine independent 0-100 penalties smoothly via probabilistic union."""
    remaining = 1.0
    for pen in penalties:
        clamped = max(0.0, min(100.0, float(pen))) / 100.0
        remaining *= 1.0 - clamped
    return 100.0 * (1.0 - remaining)


def grade_for_score(score: int) -> tuple[str, str]:
    """Return `(grade, label)` for a 100-to-0 Claude-independence score."""
    if score >= 100:
        return "A", "Clean"
    if score >= 85:
        return "B", "Minimal"
    if score >= 60:
        return "C", "Moderate"
    if score >= 30:
        return "D", "Heavy"
    return "F", "Anthropic-Native"


def score_attribution(ev: AttributionEvidence) -> tuple[int, list[str]]:
    """Compute Pillar 1 penalty (0-100) from contributor & commit attribution."""
    reasons: list[str] = []
    if ev.is_anthropic_org:
        reasons.append(f"Owned by Anthropic GitHub org ({ev.owner_login})")
        return 100, reasons

    parts: list[float] = []

    if ev.recent_claude_commits > 0 and ev.recent_commits_sampled > 0:
        pct = ev.recent_claude_commit_ratio * 100.0
        pen = max(3.0, round(85.0 * (1.0 - math.exp(-4.5 * ev.recent_claude_commit_ratio))))
        parts.append(pen)
        reasons.append(
            f"{ev.recent_claude_commits}/{ev.recent_commits_sampled} recent commits ({pct:.1f}%) Claude-authored/co-authored"
        )

    if ev.merged_claude_prs > 0:
        if ev.total_merged_prs > 0 and ev.merged_claude_pr_ratio > 0:
            pct = ev.merged_claude_pr_ratio * 100.0
            pen = max(3.0, round(80.0 * (1.0 - math.exp(-4.0 * ev.merged_claude_pr_ratio))))
            parts.append(pen)
            reasons.append(
                f"{ev.merged_claude_prs}/{ev.total_merged_prs} merged PRs ({pct:.1f}%) cite Claude Code or claude[bot]"
            )
        else:
            pen = min(15.0, max(3.0, round(3.0 * math.log2(1.0 + ev.merged_claude_prs))))
            parts.append(pen)
            reasons.append(f"{ev.merged_claude_prs} merged PR(s) cite Claude Code or claude[bot]")

    staff_ratio = max(ev.recent_staff_commit_ratio, ev.staff_contributor_share)
    has_human_staff = ev.recent_staff_commits > 0 or any(
        c.match_reason != "claude_bot_contributor" for c in ev.matched_staff_contributors
    )
    if has_human_staff:
        pen = max(2.0, round(80.0 * (1.0 - math.exp(-4.0 * staff_ratio))))
        parts.append(pen)
        staff_names = [
            c.login for c in ev.matched_staff_contributors if c.match_reason != "claude_bot_contributor"
        ]
        if staff_names:
            reasons.append(
                f"Anthropic staff contributor(s) ({', '.join(staff_names[:3])}; {staff_ratio * 100:.1f}% commit share)"
            )
        else:
            reasons.append(
                f"{ev.recent_staff_commits}/{ev.recent_commits_sampled} recent commits by Anthropic staff ({staff_ratio * 100:.1f}%)"
            )

    bot_contribs = [c for c in ev.matched_staff_contributors if c.match_reason == "claude_bot_contributor"]
    if bot_contribs and ev.recent_claude_commits == 0:
        bot_share = sum(c.commit_share for c in bot_contribs)
        pen = max(5.0, round(80.0 * (1.0 - math.exp(-4.0 * bot_share))))
        parts.append(pen)
        reasons.append(
            f"Claude bot listed in top contributors ({bot_contribs[0].login}: {bot_share * 100:.1f}% share)"
        )

    if ev.recent_claude_commits == 0 and ev.merged_claude_prs == 0 and ev.all_time_claude_commits > 0:
        pen = min(15.0, max(2.0, round(3.0 * math.log2(1.0 + ev.all_time_claude_commits))))
        parts.append(pen)
        reasons.append(f"{ev.all_time_claude_commits} historical commit(s) with Claude attribution")

    return min(100, round(noisy_or(parts))) if parts else 0, reasons


def score_direct_deps(ev: DirectDepsEvidence) -> tuple[int, list[str]]:
    """Compute Pillar 2 penalty (0-100) from direct package & API dependencies."""
    reasons: list[str] = []
    pen = 0

    req_core = [p for p in ev.required_packages if p.tier == "core_sdk"]
    req_wrap = [p for p in ev.required_packages if p.tier != "core_sdk"]

    if req_core:
        pen = max(pen, 90 if len(req_core) >= 2 else 80)
        names = ", ".join(sorted({p.name for p in req_core})[:4])
        reasons.append(f"Required runtime Anthropic SDK dependency: {names}")
    elif req_wrap:
        pen = max(pen, 65)
        names = ", ".join(sorted({p.name for p in req_wrap})[:4])
        reasons.append(f"Required runtime Anthropic wrapper dependency: {names}")

    if ev.optional_packages:
        opt_pen = 25 if any(p.tier == "core_sdk" for p in ev.optional_packages) else 20
        pen = max(pen, opt_pen)
        names = ", ".join(sorted({p.name for p in ev.optional_packages})[:4])
        reasons.append(f"Optional/peer Anthropic dependency: {names}")

    if ev.dev_packages:
        pen = max(pen, 10)
        names = ", ".join(sorted({p.name for p in ev.dev_packages})[:4])
        reasons.append(f"Dev/test Anthropic dependency: {names}")

    src_api_hits = [h for h in ev.api_reference_hits if not h.is_test_or_doc]
    doc_api_hits = [h for h in ev.api_reference_hits if h.is_test_or_doc]

    if src_api_hits and not req_core:
        multi = ev.has_other_llm_providers or any(h.multi_provider for h in src_api_hits)
        api_pen = 25 if multi else 55
        pen = max(pen, api_pen)
        mode = "multi-provider" if multi else "direct"
        reasons.append(
            f"Direct api.anthropic.com reference ({mode}) in {len(src_api_hits)} source file(s)"
        )
    elif doc_api_hits and pen == 0:
        pen = max(pen, 8)
        reasons.append(f"api.anthropic.com referenced in {len(doc_api_hits)} test/doc file(s)")

    return min(100, pen), reasons


def score_transitive_deps(ev: TransitiveDepsEvidence) -> tuple[int, int, list[str]]:
    """
    Compute Pillar 3 penalty (0-100).

    Returns `(sdk_only_penalty, combined_penalty, reasons)` so Pass-1 intrinsic
    penalties stay decoupled from Pass-2 index graph propagation.
    """
    reasons: list[str] = []

    sdk_pen = 0.0
    if ev.sdk_hits:
        distinct_pkgs: dict[tuple[str, str], float] = {}
        for hit in ev.sdk_hits:
            if hit.scope in ("optional", "dev"):
                val = 12.0
            elif hit.depth <= 2:
                val = 45.0
            else:
                val = 30.0
            key = (hit.ecosystem, hit.package)
            distinct_pkgs[key] = max(distinct_pkgs.get(key, 0.0), val)

        strongest = max(distinct_pkgs.values())
        extra_bonus = 5.0 * max(0, len(distinct_pkgs) - 1)
        sdk_pen = min(60.0, strongest + extra_bonus)

        sample = ev.sdk_hits[0]
        chain_str = " -> ".join(sample.chain) if sample.chain else sample.package
        reasons.append(
            f"Transitive Anthropic SDK ({sample.package}, depth {sample.depth}, {sample.scope}): {chain_str}"
        )

    upstream_pen = 0.0
    if ev.upstream_index_hits:
        top = ev.upstream_index_hits[0]
        extra = 0.25 * sum(h.penalty_added for h in ev.upstream_index_hits[1:4])
        upstream_pen = min(float(TRANSITIVE_UPSTREAM_PENALTY_CAP), top.penalty_added + extra)
        reasons.append(
            f"Depends on lower-scoring indexed repo {top.repo} (score {top.upstream_score}/100 via {top.package}, depth {top.depth})"
        )

    combined = min(float(TRANSITIVE_UPSTREAM_PENALTY_CAP), noisy_or([sdk_pen, upstream_pen]))
    return round(sdk_pen), round(combined), reasons


def score_references(ev: ReferencesEvidence) -> tuple[int, list[str]]:
    """Compute Pillar 4 penalty (0-45) from .claude/, CLAUDE.md, CI workflows, MCP, and text refs."""
    reasons: list[str] = []
    parts: list[float] = []

    if ev.dot_claude_paths:
        parts.append(18.0)
        reasons.append(f".claude/ directory present ({len(ev.dot_claude_paths)} path(s))")

    if ev.claude_md_paths:
        parts.append(15.0)
        reasons.append(f"CLAUDE.md instruction file present ({', '.join(ev.claude_md_paths[:2])})")

    uses_action = bool(ev.sbom_claude_actions) or any(w.uses_claude_action for w in ev.workflow_hits)
    if uses_action:
        parts.append(20.0)
        wf_names = [w.path for w in ev.workflow_hits if w.uses_claude_action]
        detail = ", ".join(wf_names[:2]) if wf_names else ", ".join(ev.sbom_claude_actions[:2])
        reasons.append(f"CI workflow uses Claude action/CLI ({detail})")

    uses_secret = any(w.uses_anthropic_secret for w in ev.workflow_hits)
    if uses_secret:
        parts.append(12.0)
        wf_names = [w.path for w in ev.workflow_hits if w.uses_anthropic_secret]
        reasons.append(f"CI workflow references Anthropic/Claude secret ({', '.join(wf_names[:2])})")

    if ev.mcp_config_hits:
        parts.append(8.0)
        reasons.append(f"MCP config references Claude/Anthropic ({ev.mcp_config_hits[0].path})")

    if ev.source_ref_hits:
        src_pen = min(20.0, 8.0 + 2.0 * len(ev.source_ref_hits))
        parts.append(src_pen)
        reasons.append(f"Claude/Anthropic references in {len(ev.source_ref_hits)} source file(s)")

    if ev.doc_ref_hits:
        doc_pen = min(10.0, 4.0 + float(len(ev.doc_ref_hits)))
        parts.append(doc_pen)
        sample_docs = ", ".join(h.path for h in ev.doc_ref_hits[:2])
        reasons.append(f"Claude/Anthropic references in docs/README ({sample_docs})")

    if not parts:
        return 0, reasons

    combined = min(float(REFERENCES_PENALTY_CAP), noisy_or(parts))
    return round(combined), reasons


def compute_score(evidence: RepoEvidence) -> ScoreBreakdown:
    """Compute complete 100-to-0 Claude-independence ScoreBreakdown from RepoEvidence."""
    attr_pen, attr_reasons = score_attribution(evidence.attribution)
    direct_pen, direct_reasons = score_direct_deps(evidence.direct_deps)
    sdk_trans_pen, trans_pen, trans_reasons = score_transitive_deps(evidence.transitive_deps)
    refs_pen, refs_reasons = score_references(evidence.references)

    intrinsic_total = round(
        noisy_or(
            [
                float(attr_pen),
                float(direct_pen),
                TRANSITIVE_COMPOSITE_WEIGHT * float(sdk_trans_pen),
                float(refs_pen),
            ]
        )
    )
    total_penalty = round(
        noisy_or(
            [
                float(attr_pen),
                float(direct_pen),
                TRANSITIVE_COMPOSITE_WEIGHT * float(trans_pen),
                float(refs_pen),
            ]
        )
    )

    score = max(0, min(100, 100 - total_penalty))
    grade, label = grade_for_score(score)

    reasons = [*attr_reasons, *direct_reasons, *trans_reasons, *refs_reasons]
    if not reasons:
        reasons.append("No Claude or Anthropic authorship, dependencies, tooling, or references detected")

    return ScoreBreakdown(
        score=score,
        grade=grade,
        label=label,
        penalties=PenaltyBreakdown(
            attribution=attr_pen,
            direct_deps=direct_pen,
            transitive_deps=trans_pen,
            references=refs_pen,
            intrinsic_total=intrinsic_total,
            total=total_penalty,
        ),
        reasons=reasons,
    )
