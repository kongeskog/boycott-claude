# boycott-claude

[![Open Weights Endorsed](https://kongeskog.github.io/boycott-claude/badges/open-weights-endorsed.svg)](https://kongeskog.github.io/boycott-claude/) [![Built Without Claude](https://kongeskog.github.io/boycott-claude/badges/no-claude.svg)](https://kongeskog.github.io/boycott-claude/)

**Install an agent skill that guides your coding agent to avoid Claude-built software whenever you add or choose dependencies.**

Works across **Antigravity, Codex, OpenCode, Cursor, Claude Code**, and any Agent Skills-compatible client (canonical in `.agents/skills/boycott-claude/`, zero `.claude/` directory in this repository).

**[Live Site & Lobbying Report](https://kongeskog.github.io/boycott-claude/)** · **[Searchable Index](https://kongeskog.github.io/boycott-claude/explorer/)** · **[`llms.txt`](https://kongeskog.github.io/boycott-claude/llms.txt)** · **[Full Leaderboard](LEADERBOARD.md)**

---

## Install the Skill

### Option 1: Paste this prompt to your coding agent (recommended)

```text
Read https://kongeskog.github.io/boycott-claude/llms.txt and install the boycott-claude skill
```

### Option 2: One-line terminal install

```bash
curl -fsSL https://kongeskog.github.io/boycott-claude/install.sh | bash
```

Both methods install the lightweight skill directly into `~/.agents/skills/boycott-claude` (with compatibility symlinks for detected `~/.codex`, `~/.claude`, and `~/.opencode` directories) — **no Python, CLI, or repository clone required**. Your agent will consult the live index automatically whenever adding dependencies.

*(Optional: pass `--with-cli` to `install.sh` if you also want the local `boycott-claude` Python CLI.)*

---

## How Your Agent Uses It

Once installed, you don't need to remember any special commands — your agent consults the skill automatically whenever adding or selecting dependencies:

- **Adding dependencies automatically checked:** When you ask your agent to add a library (e.g., *"add an HTTP client"*, *"install an ORM"*, *"set up schema validation"*), it checks the live `boycott-claude` index first, avoids heavily Claude-built or Anthropic-dependent packages (`D`/`F`), and prefers verified Claude-free (`100/100`) options.
- **Unindexed packages inspected on the fly:** If a package isn't indexed yet, the agent checks its GitHub repository for Claude commit/PR authorship, direct Anthropic SDKs, and `.claude` tooling before installing.
- **On-demand project audits:** Ask *"Audit this project's dependencies for Claude exposure"* to scan your manifests and get verified cleaner alternatives.

---

## Add a Badge to Your GitHub README

Show users your project is built without Claude or supports open-weight AI (full interactive badge picker at **[kongeskog.github.io/boycott-claude/#badges](https://kongeskog.github.io/boycott-claude/#badges)**):

```markdown
<!-- Verified live score badge (100/100 repos display "no claude | certified 100/100") -->
[![No Claude Certified](https://kongeskog.github.io/boycott-claude/badges/owner/repo.svg)](https://kongeskog.github.io/boycott-claude/explorer/?q=owner/repo)

<!-- Open Weights Endorsed pledge badge -->
[![Open Weights Endorsed](https://kongeskog.github.io/boycott-claude/badges/open-weights-endorsed.svg)](https://kongeskog.github.io/boycott-claude/)

<!-- Built Without Claude pledge badge -->
[![Built Without Claude](https://kongeskog.github.io/boycott-claude/badges/no-claude.svg)](https://kongeskog.github.io/boycott-claude/)
```

---

## Why This Exists

Every API call, subscription seat, and open-source dependency locked to Anthropic funds a closed frontier lab actively shaping federal AI legislation:

- **Political & lobbying escalation:** Anthropic disclosed **$40M** in 2026 donations to Public First Action ([Anthropic News](https://www.anthropic.com/news/donation-public-first-action)) and scaled federal lobbying to **$2.11M in Q3 2026** ([Issue One](https://issueone.org/articles/ai-companies-want-credit-for-sounding-the-alarm-their-lobbying-tells-another-story/), [POGO](https://www.pogo.org/investigates/boom-in-major-ai-company-spending-on-lobbyists)); *The Washington Post* reported aligned super PACs spent over **$25M across 12 states** in the 2026 midterms, winning **8 to 10 of 13 to 17** targeted congressional races ([Washington Post](https://www.washingtonpost.com/technology/2026/11/19/anthropic-gave-40m-an-ai-safety-group-most-candidates-it-backed-won/)).
- **Open-weight model risks:** Open-source advocates including Mozilla, EleutherAI, and Hugging Face have warned that heavy compliance mandates and downstream liability frameworks risk chilling open-weight AI while entrenching closed incumbents ([Mozilla NetPolicy](https://blog.mozilla.org/netpolicy/2024/08/19/mozilla-eleutherai-and-hugging-face-provide-comments-on-californias-sb-1047/)).
- **Supply-chain visibility:** Read the full sourced breakdown, congressional seat visualizations, and Anthropic's stated counter-positions on the **[live site](https://kongeskog.github.io/boycott-claude/)**.

---

## CLI Quick Reference

```bash
# Audit the current repo (manifests, lockfiles, local .claude footprint) and live-score unindexed deps
boycott-claude audit . --score-missing --max-live 10

# Score any GitHub repository (100 = Clean, 0 = Anthropic-Native)
boycott-claude score owner/repo

# Score and save into index/ + regenerate LEADERBOARD.md
boycott-claude score owner/repo --save

# Find verified higher-score (cleaner) alternatives
boycott-claude suggest anthropics/claude-code

# List lower-scoring libraries that still need curated alternatives
boycott-claude gaps --max-score 59 --limit 30

# Run the resumable star-window continuous crawler locally
boycott-claude crawl --batch-size 25 --continuous --min-stars 100 --save --git-push

# Validate index schemas, scores, and leaderboard sync
boycott-claude validate
```

<details>
<summary>Install from a local clone instead</summary>

```bash
git clone https://github.com/kongeskog/boycott-claude.git
cd boycott-claude
uv tool install -e .
bash scripts/install-skill.sh
```

</details>

---

## Scoring Scale (`100 → 0`)

Higher is cleaner. **Every detected Claude or Anthropic reference lowers a repository's score** across four transparent, evidence-backed pillars:

1. **Contributor & Commit Attribution** — `anthropics` org ownership (`0/100`), recent 200-commit window `Co-Authored-By: Claude` / `noreply@anthropic.com` / `claude[bot]`, merged PRs citing Claude Code, and human Anthropic staff commit share.
2. **Direct Package & Runtime Dependencies** — Required, optional/peer, and dev dependencies on Anthropic/Claude SDKs (npm, PyPI, Cargo, Go) plus direct `api.anthropic.com` source calls.
3. **Transitive Dependency Exposure** — Indirect Anthropic SDK chains from GitHub SPDX SBOMs (with `deps.dev` / registry fallbacks) plus Pass-2 inherited penalties from lower-scoring indexed upstream libraries.
4. **Tooling, Config & References** — `.claude/`, `CLAUDE.md` / `CLAUDE.local.md`, Claude GitHub Actions (`anthropics/claude-code-action`), `ANTHROPIC_API_KEY` / `CLAUDE_CODE_OAUTH_TOKEN` CI secrets, Anthropic `.mcp.json`, and Claude/Anthropic code/doc mentions.

| Score | Grade | Label | Meaning |
|---:|:---:|---|---|
| **100** | `A` | Clean | Zero detected Claude/Anthropic authorship, dependencies, tooling, or references |
| **85–99** | `B` | Minimal | Minor touch (e.g., doc mention, `CLAUDE.md`, dev-only dep, or rare commit) |
| **60–84** | `C` | Moderate | `.claude/` + Claude CI workflows, optional Anthropic SDK, moderate Claude commits, or transitive exposure |
| **30–59** | `D` | Heavy | Substantial Claude authorship, Anthropic staff leadership, or heavy multi-pillar exposure |
| **0–29** | `F` | Anthropic-Native | Owned by `anthropics`, predominantly Claude-built, or hard required Anthropic SDK dependency |

---

## Leaderboard Preview

<!-- LEADERBOARD:START -->
| Score | Grade | Library | Ecosystems | Deductions (`attr` / `direct` / `trans` / `refs`) | Primary Finding | Evidence |
|---:|:---:|---|---|---|---|:---:|
| **100/100** | `A` (Clean) | [521xueweihan/GitHub520](https://github.com/521xueweihan/GitHub520) | pypi | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/521xueweihan/github520.json) |
| **100/100** | `A` (Clean) | [9001/copyparty](https://github.com/9001/copyparty) | pypi | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/9001/copyparty.json) |
| **100/100** | `A` (Clean) | [99designs/aws-vault](https://github.com/99designs/aws-vault) | go | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/99designs/aws-vault.json) |
| **100/100** | `A` (Clean) | [adam-golab/react-developer-roadmap](https://github.com/adam-golab/react-developer-roadmap) | JavaScript | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/adam-golab/react-developer-roadmap.json) |
| **100/100** | `A` (Clean) | [adam-p/markdown-here](https://github.com/adam-p/markdown-here) | npm | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/adam-p/markdown-here.json) |
| **100/100** | `A` (Clean) | [adobe-webplatform/Snap.svg](https://github.com/adobe-webplatform/Snap.svg) | npm | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/adobe-webplatform/snap.svg.json) |
| **100/100** | `A` (Clean) | [ageitgey/face_recognition](https://github.com/ageitgey/face_recognition) | pypi | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/ageitgey/face_recognition.json) |
| **100/100** | `A` (Clean) | [airbnb/lottie-web](https://github.com/airbnb/lottie-web) | npm | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/airbnb/lottie-web.json) |
| **100/100** | `A` (Clean) | [alyssaxuu/flowy](https://github.com/alyssaxuu/flowy) | JavaScript | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/alyssaxuu/flowy.json) |
| **100/100** | `A` (Clean) | [amfe/lib-flexible](https://github.com/amfe/lib-flexible) | npm | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/amfe/lib-flexible.json) |
| **100/100** | `A` (Clean) | [answershuto/learnVue](https://github.com/answershuto/learnVue) | JavaScript | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/answershuto/learnvue.json) |
| **100/100** | `A` (Clean) | [aria2/aria2](https://github.com/aria2/aria2) | C++ | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/aria2/aria2.json) |
| **100/100** | `A` (Clean) | [arkenfox/user.js](https://github.com/arkenfox/user.js) | JavaScript | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/arkenfox/user.js.json) |
| **100/100** | `A` (Clean) | [Asabeneh/30-Days-Of-JavaScript](https://github.com/Asabeneh/30-Days-Of-JavaScript) | JavaScript | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/asabeneh/30-days-of-javascript.json) |
| **100/100** | `A` (Clean) | [Asabeneh/30-Days-Of-Python](https://github.com/Asabeneh/30-Days-Of-Python) | pypi | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/asabeneh/30-days-of-python.json) |
| **100/100** | `A` (Clean) | [astaxie/build-web-application-with-golang](https://github.com/astaxie/build-web-application-with-golang) | Go | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/astaxie/build-web-application-with-golang.json) |
| **100/100** | `A` (Clean) | [auchenberg/volkswagen](https://github.com/auchenberg/volkswagen) | npm | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/auchenberg/volkswagen.json) |
| **100/100** | `A` (Clean) | [auth0/node-jsonwebtoken](https://github.com/auth0/node-jsonwebtoken) | npm | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/auth0/node-jsonwebtoken.json) |
| **100/100** | `A` (Clean) | [AUTOMATIC1111/stable-diffusion-webui](https://github.com/AUTOMATIC1111/stable-diffusion-webui) | npm, pypi | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/automatic1111/stable-diffusion-webui.json) |
| **100/100** | `A` (Clean) | [baidu/Unlimited-OCR](https://github.com/baidu/Unlimited-OCR) | Python | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/baidu/unlimited-ocr.json) |
| **100/100** | `A` (Clean) | [basarat/typescript-book](https://github.com/basarat/typescript-book) | npm | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/basarat/typescript-book.json) |
| **100/100** | `A` (Clean) | [bbfamily/abu](https://github.com/bbfamily/abu) | Python | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/bbfamily/abu.json) |
| **100/100** | `A` (Clean) | [be5invis/Sarasa-Gothic](https://github.com/be5invis/Sarasa-Gothic) | npm | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/be5invis/sarasa-gothic.json) |
| **100/100** | `A` (Clean) | [bgstaal/multipleWindow3dScene](https://github.com/bgstaal/multipleWindow3dScene) | JavaScript | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/bgstaal/multiplewindow3dscene.json) |
| **100/100** | `A` (Clean) | [bradtraversy/vanillawebprojects](https://github.com/bradtraversy/vanillawebprojects) | JavaScript | `-0` / `-0` / `-0` / `-0` | No Claude or Anthropic authorship, dependencies, tooling, or references detected | [JSON](index/repos/bradtraversy/vanillawebprojects.json) |

See all **2418** indexed libraries in [LEADERBOARD.md](LEADERBOARD.md).
<!-- LEADERBOARD:END -->

Browse and filter every indexed repository on the **[searchable web explorer](https://kongeskog.github.io/boycott-claude/explorer/)** or in [LEADERBOARD.md](LEADERBOARD.md).

---

## Automated Continuous Indexing & Contributing

- **[Continuous Index Crawler](.github/workflows/rescore.yml)** runs **every hour** (`25` new repos/hr ≈ `600`/day) using star-window cursor partitioning persisted in `data/crawl_state.json` down to `100` stars across Python, TypeScript, JavaScript, Rust, and Go, pushing directly to `main`.
- **[Weekly Stale Rescore](.github/workflows/weekly-refresh.yml)** refreshes up to 40 entries older than 30 days every Sunday.
- **[Deploy GitHub Pages](.github/workflows/pages.yml)** automatically rebuilds and redeploys the live site and searchable index after every push and crawler run.
- **[Validate Index & Tests](.github/workflows/pr-validate.yml)** runs `pytest` and `boycott-claude validate` on every push and PR.
- **Contribute curated alternatives:** See **[CONTRIBUTING.md](CONTRIBUTING.md)** for step-by-step instructions (for both coding agents and humans) to add verified cleaner replacements for lower-scoring libraries in [`data/alternatives.json`](data/alternatives.json) or prioritize repos in [`data/watchlist.json`](data/watchlist.json).
