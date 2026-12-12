"""CLI entrypoint for `boycott-claude`."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from boycott_claude.auditor import (
    audit_project,
    find_alternative_gaps,
    find_alternatives,
    load_alternatives_catalog,
)
from boycott_claude.config import resolve_index_root
from boycott_claude.discover import (
    DEFAULT_DISCOVERY_LANGUAGES,
    discover_github_repos,
    is_crawl_exhausted,
    load_crawl_state,
    load_watchlist,
    pull_next_crawl_batch,
    save_crawl_state,
)
from boycott_claude.github_client import GitHubClient
from boycott_claude.index_store import (
    load_all_reports,
    load_index_state,
    propagate_and_rebuild,
    save_report,
    validate_index,
)
from boycott_claude.manifests import normalize_package_name
from boycott_claude.pipeline import parse_repo_slug, score_repository
from boycott_claude.registries import RegistryClient
from boycott_claude.renderer import (
    render_audit_markdown,
    render_repo_report_markdown,
    write_rendered_docs,
)
from boycott_claude.site_builder import export_site_data


def _cmd_score(args: argparse.Namespace) -> int:
    index_root = resolve_index_root(args.index_dir)
    categories = [c.strip() for c in (args.category or []) if c.strip()]
    report = score_repository(
        args.repo,
        index_root=index_root,
        categories=categories,
        use_cache=not args.no_cache,
    )

    if args.save:
        save_report(index_root, report)
        reports = propagate_and_rebuild(index_root)
        write_rendered_docs(index_root, reports)
        # Reload post-propagation version of this report
        for rep in reports:
            if rep.repo.lower() == report.repo.lower():
                report = rep
                break

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(render_repo_report_markdown(report))
        if args.save:
            print(f"\nSaved to index at {index_root} and regenerated LEADERBOARD.md.")
    return 0


def _load_repo_specs_from_args(
    specs: list[str],
    *,
    include_all: bool,
    include_watchlist: bool,
    index_root: Path,
) -> list[tuple[str, list[str]]]:
    """Return list of `(repo_slug, categories)` from CLI args, watchlist, files, or existing index."""
    items: list[tuple[str, list[str]]] = []
    seen: set[str] = set()

    def _add(slug: str, cats: list[str]) -> None:
        key = slug.lower()
        if key not in seen:
            seen.add(key)
            items.append((slug, cats))

    if include_watchlist:
        for slug, cats in load_watchlist(index_root):
            _add(slug, cats)

    if include_all:
        for rep in load_all_reports(index_root):
            _add(rep.repo, rep.categories)

    for raw_spec in specs:
        candidate_path = Path(raw_spec)
        if candidate_path.is_file():
            text = candidate_path.read_text(encoding="utf-8")
            if candidate_path.suffix.lower() == ".json":
                data = json.loads(text)
                entries = data if isinstance(data, list) else data.get("repos", [])
                for entry in entries:
                    if isinstance(entry, str):
                        slug = "/".join(parse_repo_slug(entry))
                        cats: list[str] = []
                    elif isinstance(entry, dict) and entry.get("repo"):
                        slug = "/".join(parse_repo_slug(str(entry["repo"])))
                        cats = [str(c) for c in entry.get("categories", [])]
                    else:
                        continue
                    _add(slug, cats)
            else:
                for line in text.splitlines():
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    slug = "/".join(parse_repo_slug(line))
                    _add(slug, [])
        else:
            for part in raw_spec.replace(",", " ").split():
                part = part.strip()
                if not part:
                    continue
                slug = "/".join(parse_repo_slug(part))
                _add(slug, [])
    return items


def _cmd_batch(args: argparse.Namespace) -> int:
    index_root = resolve_index_root(args.index_dir)
    existing = {r.repo.lower(): r for r in load_all_reports(index_root)}
    targets = _load_repo_specs_from_args(
        args.targets,
        include_all=args.all,
        include_watchlist=args.watchlist,
        index_root=index_root,
    )

    if not targets:
        print("No repositories specified or currently indexed; nothing to score.")
        return 0

    cutoff: datetime | None = None
    if args.older_than_days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=args.older_than_days)

    extra_cats = [c.strip() for c in (args.category or []) if c.strip()]
    scored_count = 0
    failed: list[str] = []
    with GitHubClient(use_cache=not args.no_cache) as gh, RegistryClient(use_cache=not args.no_cache) as reg:
        for slug, cats in targets:
            if args.max_repos is not None and scored_count >= args.max_repos:
                print(f"[limit] reached --max-repos={args.max_repos}; stopping batch.")
                break

            prev = existing.get(slug.lower())
            if args.only_missing and prev is not None:
                continue
            if prev and cutoff is not None:
                try:
                    prev_dt = datetime.fromisoformat(prev.scored_at.replace("Z", "+00:00"))
                    if prev_dt >= cutoff:
                        print(f"[skip] {slug} (scored {prev.scored_at})")
                        continue
                except ValueError:
                    pass

            merged_cats = sorted(set(cats) | set(extra_cats) | set(prev.categories if prev else []))
            try:
                report = score_repository(
                    slug,
                    index_root=index_root,
                    github_client=gh,
                    registry_client=reg,
                    categories=merged_cats,
                )
                scored_count += 1
                print(
                    f"[ok]   {report.repo:40s}  score={report.scores.score:3d}/100 ({report.scores.grade})"
                )
                if args.save:
                    save_report(index_root, report)
            except Exception as exc:
                failed.append(f"{slug}: {exc}")
                print(f"[err]  {slug}: {exc}", file=sys.stderr)

    if args.save and scored_count > 0:
        reports = propagate_and_rebuild(index_root)
        write_rendered_docs(index_root, reports)
        print(f"\nUpdated index ({len(reports)} total libraries) and regenerated LEADERBOARD.md.")

    if failed:
        print(f"\n{len(failed)} repository(ies) failed.", file=sys.stderr)
        return 1
    return 0


def _cmd_discover(args: argparse.Namespace) -> int:
    index_root = resolve_index_root(args.index_dir)
    existing = {r.repo.lower(): r for r in load_all_reports(index_root)}
    known_slugs = set(existing.keys())

    langs = tuple(
        lang.strip() for lang in (args.languages.split(",") if args.languages else DEFAULT_DISCOVERY_LANGUAGES) if lang.strip()
    )

    candidates: list[tuple[str, list[str]]] = []
    if args.include_watchlist:
        for slug, cats in load_watchlist(index_root):
            if slug.lower() not in known_slugs and len(candidates) < args.limit:
                known_slugs.add(slug.lower())
                candidates.append((slug, cats))

    remaining = max(0, args.limit - len(candidates))
    with GitHubClient(use_cache=not args.no_cache) as gh, RegistryClient(use_cache=not args.no_cache) as reg:
        if remaining > 0:
            discovered = discover_github_repos(
                gh,
                existing_slugs=known_slugs,
                limit=remaining,
                languages=langs,
                min_stars=args.min_stars,
                topic=args.topic,
            )
            candidates.extend(discovered)

        if not candidates:
            print("No new unindexed repositories discovered.")
            return 0

        print(f"Discovered {len(candidates)} new repository(ies) to score:")
        scored_count = 0
        failed: list[str] = []
        for slug, cats in candidates:
            try:
                report = score_repository(
                    slug,
                    index_root=index_root,
                    github_client=gh,
                    registry_client=reg,
                    categories=cats,
                )
                scored_count += 1
                print(
                    f"[ok]   {report.repo:40s}  score={report.scores.score:3d}/100 ({report.scores.grade})"
                )
                if args.save:
                    save_report(index_root, report)
            except Exception as exc:
                failed.append(f"{slug}: {exc}")
                print(f"[err]  {slug}: {exc}", file=sys.stderr)

    if args.save and scored_count > 0:
        reports = propagate_and_rebuild(index_root)
        write_rendered_docs(index_root, reports)
        print(f"\nUpdated index ({len(reports)} total libraries) and regenerated LEADERBOARD.md.")

    if failed:
        print(f"\n{len(failed)} discovered repository(ies) failed.", file=sys.stderr)
        return 1
    return 0


def _sync_remote_before_checkpoint(
    index_root: Path,
    batch_reports: list,
    state: dict,
    known_slugs: set[str],
) -> None:
    """If origin/main advanced while scoring (e.g. hourly Action), sync cleanly before rebuilding."""
    fetch = subprocess.run(
        ["git", "fetch", "origin", "main"],
        cwd=index_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if fetch.returncode != 0:
        return
    behind = subprocess.run(
        ["git", "rev-list", "--count", "HEAD..origin/main"],
        cwd=index_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if behind.returncode != 0 or not behind.stdout.strip().isdigit() or int(behind.stdout.strip()) == 0:
        return

    print("[git]  origin/main advanced during batch; syncing remote index before rebuilding...")
    subprocess.run(["git", "reset", "--hard", "origin/main"], cwd=index_root, check=False)
    for rep in load_all_reports(index_root):
        known_slugs.add(rep.repo.lower())
    # Re-apply this batch's scored reports on top of latest origin/main
    for rep in batch_reports:
        save_report(index_root, rep)
        known_slugs.add(rep.repo.lower())
    state["pending_queue"] = [
        e for e in (state.get("pending_queue") or [])
        if str(e.get("repo") or "").lower() not in known_slugs
    ]


def _git_checkpoint_push(index_root: Path, total_count: int) -> None:
    """Commit and push index checkpoint to origin/main cleanly."""
    cmds = [
        ["git", "add", "index/", "data/crawl_state.json", "LEADERBOARD.md", "README.md"],
        ["git", "commit", "-m", f"chore(index): continuous crawl checkpoint ({total_count} total)"],
        ["git", "push", "origin", "main"],
    ]
    for cmd in cmds:
        res = subprocess.run(cmd, cwd=index_root, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            if "nothing to commit" in (res.stdout + res.stderr).lower():
                return
            print(f"[git-warn] {' '.join(cmd)} failed: {res.stderr.strip()}", file=sys.stderr)
            return
    print(f"[git]  pushed checkpoint ({total_count} total libraries) to origin/main.")


def _cmd_crawl(args: argparse.Namespace) -> int:
    index_root = resolve_index_root(args.index_dir)
    langs = tuple(
        lang.strip()
        for lang in (args.languages.split(",") if args.languages else DEFAULT_DISCOVERY_LANGUAGES)
        if lang.strip()
    )
    state = load_crawl_state(index_root, min_stars=args.min_stars, languages=langs)
    existing = {r.repo.lower(): r for r in load_all_reports(index_root)}
    known_slugs = set(existing.keys())

    max_batches = None if args.continuous else max(1, int(args.max_batches))
    max_rate_wait = 3700.0 if args.continuous else 65.0
    batches_done = 0
    total_scored = 0

    with (
        GitHubClient(use_cache=not args.no_cache, max_rate_wait=max_rate_wait) as gh,
        RegistryClient(use_cache=not args.no_cache) as reg,
    ):
        while max_batches is None or batches_done < max_batches:
            # 1. Prioritize any unindexed watchlist entries first
            candidates: list[tuple[str, list[str]]] = []
            for slug, cats in load_watchlist(index_root):
                if slug.lower() not in known_slugs and len(candidates) < args.batch_size:
                    known_slugs.add(slug.lower())
                    candidates.append((slug, cats))

            # 2. Fill remainder from persisted star-window cursor state
            needed = max(0, args.batch_size - len(candidates))
            if needed > 0:
                cursor_batch = pull_next_crawl_batch(
                    gh,
                    state,
                    existing_slugs=known_slugs,
                    batch_size=needed,
                    languages=langs,
                    topic=args.topic,
                )
                for slug, cats in cursor_batch:
                    known_slugs.add(slug.lower())
                    candidates.append((slug, cats))

            if not candidates:
                if args.save:
                    save_crawl_state(index_root, state)
                if is_crawl_exhausted(state, langs):
                    print(
                        f"Crawl complete: all repositories down to min_stars={state['min_stars']} "
                        f"across {', '.join(langs)} have been indexed."
                    )
                else:
                    print("No new unindexed candidates returned in this batch.")
                break

            batches_done += 1
            print(
                f"=== Crawl batch {batches_done}: scoring {len(candidates)} repos "
                f"(queue remaining: {len(state.get('pending_queue') or [])}) ==="
            )
            batch_reports = []
            for slug, cats in candidates:
                try:
                    report = score_repository(
                        slug,
                        index_root=index_root,
                        github_client=gh,
                        registry_client=reg,
                        categories=cats,
                    )
                    batch_reports.append(report)
                    total_scored += 1
                    print(
                        f"[ok]   {report.repo:40s}  score={report.scores.score:3d}/100 ({report.scores.grade})"
                    )
                    if args.save:
                        save_report(index_root, report)
                except Exception as exc:
                    print(f"[err]  {slug}: {exc}", file=sys.stderr)

            state["total_batches_completed"] = int(state.get("total_batches_completed") or 0) + 1
            if args.save:
                if args.git_push and batch_reports:
                    _sync_remote_before_checkpoint(index_root, batch_reports, state, known_slugs)
                save_crawl_state(index_root, state)
                if batch_reports:
                    reports = propagate_and_rebuild(index_root)
                    write_rendered_docs(index_root, reports)
                    print(
                        f"[save] index now has {len(reports)} libraries "
                        f"(+{len(batch_reports)} this batch, +{total_scored} this run)."
                    )
                    if args.git_push:
                        errors = validate_index(index_root)
                        if not errors:
                            _git_checkpoint_push(index_root, len(reports))
                        else:
                            print(f"[warn] skipping git push due to validation errors: {errors}", file=sys.stderr)

            if is_crawl_exhausted(state, langs):
                print(
                    f"Crawl complete: all repositories down to min_stars={state['min_stars']} "
                    f"across {', '.join(langs)} have been indexed."
                )
                break

    return 0


def _cmd_propagate(args: argparse.Namespace) -> int:
    index_root = resolve_index_root(args.index_dir)
    reports = propagate_and_rebuild(index_root)
    write_rendered_docs(index_root, reports)
    print(f"Propagated transitive scores across {len(reports)} indexed library(ies) and updated LEADERBOARD.md.")
    return 0


def _cmd_render(args: argparse.Namespace) -> int:
    index_root = resolve_index_root(args.index_dir)
    reports = load_all_reports(index_root)
    write_rendered_docs(index_root, reports)
    print(f"Rendered LEADERBOARD.md and README.md for {len(reports)} indexed library(ies).")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    index_root = resolve_index_root(args.index_dir)
    errors = validate_index(index_root)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print(f"OK: index at {index_root} is valid and in sync.")
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    index_root = resolve_index_root(args.index_dir)
    reports_by_slug, package_to_repo = load_index_state(index_root)

    result = audit_project(
        Path(args.path),
        index_root=index_root,
        reports_by_slug=reports_by_slug,
        package_to_repo=package_to_repo,
        score_missing=args.score_missing,
        max_live=args.max_live,
    )

    if args.save_to_index and result.newly_scored_reports:
        for rep in result.newly_scored_reports:
            save_report(index_root, rep)
        reports = propagate_and_rebuild(index_root)
        write_rendered_docs(index_root, reports)

    if args.format == "json":
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print(render_audit_markdown(result))
    return 0


def _cmd_suggest(args: argparse.Namespace) -> int:
    index_root = resolve_index_root(args.index_dir)
    reports_by_slug, package_to_repo = load_index_state(index_root)
    catalog = load_alternatives_catalog(index_root)

    query = args.target.strip()
    target_repo: str | None = None
    if ":" in query and "/" not in query.split(":", 1)[0]:
        eco, pkg = query.split(":", 1)
        target_repo = package_to_repo.get(f"{eco.lower()}:{normalize_package_name(eco, pkg)}")
    elif "/" in query:
        owner, name = parse_repo_slug(query)
        target_repo = f"{owner}/{name}"
    else:
        for eco in ("npm", "pypi", "cargo", "go"):
            found = package_to_repo.get(f"{eco}:{normalize_package_name(eco, query)}")
            if found:
                target_repo = found
                break

    if not target_repo:
        print(
            f"No indexed repository found for {query!r}. "
            "Score candidate alternatives directly with `boycott-claude score <owner/repo>`."
        )
        return 0

    rep = reports_by_slug.get(target_repo.lower())
    target_score = rep.scores.score if rep else None
    suggestions = find_alternatives(
        target_repo,
        target_score=target_score,
        reports_by_slug=reports_by_slug,
        alternatives_catalog=catalog,
    )

    if args.json:
        print(
            json.dumps(
                {
                    "target_repo": target_repo,
                    "target_score": target_score,
                    "alternatives": [
                        {
                            "repo": s.repo,
                            "score": s.score,
                            "grade": s.grade,
                            "category": s.category,
                            "source": s.source,
                        }
                        for s in suggestions
                    ],
                },
                indent=2,
            )
        )
        return 0

    score_lbl = f"{target_score}/100" if target_score is not None else "unscored"
    print(f"## Cleaner alternatives for `{target_repo}` (current score: {score_lbl})\n")
    if not suggestions:
        print(
            "No higher-scoring indexed alternatives found yet. "
            "Pick 2–3 open-source alternatives in the same ecosystem and verify them with `boycott-claude score <owner/repo> --save`."
        )
        return 0

    for alt in suggestions:
        alt_score = f"**{alt.score}/100** (`{alt.grade}`)" if alt.score is not None else "_unscored_"
        print(f"- `{alt.repo}` — {alt_score} (category: `{alt.category}`, source: {alt.source})")
    return 0


def _cmd_gaps(args: argparse.Namespace) -> int:
    index_root = resolve_index_root(args.index_dir)
    reports = load_all_reports(index_root)
    catalog = load_alternatives_catalog(index_root)
    gaps = find_alternative_gaps(
        reports,
        catalog,
        max_score=args.max_score,
        ecosystem=args.ecosystem,
        sort_by=args.sort,
    )
    total = len(gaps)
    shown = gaps[: args.limit] if args.limit and args.limit > 0 else gaps

    if args.json:
        print(
            json.dumps(
                {
                    "max_score": args.max_score,
                    "ecosystem": args.ecosystem,
                    "total_gaps": total,
                    "showing": len(shown),
                    "gaps": shown,
                },
                indent=2,
            )
        )
        return 0

    if not shown:
        print(f"No indexed libraries with score <= {args.max_score} are missing curated alternatives.")
        return 0

    print(
        f"## Libraries needing curated alternatives (score <= {args.max_score}, showing {len(shown)} of {total})\n"
    )
    print("| Score | Grade | Stars | Library | Ecosystem | Description |")
    print("|---:|:---:|---:|---|---|---|")
    for g in shown:
        eco = ", ".join(g["ecosystems"]) if g["ecosystems"] else (g["primary_language"] or "-")
        desc = (g["description"] or "-").replace("|", "\\|")
        print(
            f"| **{g['score']}/100** | `{g['grade']}` | {g['stars']:,} | `{g['repo']}` | {eco} | {desc} |"
        )
    print("\nSee CONTRIBUTING.md to add curated functional peer groups to `data/alternatives.json`.")
    return 0


def _cmd_lookup(args: argparse.Namespace) -> int:
    index_root = resolve_index_root(args.index_dir)
    reports_by_slug, package_to_repo = load_index_state(index_root)
    query = args.target.strip()
    rep = reports_by_slug.get(query.lower())
    if rep is None and ":" in query:
        eco, pkg = query.split(":", 1)
        slug = package_to_repo.get(f"{eco.lower()}:{normalize_package_name(eco, pkg)}")
        if slug:
            rep = reports_by_slug.get(slug.lower())
    if rep is None:
        print(f"Not in index: {query}")
        return 1
    if args.json:
        print(json.dumps(rep.to_dict(), indent=2))
    else:
        print(render_repo_report_markdown(rep))
    return 0


def _cmd_build_site(args: argparse.Namespace) -> int:
    index_root = resolve_index_root(args.index_dir)
    out_dir = Path(args.output) if args.output else None
    out_file = export_site_data(index_root, output_dir=out_dir)
    print(f"Built site data at {out_file}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="boycott-claude",
        description="Index and score open-source libraries on a 100-to-0 Claude-independence scale.",
    )
    parser.add_argument(
        "--index-dir",
        default=None,
        help="Path to boycott-claude index repository (defaults to BOYCOTT_CLAUDE_INDEX or package root).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_score = sub.add_parser("score", help="Score a single GitHub repository (100 = Clean, 0 = Anthropic-Native).")
    p_score.add_argument("repo", help="GitHub repo slug (owner/repo) or URL.")
    p_score.add_argument("--save", action="store_true", help="Save into index, propagate, and re-render leaderboard.")
    p_score.add_argument("--category", action="append", help="Optional category tag (repeatable).")
    p_score.add_argument("--json", action="store_true", help="Emit full JSON report.")
    p_score.add_argument("--no-cache", action="store_true", help="Bypass local HTTP disk cache.")
    p_score.set_defaults(func=_cmd_score)

    p_batch = sub.add_parser("batch", help="Score multiple GitHub repos or refresh existing index.")
    p_batch.add_argument("targets", nargs="*", help="Repo slugs (space/comma-separated), URLs, or text/JSON files.")
    p_batch.add_argument("--all", action="store_true", help="Include all currently indexed repositories.")
    p_batch.add_argument("--watchlist", action="store_true", help="Include repositories from data/watchlist.json.")
    p_batch.add_argument("--only-missing", action="store_true", help="Skip repositories already in the index.")
    p_batch.add_argument("--older-than-days", type=int, default=None, help="Only re-score entries older than N days.")
    p_batch.add_argument("--max-repos", type=int, default=None, help="Cap number of repos scored in this run.")
    p_batch.add_argument("--category", action="append", help="Optional category tag applied to all targets (repeatable).")
    p_batch.add_argument("--save", action="store_true", help="Persist scored reports, propagate, and render.")
    p_batch.add_argument("--no-cache", action="store_true", help="Bypass local HTTP disk cache.")
    p_batch.set_defaults(func=_cmd_batch)

    p_disc = sub.add_parser("discover", help="Auto-discover unindexed popular GitHub open-source repositories.")
    p_disc.add_argument("--limit", type=int, default=10, help="Max new repositories to discover and score (default: 10).")
    p_disc.add_argument(
        "--languages",
        default=None,
        help="Comma-separated languages (default: Python,TypeScript,JavaScript,Rust,Go).",
    )
    p_disc.add_argument("--min-stars", type=int, default=2000, help="Minimum star count filter (default: 2000).")
    p_disc.add_argument("--topic", default=None, help="Optional GitHub topic filter (e.g., ai, cli, web).")
    p_disc.add_argument(
        "--include-watchlist",
        action="store_true",
        help="Prioritize any unindexed entries in data/watchlist.json before GitHub search.",
    )
    p_disc.add_argument("--save", action="store_true", help="Persist scored reports, propagate, and render.")
    p_disc.add_argument("--no-cache", action="store_true", help="Bypass local HTTP disk cache.")
    p_disc.set_defaults(func=_cmd_discover)

    p_crawl = sub.add_parser(
        "crawl",
        help="Resumable star-window cursor crawler that continues past GitHub's 1,000-result cap until exhausted.",
    )
    p_crawl.add_argument("--batch-size", type=int, default=25, help="Repos to score per batch (default: 25).")
    p_crawl.add_argument("--max-batches", type=int, default=1, help="Number of batches to run (ignored with --continuous).")
    p_crawl.add_argument(
        "--continuous",
        action="store_true",
        help="Keep crawling batch after batch (waiting through rate-limit resets) until every language is exhausted.",
    )
    p_crawl.add_argument("--min-stars", type=int, default=None, help="Minimum star threshold floor (default from crawl_state.json: 100).")
    p_crawl.add_argument("--languages", default=None, help="Comma-separated languages (default: Python,TypeScript,JavaScript,Rust,Go).")
    p_crawl.add_argument("--topic", default=None, help="Optional GitHub topic filter.")
    p_crawl.add_argument("--save", action="store_true", help="Persist scored repos, crawl cursor, index, and LEADERBOARD.md after every batch.")
    p_crawl.add_argument("--git-push", action="store_true", help="Validate, commit, and push checkpoint to origin/main after each saved batch.")
    p_crawl.add_argument("--no-cache", action="store_true", help="Bypass local HTTP disk cache.")
    p_crawl.set_defaults(func=_cmd_crawl)

    p_prop = sub.add_parser("propagate", help="Run Pass-2 index transitive propagation and re-render.")
    p_prop.set_defaults(func=_cmd_propagate)

    p_render = sub.add_parser("render", help="Regenerate LEADERBOARD.md and README.md preview.")
    p_render.set_defaults(func=_cmd_render)

    p_val = sub.add_parser("validate", help="Validate index JSON schemas, scores, and leaderboard sync.")
    p_val.set_defaults(func=_cmd_validate)

    p_audit = sub.add_parser("audit", help="Audit a local project directory for Claude/Anthropic exposure.")
    p_audit.add_argument("path", nargs="?", default=".", help="Target local project directory (default: .).")
    p_audit.add_argument("--score-missing", action="store_true", help="Score unindexed direct dependencies live.")
    p_audit.add_argument("--max-live", type=int, default=10, help="Max live repos to score during audit (default: 10).")
    p_audit.add_argument("--save-to-index", action="store_true", help="Persist newly live-scored repos into index.")
    p_audit.add_argument("--format", choices=("md", "json"), default="md", help="Output format (default: md).")
    p_audit.set_defaults(func=_cmd_audit)

    p_sug = sub.add_parser("suggest", help="Suggest verified higher-score alternatives for a repo or package.")
    p_sug.add_argument("target", help="GitHub owner/repo, eco:package, or package name.")
    p_sug.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_sug.set_defaults(func=_cmd_suggest)

    p_gaps = sub.add_parser(
        "gaps",
        help="List low-scoring indexed repositories that do not yet have curated cleaner alternatives.",
    )
    p_gaps.add_argument(
        "--max-score",
        type=int,
        default=59,
        help="Include libraries with score <= N (default: 59, Grades D & F).",
    )
    p_gaps.add_argument(
        "--ecosystem",
        default=None,
        help="Optional ecosystem filter (pypi, npm, cargo, go).",
    )
    p_gaps.add_argument(
        "--sort",
        choices=("stars", "score"),
        default="stars",
        help="Sort by highest star count (default) or lowest score first.",
    )
    p_gaps.add_argument(
        "--limit",
        type=int,
        default=30,
        help="Max rows to print (0 for all; default: 30).",
    )
    p_gaps.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_gaps.set_defaults(func=_cmd_gaps)

    p_lkp = sub.add_parser("lookup", help="Look up an already-indexed repository or eco:package.")
    p_lkp.add_argument("target", help="GitHub owner/repo or eco:package.")
    p_lkp.add_argument("--json", action="store_true", help="Emit JSON output.")
    p_lkp.set_defaults(func=_cmd_lookup)

    p_site = sub.add_parser("build-site", help="Export live index data for the static GitHub Pages site.")
    p_site.add_argument("--output", default=None, help="Optional output directory (defaults to <index-root>/site).")
    p_site.set_defaults(func=_cmd_build_site)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
