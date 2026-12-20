# Architecture

## One monitoring run

```mermaid
sequenceDiagram
    participant R as run.py
    participant F as Fetcher
    participant S as Store
    participant DB as PostgreSQL
    participant A as Alerts
    R->>DB: start run (status running)
    loop each listing page, until no "next" link or MAX_PAGES
        R->>F: get(url)
        F->>S: request (delay first, retry with backoff on errors, 429 and 5xx)
        S-->>F: HTML
        F-->>R: HTML
        R->>R: parse cards with SELECTORS
    end
    R->>DB: last run with status ok for this store
    R->>DB: save products and this run's snapshots
    alt item count fell by more than half
        R->>DB: finish run as warning, with a note
        R->>A: "check the monitor" alert
    else normal
        R->>R: compare with the last good run
        R->>DB: save changes, finish run as ok
        R->>A: summary to webhook, changes to CSV
    end
```

If a page cannot be fetched after the retries, or a product card has no name or price, the run is finished as `failed` with the error, and an alert goes out. Nothing from a failed run is used for comparison.

## Database

| Table | One row per | Key columns |
|---|---|---|
| `runs` | monitoring run | `status` (running, ok, warning, failed), `pages_fetched`, `items_found`, `note` |
| `products` | product ever seen | `sku`, `name`, `category`, `url`, `first_seen`, `last_seen` |
| `snapshots` | product per run | `run_id`, `sku`, `price`, `in_stock` (primary key run_id + sku) |
| `changes` | detected change | `run_id`, `sku`, `kind`, `old_price`, `new_price`, `pct_change` |

Keeping a full snapshot per run, not only the changes, means the history can be re-analysed later with different thresholds, and a bad run can be ignored without losing data.

## Decisions

- **Compare only with the last `ok` run.** A run that found far fewer products is marked `warning` and skipped as a baseline. Otherwise the next full run would report every missing product as "new". A test covers this (`test_partial_crawl_is_flagged_and_not_used_as_baseline`).
- **Fail loudly on layout changes.** The parser raises an error when a card is missing its name or price, rather than skipping it, so a site redesign shows up as a failed run and an alert, not as silently missing data.
- **Selectors in one dictionary.** Adapting to a new site, or to a redesign, is a change in one place in `monitor/parser.py`.
- **Polite by default.** One second between requests, a page limit, backoff on errors and on HTTP 429, and a clear user agent. The demo store's robots.txt asks for a 1-second crawl delay.
- **Decimal prices.** Prices are parsed into `Decimal`, so formatting like `$1,299.00` and rounding never cause false changes.
- **Price threshold.** `MIN_PRICE_CHANGE_PCT` (default 1%) stops tiny moves from creating alerts. Stock changes and new products are always reported.

## What would change for production

- Run on a scheduler such as cron, a systemd timer or Celery beat, instead of the `--every` loop.
- Add proxies or an official API where the site allows it, and per-site rate limits.
- Add authentication to the API, and keep secrets such as the webhook URL in a secret store.
- Add per-site parsers when monitoring several stores, sharing the same storage and change detection.
