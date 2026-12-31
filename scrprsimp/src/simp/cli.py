from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx
from rich.console import Console
from rich.table import Table

from .archives import link_excludes
from .auth import assert_logged_in, build_client
from .bookmarks import Bookmark, collect_targets
from .cdl_errors import GONE, describe
from .config import Config, load_config
from .download import (
    ModelResult,
    download_model,
    export_url_list,
    failed_slugs,
    fullsize_model,
    later_model,
    later_slugs,
    retry_model,
    smaller_copies,
)
from .estimate import estimate_models
from .filters import ONLY_CHOICES, RunFilter, model_rules, parse_thread_pages
from .hosts import MediaLink, link_to_dict, links_from_rows
from .space import DriveFull, check_space
from .thread import CrawlLinks, crawl_thread
from .util import ensure_dir, polite_sleep

# soft_wrap: a long line stays one line in job logs (the page wraps it)
console = Console(soft_wrap=True)


def _add_bookmark_page_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--page",
        type=int,
        default=None,
        help="Only this bookmarks list page (1-based). Example: --page 3",
    )
    p.add_argument(
        "--pages",
        type=str,
        default=None,
        help="Bookmark list pages to use: 3 | 2-4 | 1,3,8 (default: all)",
    )
    p.add_argument("--limit", type=int, default=0, help="Stop after N model threads (0=all)")
    p.add_argument(
        "--no-estimate",
        action="store_true",
        help="Skip post-crawl size estimate (HEAD probes)",
    )
    _add_full_crawl_arg(p)


def _add_full_crawl_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--full-crawl",
        action="store_true",
        help="Re-crawl threads from page 1 instead of resuming at the last page seen",
    )


def _add_slow_later_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--slow-later",
        action="store_true",
        help="Save Bunkr links (one file at a time per server, slow) in state/later/ "
        "for `simp later` instead of downloading them now",
    )


def _thread_pages(spec: str) -> object:
    try:
        return parse_thread_pages(spec)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _max_files(text: str) -> int:
    n = int(text)
    if n < 0:
        raise argparse.ArgumentTypeError("--max-files is 0 (no limit) or more")
    return n


def _add_filter_args(p: argparse.ArgumentParser) -> None:
    """What to take from each thread, for this run only (see filters.py)."""
    p.add_argument(
        "--thread-pages",
        type=_thread_pages,
        default=None,
        metavar="PAGES",
        help="Only these pages of each model's thread: 1-3 | 1,3,4 | 10- | 'last 5' (default: all)",
    )
    p.add_argument(
        "--only",
        choices=ONLY_CHOICES,
        default="",
        help="Only photos or only videos (default: both)",
    )
    p.add_argument(
        "--max-files",
        type=_max_files,
        default=0,
        metavar="N",
        help="At most N new files per model (0 = no limit; album hosts may give a few more)",
    )
    p.add_argument(
        "--newest-first",
        action="store_true",
        help="Newest posts first (the last thread page first)",
    )


def _run_filter(args: argparse.Namespace) -> RunFilter:
    return RunFilter(
        pages=getattr(args, "thread_pages", None),
        only=getattr(args, "only", "") or "",
        max_files=getattr(args, "max_files", 0) or 0,
        newest_first=bool(getattr(args, "newest_first", False)),
    )


def _apply_filter(filt: RunFilter, links: list[MediaLink]) -> list[MediaLink]:
    """Type and order; pages were chosen by the crawl. Keeps a CrawlLinks' failed pages."""
    if not (filt.only or filt.newest_first):
        return links
    chosen = filt.select(list(links))
    if filt.only and len(chosen) < len(links):
        console.print(f"  {filt.only} only: {len(chosen)} of {len(links)} links (albums are sorted out as they download)")
    failed = getattr(links, "failed_pages", ())
    return CrawlLinks(chosen, failed_pages=failed) if failed else chosen


