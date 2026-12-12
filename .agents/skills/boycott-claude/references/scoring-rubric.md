# Scoring Rubric (`100 → 0` Claude-Independence Scale)

Higher scores mean greater independence from Claude / Anthropic. Every detected Claude or Anthropic signal produces a penalty (`0–100`) in one of four pillars. Pillar penalties combine via probabilistic Noisy-OR and are subtracted from `100`:

```text
total_penalty = round(100 * (1 - (1 - p_attr) * (1 - p_direct) * (1 - 0.75 * p_trans) * (1 - p_refs)))
score         = 100 - total_penalty
```

## Grade Bands

| Score | Grade | Label |
|---:|:---:|---|
| `100` | `A` | Clean |
| `85–99` | `B` | Minimal |
| `60–84` | `C` | Moderate |
| `30–59` | `D` | Heavy |
| `0–29` | `F` | Anthropic-Native |

## Four Pillars

### 1. Contributor & Commit Attribution (`attribution`, 0–100)
- `anthropics` GitHub org ownership → automatic `100` penalty (`score = 0`).
- Recent default-branch commit window (up to 200 commits):
  - Claude co-authored / bot commits (`Co-Authored-By: Claude ... <noreply@anthropic.com>`, `noreply@anthropic.com`, `claude[bot]`, `Generated with Claude Code`): `round(85 * (1 - exp(-4.5 * ratio)))` (min `3` if >0).
  - Human Anthropic staff commits (`*@anthropic.com` excluding bot emails, or profile `company` matching `Anthropic`): `round(80 * (1 - exp(-4.0 * staff_ratio)))` (min `2` if >0).
- Merged PRs citing `Generated with Claude Code` or authored by `app/claude` relative to total merged PRs: `round(80 * (1 - exp(-4.0 * pr_ratio)))`. Only **merged** PRs count so rejected drive-by PRs cannot penalize clean maintainers.
- All-time historical Claude commit fallback (when recent window has 0): `min(15, round(3 * log2(1 + hits)))`.
- **False-positive guard:** Unrelated humans named "Claude" without `@anthropic.com` or Claude model/bot qualifiers are ignored.

### 2. Direct Package & Runtime Dependencies (`direct_deps`, 0–100)
- Required core Anthropic SDK (`@anthropic-ai/sdk`, `anthropic`, `github.com/anthropics/anthropic-sdk-go`, etc.): `80` (`90` for ≥2 core SDKs).
- Required Anthropic integration wrapper (`@langchain/anthropic`, `@ai-sdk/anthropic`, etc.): `65`.
- Direct `api.anthropic.com` in non-test source files (when no required SDK already matched): `55` (single-provider) or `25` (multi-provider).
- Optional / extra / peer Anthropic SDK: `25` (`20` for wrapper).
- Dev / test-only Anthropic SDK: `10`.

### 3. Transitive Dependency Exposure (`transitive_deps`, 0–75, composite weight `0.75`)
- **Pass 1 (SBOM + Registry Fallback):** Indirect runtime Anthropic SDK at depth 2 (`45`), depth ≥3 (`30`), or optional/dev transitive (`12`). GitHub Actions (`pkg:githubactions/*`) are excluded here and routed to Pillar 4.
- **Pass 2 (Index Graph Propagation):** Attenuated upstream penalty from lower-scoring indexed repos (`0.50×` for depth-1 runtime dep, `0.25×` for depth-2 dep; `0.25×` extra attenuation for optional/dev). Uses upstream Pass-1 `intrinsic_total` so graph propagation is deterministic and cycle-free.

### 4. Tooling, Config & References (`references`, 0–45 cap)
- `.claude/` directory present: `18`
- `CLAUDE.md` / `CLAUDE.local.md` present: `15`
- Claude GitHub Action / CLI in CI (`anthropics/claude-code-action`, etc.): `20`
- Anthropic/Claude CI secrets (`ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN`): `12`
- Anthropic/Claude `.mcp.json`: `8`
- Non-test source references to Claude model IDs / Anthropic domain: `10–20`
- Documentation / README / `AGENTS.md` / `CONTRIBUTING.md` Claude/Anthropic references: `5–10`
