"""One monitoring run: crawl the store, save a snapshot, detect changes, alert.

    python -m monitor.run                 # uses settings from the environment
    python -m monitor.run --fetcher http  # skip the browser for plain HTML sites
    python -m monitor.run --every 24h     # keep running on a schedule
"""
from __future__ import annotations

import argparse
import logging
import re
import time
from pathlib import Path

from . import db
from .alerts import export_csv, format_summary, send_webhook
from .changes import detect_changes, looks_broken
from .config import Settings, load_settings
from .fetchers import FetchError, Fetcher, make_fetcher
from .parser import Item, ParseError, parse_listing

log = logging.getLogger("monitor")


def crawl(fetcher: Fetcher, start_url: str, max_pages: int) -> tuple[list[Item], int]:
    """Follow listing pages from start_url. Returns the items and the number of pages read."""
    items: dict[str, Item] = {}
    url: str | None = start_url
    pages = 0
    seen: set[str] = set()
    while url and pages < max_pages and url not in seen:
        seen.add(url)
        html = fetcher.fetch(url)
        page_items, url = parse_listing(html, url)
        pages += 1
        for it in page_items:
            items[it.sku] = it
        log.info("page %d: %d items", pages, len(page_items))
    return list(items.values()), pages


def run_once(settings: Settings, fetcher: Fetcher, export_dir: Path | None = None) -> dict:
    conn = db.connect(settings.database_url)
    try:
        db.init_schema(conn)
        run_id = db.start_run(conn, settings.store_url)
        try:
            items, pages = crawl(fetcher, settings.store_url + "/", settings.max_pages)
        except (FetchError, ParseError) as exc:
            db.finish_run(conn, run_id, 0, 0, "failed", str(exc))
            msg = f"Monitoring run {run_id} failed at {settings.store_url}: {exc}"
            log.error(msg)
            if settings.alert_webhook_url:
                send_webhook(settings.alert_webhook_url, msg)
            return {"run_id": run_id, "status": "failed", "error": str(exc)}

        prev = db.previous_run(conn, run_id, settings.store_url)
        db.save_items(conn, run_id, items)

        if looks_broken(prev["items_found"] if prev else None, len(items)):
            note = (f"found {len(items)} items, previous run found {prev['items_found'] if prev else 0}; "
                    "the page layout may have changed or requests were blocked")
            db.finish_run(conn, run_id, pages, len(items), "warning", note)
            log.warning(note)
            if settings.alert_webhook_url:
                send_webhook(settings.alert_webhook_url, f"Check the monitor: {note}")
            return {"run_id": run_id, "status": "warning", "items": len(items), "note": note}

        previous = db.snapshot_map(conn, prev["id"]) if prev else {}
        changes = detect_changes(previous, items, settings.min_price_change_pct)
        db.save_changes(conn, run_id, changes)
        db.finish_run(conn, run_id, pages, len(items), "ok")

        summary = format_summary(changes, settings.store_url)
        log.info(summary)
        if changes and settings.alert_webhook_url:
            send_webhook(settings.alert_webhook_url, summary)
        if export_dir:
            export_csv(changes, export_dir / f"changes_run_{run_id}.csv")
        return {"run_id": run_id, "status": "ok", "pages": pages, "items": len(items),
                "changes": len(changes), "summary": summary}
    finally:
        conn.close()


def _parse_interval(text: str) -> int:
    m = re.fullmatch(r"(\d+)([smhd])", text)
    if not m:
        raise argparse.ArgumentTypeError("use a number and s, m, h or d, for example 24h")
    return int(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the price monitor")
    parser.add_argument("--fetcher", choices=["playwright", "http"], help="overrides FETCHER")
    parser.add_argument("--export-dir", type=Path, help="write each run's changes to a CSV here")
    parser.add_argument("--every", type=_parse_interval, help="repeat on a schedule, for example 24h")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = load_settings()
    fetcher = make_fetcher(args.fetcher or settings.fetcher, settings.request_delay_s)
    try:
        while True:
            result = run_once(settings, fetcher, args.export_dir)
            log.info("run finished: %s", {k: v for k, v in result.items() if k != "summary"})
            if not args.every:
                break
            time.sleep(args.every)
    finally:
        fetcher.close()


if __name__ == "__main__":
    main()