def _pages_arg(args: argparse.Namespace) -> str | int | None:
    # --page wins if both given; --pages accepts ranges/lists.
    if getattr(args, "page", None):
        return args.page
    return getattr(args, "pages", None)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="simp",
        description="Download images/videos for every model in your SimpCity bookmarks.",
    )
    p.add_argument(
        "-c",
        "--config",
        type=Path,
        default=None,
        help="Path to config.toml (default: ./config.toml)",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    login = sub.add_parser("check-auth", help="Verify cookies / browser session")
    login.set_defaults(func=cmd_check_auth)

    bm = sub.add_parser("bookmarks", help="List / export bookmarked model threads")
    bm.add_argument("--json", action="store_true", help="Print JSON")
    bm.add_argument(
        "--save",
        action="store_true",
        help="Write state/bookmarks.json with preview pictures of models not downloaded yet "
        "(Edging Heaven's Bookmarks page)",
    )
    bm.add_argument("--previews", type=int, default=3, help="Pictures per model with --save (default 3)")
    _add_bookmark_page_args(bm)
    bm.set_defaults(func=cmd_bookmarks)

    scrape = sub.add_parser(
        "scrape",
        help="Crawl bookmarked threads and export media URLs (no download)",
    )
    _add_bookmark_page_args(scrape)
    scrape.set_defaults(func=cmd_scrape)

    dl = sub.add_parser(
        "download",
        help="Full pipeline: bookmarks → crawl → cyberdrop-dl + direct download",
    )
    _add_bookmark_page_args(dl)
    dl.add_argument(
        "--skip-crawl",
        action="store_true",
        help="Reuse state/media_urls.jsonl from a previous scrape",
    )
    _add_slow_later_arg(dl)
    _add_filter_args(dl)
    dl.set_defaults(func=cmd_download)

    one = sub.add_parser(
        "thread",
        help="Scrape + download one or more thread URLs (sequential, one after another)",
    )
    one.add_argument(
        "urls",
        nargs="+",
        help="One or more https://simpcity…/threads/model-name.id/ URLs",
    )
    one.add_argument(
        "--title",
        default="",
        help="Folder name override (only applies when a single URL is given)",
    )
    one.add_argument(
        "--no-estimate",
        action="store_true",
        help="Skip size estimate (HEAD probes)",
    )
    _add_full_crawl_arg(one)
    _add_slow_later_arg(one)
    _add_filter_args(one)
    one.set_defaults(func=cmd_thread)

    retry = sub.add_parser(
        "retry",
        help="Re-run failed downloads recorded in state/failed/ (all models, or the ones named)",
    )
    retry.add_argument("models", nargs="*", help="Model slugs (folder names); default: all")
    retry.set_defaults(func=cmd_retry)

    later = sub.add_parser(
        "later",
        help="Download the Bunkr links --slow-later saved in state/later/ (all models, or the ones named)",
    )
    later.add_argument("models", nargs="*", help="Model slugs (folder names); default: all")
    later.set_defaults(func=cmd_later)

    full = sub.add_parser(
        "fullsize",
        help="Replace pictures that were saved from a smaller copy by the original (all models, or the ones named)",
    )
    full.add_argument("models", nargs="*", help="Model slugs (folder names); default: all")
    full.set_defaults(func=cmd_fullsize)

    tw = sub.add_parser(
        "twitter",
        help="Download photos and videos from the Twitter / X accounts in state/twitter.json "
        "(all models, or the ones named) into <model>/Twitter/",
    )
    tw.add_argument("models", nargs="*", help="Model folder names; default: every model with an account")
    tw.add_argument("--handle", default="", help="This account instead of the saved one (one model only)")
    tw.add_argument("--only", choices=ONLY_CHOICES, default="", help="Only photos or only videos, for this run")
    tw.add_argument("--max-files", type=_max_files, default=0, metavar="N",
                    help="At most N new files per model, for this run (0 = the saved setting)")
    tw.add_argument("--reposts", action="store_true", help="Also posts the account reposted, for this run")
    tw.set_defaults(func=cmd_twitter)

    from .clear import CLEAR_TARGETS

    clr = sub.add_parser(
        "clear",
        help="Clear project-local state (CDL history, crawl cache, downloads, …)",
    )
    clr.add_argument(
        "targets",
        nargs="*",
        choices=list(CLEAR_TARGETS),
        help="What to clear (omit to list). Pick any of: " + ", ".join(CLEAR_TARGETS),
    )
    clr.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Required for destructive targets (downloads, state)",
    )
    clr.set_defaults(func=cmd_clear)

    return p


def cmd_check_auth(args: argparse.Namespace, cfg: Config) -> int:
    with build_client(cfg) as client:
        assert_logged_in(client, cfg)
    console.print("[green]Session OK — logged into SimpCity.[/]")
    return 0


