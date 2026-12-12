# Contributing to `boycott-claude`

The highest-impact way to contribute is **curating verified, cleaner open-source alternatives for lower-scoring libraries** in [`data/alternatives.json`](data/alternatives.json).

We intentionally **never** auto-match alternatives by programming language alone (because suggesting an unrelated video downloader as a replacement for an AI workflow tool destroys trust). Every alternative recommendation on the site, CLI, and Agent Skill comes strictly from human- or agent-curated **functional peer groups** in `data/alternatives.json`, automatically ranked by their verified `100 → 0` Claude-independence score.

---

## How `data/alternatives.json` Works

`data/alternatives.json` maps **functional domain categories** to lists of GitHub `owner/repo` slugs that solve the same problem in the same ecosystem:

```json
{
  "schema_version": 1,
  "description": "Curated category-to-alternatives mappings. Alternatives are always ranked by their verified Claude-independence score (higher = cleaner).",
  "categories": {
    "http-client-python": [
      "psf/requests",
      "encode/httpx"
    ],
    "orm-js": [
      "drizzle-team/drizzle-orm",
      "prisma/orm"
    ]
  }
}
```

Whenever a user or coding agent looks up a library in a category (on the web explorer, via `boycott-claude suggest`, or through the Agent Skill), `boycott-claude` automatically surfaces only the peers in that category whose **measured independence score is strictly higher**.

---

## Option A: Workflow for Coding Agents (End-to-End PR)

If you are a coding agent asked to contribute alternatives for low-scoring packages, follow this exact workflow:

### 1. Set up the local environment

```bash
uv sync --dev
```

Ensure GitHub auth is available (`GITHUB_TOKEN`, `GH_TOKEN`, or `gh auth status`) so you can score unindexed replacement candidates.

### 2. Find lower-scoring libraries that lack curated alternatives

Run `gaps` to list indexed Grade `D`/`F` repositories (`score <= 59`) with zero curated cleaner alternatives, sorted by star count:

```bash
uv run boycott-claude gaps --max-score 59 --limit 30
# Machine-readable JSON output:
uv run boycott-claude gaps --max-score 59 --limit 30 --json
# Optional ecosystem filter (pypi, npm, cargo, go):
uv run boycott-claude gaps --ecosystem pypi --max-score 59 --limit 20
```

You can also raise `--max-score 84` to include Grade `C` repositories.

### 3. Research genuine functional peers

Pick 1–5 target libraries from the `gaps` list. For each target:
1. Identify **1–3 real, actively maintained, open-source replacements** that solve the **same core job in the same ecosystem/runtime** (e.g., schema validator → schema validator, ORM → ORM, testing framework → testing framework, workflow engine → workflow engine).
2. Avoid archived repos, unmaintained forks, toy wrappers, or unrelated libraries that only share a programming language.

### 4. Score and verify every replacement candidate

Never guess that a candidate is Claude-free. Score any unindexed candidate first:

```bash
uv run boycott-claude score <candidate-owner/repo> --save
```

Verify that at least one replacement candidate scores **strictly higher** than the flagged target (ideally Grade `A` `100` or Grade `B` `85–99`). If a candidate turns out to score just as low, keep searching rather than adding a low-value suggestion.

### 5. Add the functional peer group to `data/alternatives.json`

- If an existing category already fits, append the target repo and/or cleaner peer(s) to that list.
- Otherwise, add a new category using lowercase kebab-case naming (see [Curation Standards](#curation-standards) below).
- Keep entries as canonical `owner/repo` strings (no full URLs, no duplicates, minimum 2 repos per category).

Verify suggestions resolve cleanly:

```bash
uv run boycott-claude suggest <target-owner/repo>
```

### 6. Validate and run tests before opening a PR

```bash
uv run boycott-claude validate
uv run pytest -q
```

### 7. Open a Pull Request

Keep each PR focused (1–5 related categories or up to ~10 newly scored repos so review stays fast). Fill in the PR template table showing:
- Target repo & score
- Category name
- Cleaner alternative(s) & verified score(s)
- One-line rationale explaining why they are functional equivalents

---

## Option B: Quick Workflow for Humans (No Local Setup Needed)

You can contribute cleaner alternatives directly from GitHub's web UI in under two minutes:

1. Open the **[Searchable Explorer](https://kongeskog.github.io/boycott-claude/explorer/)**, filter by Grade **`D`** or **`F`**, and click any library showing *"No curated alternatives yet"*.
2. Edit [`data/alternatives.json`](data/alternatives.json) on GitHub to add the flagged library alongside 1–3 genuine open-source peers in a functional category (e.g. `"schema-validation-js"`, `"testing-python"`, `"workflow-automation"`).
3. If any of your suggested replacement repos are not in the index yet, also add them to [`data/watchlist.json`](data/watchlist.json) so the hourly crawler scores them automatically.
4. Open a PR explaining why the repos are functional peers. GitHub Actions (`pr-validate.yml`) will automatically validate your JSON schema and category format.

---

## Curation Standards

Every entry in `data/alternatives.json` is checked by `boycott-claude validate` in CI and reviewed against these rules:

1. **Functional equivalence is mandatory.**
   Every repository in a category must perform the same primary job so a developer can plausibly choose one instead of another.
   - Good: `schema-validation-js`, `http-client-python`, `testing-python`, `orm-js`, `workflow-automation`, `vector-db`, `browser-automation-python`.
   - Bad: `lang-python`, `ai-tools`, `popular-js`, `utilities` (broad or language-only groupings are rejected by CI).
2. **Category naming convention.**
   - Lowercase kebab-case (`^[a-z0-9][a-z0-9-]*$`), never starting with `lang-`.
   - Include the ecosystem suffix (`-python`, `-js`, `-rust`, `-go`) for language-specific libraries (`-js` covers both JavaScript and TypeScript).
   - Omit the suffix for language-agnostic CLIs, self-hosted apps, or services (`coding-agent`, `llm-runtime`, `workflow-automation`, `cms`, `crm`).
3. **Valid GitHub slugs only.**
   - Format: `owner/repo` (no `https://github.com/` prefix, no trailing slash, no duplicates).
   - Minimum **2** repositories per category.
4. **Verified cleaner score.**
   - When running locally or as an agent, always verify candidates with `boycott-claude score <owner/repo> --save`.
   - Prefer Grade `A` (`100`) or Grade `B` (`85–99`) replacements. If an entire domain has moderate exposure across all tools, still include the cleanest active open-source options so developers can see the exact spread.
5. **Active, legitimate open source.**
   - Prefer established, actively maintained OSS projects over archived repos or low-adoption forks.

---

## Other Ways to Contribute

- **Prioritize unindexed libraries:** Add repositories to [`data/watchlist.json`](data/watchlist.json) so the hourly crawler scores them ahead of the star-window queue.
- **Keep Anthropic SDK lists current:** Add newly published official or wrapper packages to [`data/anthropic_packages.json`](data/anthropic_packages.json) (`core_sdk` or `integration_wrapper`).
- **Report scoring bugs or false positives:** Open an issue with the exact repository, the pillar deduction in question, and the primary GitHub commit/manifest/workflow link.
- **Repository hygiene:** This repository intentionally has **zero `.claude/` directory and zero `CLAUDE.md`**. Place any agent guidance under `.agents/`. Do not commit `.claude/` files or Claude CI workflows.
