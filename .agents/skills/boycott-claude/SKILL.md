---
name: boycott-claude
description: Index and score open-source GitHub libraries on a 100-to-0 Claude-independence scale (penalizing Anthropic/Claude contributors and commits, direct SDKs, transitive exposure, and .claude/Claude tooling or references), audit local projects, and find verified higher-score Claude-free alternatives. Use when checking whether a library depends on or was built with Claude or Anthropic, auditing a project to boycott or reduce Claude dependencies, adding libraries to the index, or finding cleaner open-source replacements.
argument-hint: "[audit [path] | score <owner/repo> | index <owner/repo...> | alternatives <pkg-or-repo>]"
---

# boycott-claude

Audit open-source libraries and local projects for Claude / Anthropic dependency on a **`100 → 0` independence scale** (`100` = completely Claude-free, `0` = Anthropic-native / fully Claude-dependent). Every detected Anthropic or Claude reference—commits, contributors, direct SDKs, transitive deps, `.claude/`, `CLAUDE.md`, Claude CI workflows, and source/doc mentions—lowers the score.

## Non-Negotiable Rules

1. **Never fabricate or guess a score.** Always run the `boycott-claude` CLI and report exact numbers (`score/100`, grade, per-pillar deductions, commit/PR counts, matched `.claude`/reference paths, and dependency chains).
2. **Verify every recommended alternative.** Never suggest an open-source replacement without checking its score first—either from the index (`boycott-claude suggest`) or by scoring the candidate live (`boycott-claude score <owner/repo>`).
3. **Prefer `.agents/` over `.claude/`.** When installing or creating agent skills, keep `.agents/skills/` as the canonical home.
4. **Confirm before pushing.** Save to the local index when requested (`--save`), and only commit/push or open a PR on `kongeskog/boycott-claude` when the user asks.

## Prerequisites Check

Verify the CLI is installed before running commands:

```bash
command -v boycott-claude || echo "Install with: uv tool install -e <path-to-boycott-claude-repo>"
```

GitHub authentication is resolved automatically from `GITHUB_TOKEN`, `GH_TOKEN`, or `gh auth token`.

## Core Playbooks

### 1. Score or Index GitHub Repositories

Dry-run score without modifying the index:

```bash
boycott-claude score <owner/repo>
```

Score and save into the index (automatically runs Pass-2 transitive graph propagation and updates `index/libraries.json`, `index/repos/<owner>/<repo>.json`, `LEADERBOARD.md`, and `README.md`):

```bash
boycott-claude score <owner/repo> --save --category <optional-tag>
```

Batch-index multiple repositories, a newline/JSON file, or auto-discover top unindexed GitHub libraries:

```bash
boycott-claude batch owner1/repo1 owner2/repo2 --save
boycott-claude discover --include-watchlist --limit 10 --save
```

Always report:
- Final score (`XX/100`, Grade `A–F`)
- Pillar deductions (`-attr`, `-direct`, `-trans`, `-refs`)
- Concrete evidence (recent Claude commit ratio, merged Claude Code PRs, Anthropic staff share, matched SDKs/transitive chains, and `.claude`/`CLAUDE.md`/CI/doc references)

### 2. Audit a Local Project

Audit the current working directory (scans `package.json`, `pyproject.toml`, `requirements*.txt`, `Cargo.toml`, `go.mod`, lockfiles, AND local `.claude/`/`CLAUDE.md`/workflows):

```bash
boycott-claude audit . --score-missing --max-live 10
```

Add `--save-to-index` if the user wants newly scored direct dependencies saved into the central index.

Present:
1. Overall project independence score (`XX/100`) and local `.claude`/tooling footprint.
2. Flagged direct and transitive dependencies sorted by penalty.
3. A prioritized migration checklist (removing local `.claude`/Claude CI artifacts, replacing direct Anthropic SDKs, swapping low-score upstream libraries).

### 3. Find Verified Cleaner Alternatives

First query indexed and curated alternatives:

```bash
boycott-claude suggest <owner/repo-or-eco:package>
```

If no higher-scoring alternative is indexed yet:
1. Identify 2–3 well-known open-source alternatives in the same ecosystem and category.
2. Run `boycott-claude score <candidate-owner/repo>` on each candidate.
3. Recommend only candidates whose **measured score is strictly higher** than the flagged library, showing the side-by-side score comparison.
4. Offer to save the verified alternatives into the index (`--save --category <cat>`) and record the category in `data/alternatives.json`.

### 4. Validate Before Committing Index Changes

```bash
boycott-claude validate
```

## Detailed References

- Scoring formulas, penalty weights, and false-positive guards: read `references/scoring-rubric.md`.
- Batch indexing, rate-limit handling, and PR workflows: read `references/workflows.md`.