def cmd_bookmarks(args: argparse.Namespace, cfg: Config) -> int:
    with build_client(cfg) as client:
        assert_logged_in(client, cfg)
        bookmarks = collect_targets(
            client,
            cfg,
            limit=getattr(args, "limit", 0) or 0,
            pages=_pages_arg(args),
        )
        if args.save:
            from .previews import save_bookmarks

            save_bookmarks(client, cfg, bookmarks, max(0, args.previews))

    export_path = cfg.resolve(cfg.paths.urls_export)
    export_url_list(export_path, [b.url for b in bookmarks])
    console.print(f"Wrote {len(bookmarks)} URLs → {export_path}")

    if args.json:
        print(json.dumps([b.__dict__ for b in bookmarks], indent=2, ensure_ascii=False))
        return 0
    if args.save:
        return 0

    table = Table(title="Bookmarked models")
    table.add_column("#", style="dim", width=4)
    table.add_column("Title")
    table.add_column("URL", overflow="fold")
    for i, b in enumerate(bookmarks, 1):
        table.add_row(str(i), b.title, b.url)
    console.print(table)
    return 0


def _crawl_all(
    cfg: Config,
    bookmarks: list[Bookmark],
    *,
    full: bool = False,
    filter_for=None,
) -> list[tuple[Bookmark, list[MediaLink]]]:
    results: list[tuple[Bookmark, list[MediaLink]]] = []
    state = ensure_dir(cfg.resolve(cfg.paths.state_dir))
    jsonl = state / "media_urls.jsonl"
    flat_urls: list[str] = []

    # Written thread by thread so an interrupted crawl keeps what it got.
    with build_client(cfg) as client, jsonl.open("w", encoding="utf-8") as fh:
        assert_logged_in(client, cfg)
        for i, bm in enumerate(bookmarks, 1):
            console.print(f"[bold]({i}/{len(bookmarks)})[/] {bm.title}")
            try:
                pages = filter_for(bm.url).pages if filter_for else None
                links = crawl_thread(client, bm.url, cfg, full=full, pages=pages)
            except Exception as exc:
                console.print(f"  [red]crawl failed:[/] {exc}")
                links = CrawlLinks(failed_pages=[1])
            results.append((bm, links))
            row = {
                "title": bm.title,
                "thread": bm.url,
                "media": [link_to_dict(l) for l in links],
                # legacy flat fields kept for older tooling
                "kinds": [l.kind.value for l in links],
                "crawl_failed": bool(getattr(links, "failed_pages", ())),
            }
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            fh.flush()
            flat_urls.extend(l.url for l in links)
            if i < len(bookmarks):
                polite_sleep(cfg.scrape.delay_min, cfg.scrape.delay_max)

    export_url_list(cfg.resolve(cfg.paths.media_export), flat_urls)
    console.print(f"[green]Saved crawl state → {jsonl}[/]")
    return results


def _estimate(cfg: Config, results: list[tuple[Bookmark, list[MediaLink]]]) -> None:
    with build_client(cfg) as client:
        estimate_models(client, [(bm.url, links) for bm, links in results], cfg)


def _summarize(results: list[ModelResult], crawl_failed: int = 0) -> int:
    """Print totals across models; exit code 1 if anything failed."""
    ok = sum(r.ok for r in results)
    skipped = sum(r.skipped for r in results)
    better = sum(r.better for r in results)
    host_failed = [f for r in results for f in r.host_failed]
    lost = [f.kind == GONE for r in results for f in r.host_lost]
    failed = sum(len(r.failed) for r in results) + len(host_failed)
    cdl_failed = [r.slug for r in results if r.cdl_failed]
    console.print(
        f"[bold]Summary:[/] {len(results)} model(s) · [green]{ok} downloaded[/] · "
        + (f"{better} replaced by their full size · " if better else "")
        + f"{skipped} skipped · [red]{failed} failed[/]"
        + (f": {describe(host_failed)}" if host_failed else "")
        + (f" · {sum(lost)} deleted from their site" if any(lost) else "")
        + (f" · {lost.count(False)} link(s) cyberdrop-dl cannot open" if not all(lost) else "")
        + (f" · {crawl_failed} incomplete crawl(s)" if crawl_failed else "")
    )
    if cdl_failed:
        console.print(f"  [red]cyberdrop-dl failed for:[/] {', '.join(cdl_failed)}")
    if crawl_failed:
        console.print("  Crawl incomplete: rerun the original command to retry missing pages.")
    if failed or cdl_failed:
        console.print("  Retry with: [bold]simp retry[/]  (lists in state/failed/)")
        return 1
    return 1 if crawl_failed else 0


