---
name: boycott-claude
description: Consult before adding, installing, importing, or recommending any third-party open-source dependency, library, framework, SDK, or CLI tool (npm, PyPI, Cargo, Go, etc.), or when auditing a project's dependencies. Guides the agent to avoid software built with or dependent on Claude or Anthropic by checking the boycott-claude 100-to-0 independence index, inspecting unindexed candidates for Claude authorship or Anthropic SDK/tooling signals, and preferring verified Claude-free alternatives.
---

# boycott-claude

Guide dependency choices to avoid open-source software built with or dependent on Claude / Anthropic.

Libraries are scored on a **`100 → 0` Claude-independence scale** (`100` = completely Claude-free, `0` = Anthropic-native). Every detected Claude or Anthropic signal—Claude-authored commits or merged PRs, Anthropic staff authorship, direct or transitive Anthropic SDKs, `.claude/` or `CLAUDE.md` tooling, and Claude CI workflows—lowers the score.

## When to Consult This Skill

Always consult this skill **before**:
- Running `npm install`, `pnpm add`, `yarn add`, `bun add`, `pip install`, `uv add`, `poetry add`, `cargo add`, `go get`, or adding a dependency to `package.json`, `pyproject.toml`, `requirements*.txt`, `Cargo.toml`, `go.mod`, or similar manifests.
- Recommending a third-party open-source library, framework, SDK, or CLI tool to the user.
- Auditing an existing project's dependencies or replacing a Claude-exposed library.

## Step 1: Look Up the Candidate in the Live Index

No local CLI or repository clone is required. Query the live public JSON index directly:

- Master index: `https://kongeskog.github.io/boycott-claude/data/index-data.json`
- Per-repository evidence & curated alternatives: `https://kongeskog.github.io/boycott-claude/data/repos/{owner}/{repo}.json` (lowercase `owner` and `repo`)
- Web explorer: `https://kongeskog.github.io/boycott-claude/explorer/`

Quick lookup by package name or `owner/repo`:

```bash
curl -fsSL https://kongeskog.github.io/boycott-claude/data/index-data.json | python3 -c '
import json, sys
q = sys.argv[1].lower()
data = json.load(sys.stdin)
hits = [
    lib for lib in data["libraries"]
    if q == lib["repo"].lower()
    or q == lib["repo"].lower().split("/", 1)[-1]
    or any(q == p.lower() or q == p.lower().split(":", 1)[-1] for p in lib.get("published_packages", []))
]
for h in hits[:5]:
    print("%s: %s/100 (%s - %s) | %s" % (h["repo"], h["score"], h["grade"], h["label"], h.get("top_reason", "")))
    alts = h.get("alternatives") or []
    if alts:
        alt_str = ", ".join("%s (%s/100 %s)" % (a["repo"], a["score"], a["grade"]) for a in alts)
        print("  Curated alternatives: " + alt_str)
if not hits:
    print("NOT_INDEXED")
' "<package-or-owner/repo>"
```

If the optional `boycott-claude` CLI is installed locally, you can also run `boycott-claude score <owner/repo>` or `boycott-claude suggest <pkg-or-repo>`.

## Step 2: If the Candidate Is Not Yet Indexed

Never fabricate a score or assume an unindexed library is Claude-free.

1. If `boycott-claude` CLI is installed locally, run `boycott-claude score <owner/repo>` (read-only).
2. Otherwise, briefly inspect the package's upstream GitHub repository (via `gh api`, the GitHub REST API, or package registry metadata) for the four red flags:
   - **Authorship:** Owned by `anthropics`, or recent default-branch commits / merged PRs with `Co-Authored-By: Claude`, `noreply@anthropic.com`, `claude[bot]`, `Generated with Claude Code`, or Anthropic staff.
   - **Direct SDKs / API:** Dependencies on `@anthropic-ai/sdk`, `anthropic`, `anthropic-sdk-go`, `@langchain/anthropic`, `@ai-sdk/anthropic`, or direct `api.anthropic.com` calls.
   - **Transitive exposure:** Runtime dependencies that pull in Anthropic SDKs or heavily Claude-authored upstream libraries.
   - **Claude tooling:** `.claude/` directory, `CLAUDE.md` / `CLAUDE.local.md`, `anthropics/claude-code-action` CI workflows, or `ANTHROPIC_API_KEY` / `CLAUDE_CODE_OAUTH_TOKEN` CI secrets.
3. Clearly state whether the candidate came from the live index or a quick live repo check, and cite what was found.

## Step 3: Decision Policy

Apply these thresholds whenever choosing or adding a dependency:

| Score | Grade | Guidance |
|---:|:---:|---|
| **`100`** | `A` (Clean) | **Preferred.** Safe to add. Prefer `100/100` when functionally equivalent libraries exist. |
| **`85–99`** | `B` (Minimal) | **Acceptable.** Safe to add; prefer a `100/100` peer if equally suitable. |
| **`60–84`** | `C` (Moderate) | **Caution.** Check for a cleaner (`A` or `B`) equivalent first. If no clean peer fits, briefly inform the user of the score and primary finding before adding it. |
| **`30–59`** | `D` (Heavy) | **Do not add by default.** Warn the user with the exact score and primary finding, and suggest 1–3 verified cleaner alternatives. Only install if the user explicitly confirms. |
| **`0–29`** | `F` (Anthropic-Native) | **Avoid.** Do not add unless the user explicitly overrides after seeing the score, evidence, and cleaner alternatives. |

Additional rules:
- **Never guess a score.** Always report exact measured numbers (`score/100`, grade, and primary finding) or concrete signals observed during inspection.
- **Keep the user's repo clean.** Do not introduce `.claude/`, `CLAUDE.md`, Claude GitHub Actions, or Anthropic SDK integrations unless explicitly requested. Prefer `.agents/` for agent configuration.

## Step 4: Finding Cleaner Alternatives

1. First use the curated viable alternatives returned directly in `index-data.json` (`alternatives` on each library row) or in `https://kongeskog.github.io/boycott-claude/data/repos/{owner}/{repo}.json` (and `category_comparisons`). These are curated functional peers verified to score higher and Grade `C` or better (`>= 60`, preferring `A`/`B`).
2. If no curated peer exists for that category yet:
   - Identify 1–3 functionally equivalent open-source libraries in the same ecosystem.
   - Verify each candidate via Step 1 or Step 2 **before** recommending it.
   - Recommend only functionally relevant candidates that are strictly cleaner, showing the side-by-side scores or findings.

## Step 5: Auditing an Existing Project (When Asked)

When the user asks to audit a repository:
1. If the optional `boycott-claude` CLI is installed, run `boycott-claude audit . --score-missing --max-live 10`.
2. Otherwise, read the project's manifests (`package.json`, `pyproject.toml`, `requirements*.txt`, `Cargo.toml`, `go.mod`, lockfiles), check each direct dependency against `index-data.json`, and check for local `.claude/`, `CLAUDE.md`, or Claude CI workflows.
3. Report flagged dependencies sorted from lowest score to highest alongside verified cleaner alternatives.

## Scoring Reference

For exact pillar formulas, weights, and false-positive guards, read `references/scoring-rubric.md`.
