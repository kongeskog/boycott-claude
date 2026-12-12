## Summary

<!-- Briefly describe the curated alternatives, scored repos, or fix in this PR. -->

## Curated Alternatives Added (if applicable)

| Target Repo (Score) | Category | Cleaner Alternative(s) (Score) | Why functionally equivalent |
|---|---|---|---|
| `owner/target` (`XX/100`) | `domain-eco` | `owner/clean` (`100/100`) | _One-line comparison_ |

## Checklist

- [ ] Every replacement is a genuine, actively maintained functional peer in the same ecosystem
- [ ] Category keys in `data/alternatives.json` use lowercase kebab-case (no `lang-*` buckets)
- [ ] Replacement scores were verified with `boycott-claude score` (or unindexed candidates were added to `data/watchlist.json`)
- [ ] `uv run boycott-claude validate` and `uv run pytest -q` pass (if editing locally)
- [ ] No `.claude/` directory or `CLAUDE.md` files were added