def _stopped_for_space(done: list[ModelResult], exc: DriveFull) -> int:
    """Exit 3: the drive reached its reserve. Edging Heaven holds the job for Resume."""
    _summarize(done)
    console.print(
        f"[red]{exc}[/] Stopped. Nothing half-written was kept; run this again with "
        "more space and it continues where it stopped."
    )
    return 3


def cmd_scrape(args: argparse.Namespace, cfg: Config) -> int:
    with build_client(cfg) as client:
        assert_logged_in(client, cfg)
        bookmarks = collect_targets(
            client, cfg, limit=args.limit, pages=_pages_arg(args)
        )
    export_url_list(cfg.resolve(cfg.paths.urls_export), [b.url for b in bookmarks])
    results = _crawl_all(cfg, bookmarks, full=args.full_crawl)
    total = sum(len(links) for _, links in results)
    if not args.no_estimate and results:
        _estimate(cfg, results)
    console.print(f"[bold green]Done.[/] {len(results)} threads, {total} media URLs.")
    incomplete = sum(bool(getattr(links, "failed_pages", ())) for _, links in results)
    if incomplete:
        console.print(f"[yellow]{incomplete} incomplete crawl(s). Rerun scrape to retry missing pages.[/]")
    return 1 if incomplete else 0


def _say_filter(filt: RunFilter) -> None:
    if filt.active or filt.newest_first:
        console.print(f"[bold]Taking:[/] {filt.describe()}")


def _per_model(cfg: Config, filt: RunFilter):
    """thread URL → this run's filter over that model's saved settings
    (state/model-rules.json, set on Edging Heaven's Downloads page)."""
    from .util import thread_slug_from_url

    rules = model_rules(cfg.resolve(cfg.paths.state_dir), say=console.print)
    told: set[str] = set()

    def filter_for(url: str) -> RunFilter:
        slug = thread_slug_from_url(url)
        saved = rules.get(slug)
        if saved is not None and slug not in told:
            told.add(slug)
            console.print(f"  [bold]settings for {slug}:[/] {saved.describe()}")
        return filt.over(saved)

    return filter_for


def cmd_download(args: argparse.Namespace, cfg: Config) -> int:
    filt = _run_filter(args)
    _say_filter(filt)
    filter_for = _per_model(cfg, filt)
    if args.skip_crawl:
        jsonl = cfg.resolve(cfg.paths.state_dir) / "media_urls.jsonl"
        if not jsonl.is_file():
            console.print(f"[red]No crawl state at {jsonl}. Run scrape first.[/]")
            return 1
        results: list[tuple[Bookmark, list[MediaLink]]] = []
        for line in jsonl.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            bm = Bookmark(url=row["thread"], title=row.get("title") or "")
            links = links_from_rows(row.get("media", []), exclude_extensions=link_excludes(cfg))
            pages = filter_for(bm.url).pages
            if pages:
                chosen = pages.resolve(max((l.thread_page or 0 for l in links), default=0))
                links = [l for l in links if l.thread_page in chosen]
            if row.get("crawl_failed"):
                links = CrawlLinks(links, failed_pages=[1])
            results.append((bm, links))
        if args.limit and args.limit > 0:
            results = results[: args.limit]
    else:
        try:
            check_space(cfg, cfg.models_root())  # no crawl for a download that cannot happen
        except DriveFull as exc:
            return _stopped_for_space([], exc)
        with build_client(cfg) as client:
            assert_logged_in(client, cfg)
            bookmarks = collect_targets(
                client, cfg, limit=args.limit, pages=_pages_arg(args)
            )
        export_url_list(cfg.resolve(cfg.paths.urls_export), [b.url for b in bookmarks])
        results = _crawl_all(cfg, bookmarks, full=args.full_crawl, filter_for=filter_for)

    results = [(bm, _apply_filter(filter_for(bm.url), links)) for bm, links in results]
    if not args.no_estimate and results:
        _estimate(cfg, results)

    from .util import thread_slug_from_url

    done: list[ModelResult] = []
    try:
        with build_client(cfg) as client:
            for i, (bm, links) in enumerate(results, 1):
                slug = thread_slug_from_url(bm.url)
                console.print(f"[bold]download ({i}/{len(results)})[/] {slug}  ({bm.title})")
                if not links:
                    console.print("  (no media)")
                    continue
                done.append(download_model(client, bm.url, bm.title, links, cfg, slow_later=args.slow_later,
                                           filt=filter_for(bm.url)))
    except DriveFull as exc:
        return _stopped_for_space(done, exc)

    console.print("[bold green]Pipeline finished.[/]")
    incomplete = sum(bool(getattr(links, "failed_pages", ())) for _, links in results)
    return _summarize(done, incomplete)


