# Operational Workflows & Maintenance Recipes

## Indexing a List of Libraries

Create a newline-delimited list (`repos.txt`) or JSON file (`[{"repo": "owner/name", "categories": ["http-client"]}]`) and run:

```bash
boycott-claude batch repos.txt --save
boycott-claude validate
```

## Refreshing Stale Entries & Auto-Discovery

Discover and score new popular GitHub repos (prioritizing unindexed entries in `data/watchlist.json`):

```bash
boycott-claude discover --include-watchlist --limit 10 --save
```

Re-score only repositories older than 7 days:

```bash
boycott-claude batch --all --older-than-days 7 --max-repos 10 --save
```

## Re-Running Transitive Propagation Only

After editing `data/anthropic_packages.json` or adding several new repos manually:

```bash
boycott-claude propagate
boycott-claude validate
```

## Rate-Limit Tips

- GitHub Core & GraphQL limits are 5,000 req/hr; Search API is 30 req/min and Code Search is 10 req/min.
- `boycott-claude` automatically paces search buckets and caches responses for 6 hours under `~/.cache/boycott-claude/`.
- Pass `--no-cache` when forcing a completely fresh scan.

## Contributing Index Updates via Git / PR

```bash
cd /path/to/boycott-claude
boycott-claude score owner/repo --save --category <tag>
boycott-claude validate
git status
git add index/ LEADERBOARD.md README.md data/
git commit -m "index: score owner/repo"
```
