"""Deterministic Markdown renderers for LEADERBOARD.md, README.md, repo reports, and audits."""

from __future__ import annotations

import re
from pathlib import Path

from boycott_claude.auditor import AuditResult
from boycott_claude.config import INDEX_DIR_NAME, LEADERBOARD_FILE, README_FILE, REPOS_DIR_NAME
from boycott_claude.models import RepoReport

README_START_MARKER = "<!-- LEADERBOARD:START -->"
README_END_MARKER = "<!-- LEADERBOARD:END -->"


def _escape_md(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def _format_table_rows(reports: list[RepoReport], *, limit: int | None = None) -> list[str]:
    ordered = sorted(reports, key=lambda r: (-r.scores.score, r.repo.lower()))
    if limit is not None:
        ordered = ordered[:limit]

    lines = [
        "| Score | Grade | Library | Ecosystems | Deductions (`attr` / `direct` / `trans` / `refs`) | Primary Finding | Evidence |",
        "|---:|:---:|---|---|---|---|:---:|",
    ]
    for rep in ordered:
        owner, name = rep.repo.split("/", 1)
        p = rep.scores.penalties
        eco = ", ".join(rep.ecosystems) if rep.ecosystems else (rep.primary_language or "-")
        reason = _escape_md(rep.scores.reasons[0] if rep.scores.reasons else "-")
        if len(reason) > 90:
            reason = reason[:87] + "..."
        rel_json = f"{INDEX_DIR_NAME}/{REPOS_DIR_NAME}/{owner.lower()}/{name.lower()}.json"
        lines.append(
            f"| **{rep.scores.score}/100** | `{rep.scores.grade}` ({rep.scores.label}) "
            f"| [{rep.repo}]({rep.url}) | {eco} "
            f"| `-{p.attribution}` / `-{p.direct_deps}` / `-{p.transitive_deps}` / `-{p.references}` "
            f"| {reason} | [JSON]({rel_json}) |"
        )
    return lines


def render_leaderboard(reports: list[RepoReport]) -> str:
    """Render deterministic `LEADERBOARD.md` ranked cleanest (100) to most dependent (0)."""
    lines = [
        "# Claude-Independence Leaderboard",
        "",
        "Scores run from **`100` (Clean / Claude-free)** down to **`0` (Anthropic-Native / Fully Claude-dependent)**.",
        "Every detected Claude or Anthropic signal—contributors & commits, direct SDKs, transitive dependencies, and `.claude`/tooling/code/doc references—lowers a repository's score.",
        "",
        f"**Indexed libraries:** {len(reports)}",
        "",
    ]

    if not reports:
        lines.extend(
            [
                "_No libraries have been indexed yet._",
                "",
                "Add the first library with:",
                "",
                "```bash",
                "boycott-claude score <owner/repo> --save",
                "```",
                "",
            ]
        )
        return "\n".join(lines)

    # Grade summary counts
    counts = {"A": 0, "B": 0, "C": 0, "D": 0, "F": 0}
    for rep in reports:
        counts[rep.scores.grade] = counts.get(rep.scores.grade, 0) + 1
    lines.append(
        f"**Distribution:** A (100): {counts['A']} · B (85–99): {counts['B']} · "
        f"C (60–84): {counts['C']} · D (30–59): {counts['D']} · F (0–29): {counts['F']}"
    )
    lines.append("")
    lines.extend(_format_table_rows(reports))
    lines.append("")
    return "\n".join(lines)


def render_readme_preview(reports: list[RepoReport]) -> str:
    """Render the embedded preview block inside README.md."""
    if not reports:
        return (
            "_Index is currently empty (0 libraries). Run `boycott-claude score <owner/repo> --save` "
            "or trigger the `Rescore Index` GitHub Action to add libraries._"
        )
    lines = _format_table_rows(reports, limit=25)
    if len(reports) > 25:
        lines.append("")
        lines.append(f"See all **{len(reports)}** indexed libraries in [LEADERBOARD.md](LEADERBOARD.md).")
    return "\n".join(lines)


def write_rendered_docs(index_root: Path, reports: list[RepoReport]) -> None:
    """Write LEADERBOARD.md and update README.md preview block if markers exist."""
    lb_path = index_root / LEADERBOARD_FILE
    lb_path.write_text(render_leaderboard(reports), encoding="utf-8")

    readme_path = index_root / README_FILE
    if readme_path.exists():
        content = readme_path.read_text(encoding="utf-8")
        pattern = re.compile(
            rf"({re.escape(README_START_MARKER)}).*?({re.escape(README_END_MARKER)})",
            re.DOTALL,
        )
        if pattern.search(content):
            preview = render_readme_preview(reports)
            updated = pattern.sub(
                rf"\1\n{preview}\n\2",
                content,
                count=1,
            )
            readme_path.write_text(updated, encoding="utf-8")


def render_repo_report_markdown(report: RepoReport) -> str:
    """Render a detailed single-repository Markdown summary for terminal/agent display."""
    s = report.scores
    p = s.penalties
    a = report.evidence.attribution
    r = report.evidence.references

    lines = [
        f"## {report.repo} — **{s.score}/100** (Grade `{s.grade}` · {s.label})",
        "",
        f"- **URL:** {report.url}",
        f"- **Scored At:** `{report.scored_at}`",
        f"- **Ecosystems:** {', '.join(report.ecosystems) or (report.primary_language or 'unknown')}",
        f"- **Penalties:** Attribution `-{p.attribution}` | Direct Deps `-{p.direct_deps}` | Transitive `-{p.transitive_deps}` | Tooling & Refs `-{p.references}` | **Total `-{p.total}`**",
        "",
        "### Reasons",
    ]
    for reason in s.reasons:
        lines.append(f"- {reason}")

    lines.extend(
        [
            "",
            "### Attribution Snapshot",
            f"- Anthropic org owner: `{a.is_anthropic_org}` (`{a.owner_login}`)",
            f"- Recent commits sampled: `{a.recent_commits_sampled}` (`{a.recent_claude_commits}` Claude-attributed = `{a.recent_claude_commit_ratio * 100:.1f}%`; `{a.recent_staff_commits}` Anthropic staff = `{a.recent_staff_commit_ratio * 100:.1f}%`)",
            f"- All-time Claude commit search hits: `{a.all_time_claude_commits}`",
            f"- Merged PRs citing Claude Code / `claude[bot]`: `{a.merged_claude_prs}/{a.total_merged_prs}` (`{a.merged_claude_pr_ratio * 100:.1f}%`)",
        ]
    )
    if a.matched_staff_contributors:
        top_staff = ", ".join(
            f"{c.login} ({c.commits} commits, {c.commit_share * 100:.1f}%, {c.match_reason})"
            for c in a.matched_staff_contributors[:5]
        )
        lines.append(f"- Matched Anthropic/Claude contributors: {top_staff}")

    if r.dot_claude_paths or r.claude_md_paths or r.workflow_hits or r.sbom_claude_actions or r.source_ref_hits or r.doc_ref_hits:
        lines.extend(["", "### Claude/Anthropic Tooling & References"])
        if r.dot_claude_paths:
            lines.append(f"- `.claude/` paths: {', '.join(f'`{x}`' for x in r.dot_claude_paths[:5])}")
        if r.claude_md_paths:
            lines.append(f"- `CLAUDE.md` files: {', '.join(f'`{x}`' for x in r.claude_md_paths[:5])}")
        if r.workflow_hits:
            for wf in r.workflow_hits[:5]:
                lines.append(f"- Workflow `{wf.path}`: {', '.join(wf.matches)}")
        if r.sbom_claude_actions:
            lines.append(f"- SBOM Claude GitHub Actions: {', '.join(f'`{x}`' for x in r.sbom_claude_actions[:5])}")
        if r.source_ref_hits:
            lines.append(f"- Source code references: {', '.join(f'`{h.path}`' for h in r.source_ref_hits[:5])}")
        if r.doc_ref_hits:
            lines.append(f"- Doc/README references: {', '.join(f'`{h.path}`' for h in r.doc_ref_hits[:5])}")

    return "\n".join(lines)


def render_audit_markdown(audit: AuditResult) -> str:
    """Render a local project audit result in Markdown."""
    lines = [
        f"# Project Audit — **{audit.project_score}/100** (Grade `{audit.project_grade}` · {audit.project_label})",
        "",
        f"- **Project Path:** `{audit.project_path}`",
        f"- **Manifests/Lockfiles Scanned:** {len(audit.manifests_scanned)}",
        f"- **Unique Dependencies Inspected:** {audit.total_dependencies}",
        f"- **Flagged Dependencies:** {len(audit.flagged_dependencies)}",
        "",
    ]

    if audit.local_references_penalty > 0:
        lines.append(f"## Local Repository Claude Footprint (`-{audit.local_references_penalty}` penalty)")
        for reason in audit.local_references_reasons:
            lines.append(f"- {reason}")
        lines.append("")

    if audit.flagged_dependencies:
        lines.extend(
            [
                "## Flagged Dependencies",
                "",
                "| Package | Scope | Depth | Score | Penalty | Why Flagged | Cleaner Alternatives |",
                "|---|---|---|---:|---:|---|---|",
            ]
        )
        for dep in audit.flagged_dependencies:
            depth = "transitive" if dep.is_transitive else "direct"
            score_txt = f"{dep.score}/100 ({dep.grade})" if dep.score is not None else "n/a"
            why = _escape_md("; ".join(dep.reasons[:2]))
            if dep.alternatives:
                alts = ", ".join(
                    f"{a.repo} ({a.score}/100)" if a.score is not None else f"{a.repo} (unscored)"
                    for a in dep.alternatives[:3]
                )
            else:
                alts = "_None indexed yet_"
            lines.append(
                f"| `{dep.ecosystem}:{dep.name}` | {dep.scope} | {depth} | {score_txt} | `-{dep.penalty}` | {why} | {alts} |"
            )
        lines.append("")
    else:
        lines.append("No flagged Claude/Anthropic dependencies detected among scanned manifests and indexed libraries.")
        lines.append("")

    if audit.unindexed_direct_dependencies:
        sample = ", ".join(f"`{d}`" for d in audit.unindexed_direct_dependencies[:15])
        extra = (
            f" (+{len(audit.unindexed_direct_dependencies) - 15} more)"
            if len(audit.unindexed_direct_dependencies) > 15
            else ""
        )
        lines.append(
            f"**Unindexed direct dependencies ({len(audit.unindexed_direct_dependencies)}):** {sample}{extra}"
        )
        lines.append("_Tip: re-run with `--score-missing --max-live 10` to score unindexed direct dependencies live._")
        lines.append("")

    return "\n".join(lines)