def cmd_thread(args: argparse.Namespace, cfg: Config) -> int:
    urls: list[str] = list(args.urls)
    done: list[ModelResult] = []
    incomplete = 0
    filt = _run_filter(args)
    _say_filter(filt)
    filter_for = _per_model(cfg, filt)
    try:
        with build_client(cfg) as client:
            assert_logged_in(client, cfg)
            for i, url in enumerate(urls, 1):
                title = args.title if len(urls) == 1 else ""
                console.print(
                    f"[bold]thread ({i}/{len(urls)})[/] {url}"
                )
                check_space(cfg, cfg.models_root())  # before crawling, not after
                model_filt = filter_for(url)
                try:
                    links = crawl_thread(client, url, cfg, full=args.full_crawl, pages=model_filt.pages)
                except Exception as exc:
                    console.print(f"  [red]crawl failed:[/] {exc}")
                    incomplete += 1
                    continue
                incomplete += bool(getattr(links, "failed_pages", ()))
                links = _apply_filter(model_filt, links)
                if links and not args.no_estimate:
                    estimate_models(client, [(url, links)], cfg)
                done.append(download_model(client, url, title, links, cfg, slow_later=args.slow_later, filt=model_filt))
    except DriveFull as exc:
        return _stopped_for_space(done, exc)
    return _summarize(done, incomplete)


def cmd_retry(args: argparse.Namespace, cfg: Config) -> int:
    available = failed_slugs(cfg)
    slugs = list(args.models) or available
    unknown = [m for m in slugs if m not in available]
    if unknown:
        console.print(f"[yellow]nothing recorded as failed for:[/] {', '.join(unknown)}")
    slugs = [m for m in slugs if m in available]
    if not slugs:
        console.print("[green]No failed downloads to retry.[/]")
        return 0
    done: list[ModelResult] = []
    try:
        with build_client(cfg) as client:
            for i, slug in enumerate(slugs, 1):
                console.print(f"[bold]retry ({i}/{len(slugs)})[/] {slug}")
                done.append(retry_model(client, cfg, slug))
    except DriveFull as exc:
        return _stopped_for_space(done, exc)
    return _summarize(done)


def cmd_later(args: argparse.Namespace, cfg: Config) -> int:
    available = later_slugs(cfg)
    slugs = list(args.models) or available
    unknown = [m for m in slugs if m not in available]
    if unknown:
        console.print(f"[yellow]nothing saved for later for:[/] {', '.join(unknown)}")
    slugs = [m for m in slugs if m in available]
    if not slugs:
        console.print("[green]Nothing saved for later.[/]")
        return 0
    done: list[ModelResult] = []
    try:
        for i, slug in enumerate(slugs, 1):
            console.print(f"[bold]later ({i}/{len(slugs)})[/] {slug}")
            done.append(later_model(cfg, slug))
    except DriveFull as exc:
        return _stopped_for_space(done, exc)
    return _summarize(done)


def cmd_fullsize(args: argparse.Namespace, cfg: Config) -> int:
    done_lists = cfg.resolve(cfg.paths.state_dir) / "done"
    known = sorted(p.stem for p in done_lists.glob("*.jsonl")) if done_lists.is_dir() else []
    unknown = [m for m in args.models if m not in known]
    if unknown:
        console.print(f"[yellow]nothing downloaded for:[/] {', '.join(unknown)}")
    slugs = [m for m in (args.models or known) if m in known and smaller_copies(cfg, m)]
    if not slugs:
        console.print("[green]No smaller copies with an original to look for.[/]")
        return 0
    done: list[ModelResult] = []
    try:
        with build_client(cfg) as client:
            for i, slug in enumerate(slugs, 1):
                console.print(f"[bold]fullsize ({i}/{len(slugs)})[/] {slug}")
                done.append(fullsize_model(client, cfg, slug))
    except DriveFull as exc:
        return _stopped_for_space(done, exc)
    return _summarize(done)


def cmd_twitter(args: argparse.Namespace, cfg: Config) -> int:
    from dataclasses import replace

    from .twitter import TwitterError, TwitterRule, build_twitter_client, parse_handle, twitter_model, twitter_rules

    rules = twitter_rules(cfg.resolve(cfg.paths.state_dir), say=console.print)
    models = list(args.models) or sorted(rules)
    if args.handle:
        handle = parse_handle(args.handle)
        if not handle or len(models) != 1:
            console.print("[red]--handle takes one Twitter account (@name or its link) and exactly one model.[/]")
            return 2
        rules[models[0]] = replace(rules.get(models[0]) or TwitterRule(handle), handle=handle)
    unknown = [m for m in models if m not in rules]
    if unknown:
        console.print(f"[yellow]no Twitter account saved for:[/] {', '.join(unknown)}")
    models = [m for m in models if m in rules]
    if not models:
        console.print("[green]No Twitter accounts to download.[/]")
        return 1 if unknown else 0
    done: list[ModelResult] = []
    unreadable = 0
    try:
        with build_twitter_client(cfg) as client:
            for i, model in enumerate(models, 1):
                rule = rules[model]
                rule = replace(rule, only=args.only or rule.only, max_files=args.max_files or rule.max_files,
                               reposts=args.reposts or rule.reposts)
                console.print(f"[bold]twitter ({i}/{len(models)})[/] {model}  (@{rule.handle})")
                try:
                    done.append(twitter_model(client, cfg, model, rule))
                except TwitterError as exc:
                    console.print(f"  [red]{exc}[/]")
                    unreadable += 1
    except DriveFull as exc:
        return _stopped_for_space(done, exc)
    code = _summarize_twitter(done)
    if unreadable:
        console.print(f"  [red]{unreadable} account(s) could not be read.[/]")
    return 1 if unreadable or unknown else code


def _summarize_twitter(results: list[ModelResult]) -> int:
    ok = sum(r.ok for r in results)
    failed = sum(len(r.failed) for r in results)
    console.print(
        f"[bold]Summary:[/] {len(results)} model(s) · [green]{ok} downloaded[/] · "
        f"{sum(r.skipped for r in results)} had already · [red]{failed} failed[/] (Twitter)"
    )
    if failed:
        console.print("  Run the Twitter download again to retry them.")
    return 1 if failed else 0


def cmd_clear(args: argparse.Namespace, cfg: Config) -> int:
    from .clear import clear_target, print_clear_menu

    targets: list[str] = list(args.targets or [])
    if not targets:
        print_clear_menu(cfg)
        return 0

    destructive = {"downloads", "state"}
    need_yes = destructive.intersection(targets)
    if need_yes and not args.yes:
        console.print(
            f"[red]Refusing to clear {', '.join(sorted(need_yes))} without --yes[/]"
        )
        return 2

    for name in targets:
        removed = clear_target(cfg, name)
        if removed:
            console.print(f"[green]cleared {name}:[/]")
            for line in removed:
                console.print(f"  - {line}")
        else:
            console.print(f"[dim]cleared {name}: nothing to remove[/]")
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        cfg = load_config(args.config)
    except (OSError, ValueError) as exc:
        console.print(f"[red]{exc}[/]")
        sys.exit(2)
    ensure_dir(cfg.resolve(cfg.paths.state_dir))
    # bookmarks --save checks which models are downloaded: it needs the drive too.
    if args.cmd in {"download", "thread", "retry", "later", "fullsize", "twitter"} or (args.cmd == "bookmarks" and args.save):
        whereto = cfg.read_whereto()
        # Only create the whereto folder itself, never its parents: a missing
        # parent means the drive isn't mounted.
        if whereto is not None and not whereto.exists() and not whereto.parent.is_dir():
            console.print(
                f"[red]Download folder {whereto} isn't available — is the drive mounted?[/]"
            )
            sys.exit(2)
        try:
            ensure_dir(cfg.models_root())
        except OSError as exc:
            console.print(f"[red]Can't create download folder: {exc}[/]")
            sys.exit(2)
    if args.cmd in {"download", "thread", "scrape"}:
        whereto = cfg.read_whereto()
        if whereto is not None:
            console.print(
                f"[dim]whereto.txt →[/] {cfg.models_root()}/<model>/"
            )
        else:
            console.print(
                f"[dim]download dir →[/] {cfg.models_root()}/<model>/  "
                f"(set a path in {cfg.paths.whereto_file} to override)"
            )
    try:
        code = args.func(args, cfg)
    except DriveFull as exc:
        console.print(f"[red]{exc}[/]")
        code = 3
    except (OSError, RuntimeError, httpx.HTTPError) as exc:
        # e.g. a 403 on /account/bookmarks: one readable line, not a traceback
        console.print(f"[red]{exc}[/]")
        code = 2
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted.[/]")
        code = 130
    sys.exit(code)


if __name__ == "__main__":
    main()
