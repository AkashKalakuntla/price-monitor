# Price Monitor

A small, complete price monitoring system: it crawls an online store on a schedule, keeps every price in PostgreSQL, finds what changed since the last run, sends alerts, and serves the history through a FastAPI API and a simple dashboard.

It runs against a **bundled demo store with synthetic products**, so you can try the whole thing on your own machine without scraping anyone's site.

![Price changes of the 4 most-changed products](sample_output/price_history.png)

## The business problem

Shops and brands want to know when a competitor or reseller changes a price or runs out of stock, without someone checking pages by hand every day. They usually need:

- every product on the site, not just a few pages
- a price history they can query and export
- an alert only when something actually changed
- a warning when the scraper itself breaks, so they don't act on bad data

This project shows one way to do all four.

## What it does

- **Crawls every listing page** by following the "next" link, with a delay between requests, retries with backoff on errors and on HTTP 429/5xx, and a page limit.
- **Two fetchers:** Playwright (headless Chromium, for sites that render with JavaScript) and plain HTTP with httpx (faster, for static pages). Pick one with `FETCHER` or `--fetcher`.
- **Parses with selectors kept in one place** (`monitor/parser.py`). If a product card has no name or price, the run stops with a parse error instead of saving bad rows, because that usually means the site's layout changed.
- **Stores every run** in PostgreSQL: runs, products, a price snapshot per product per run, and the detected changes.
- **Detects changes** against the last good run: price drops, price rises (above a threshold you set), out of stock, back in stock, and new products.
- **Health check on each run:** if the number of products found falls by more than half compared with the last run, the run is marked `warning` and is not used as the baseline for the next comparison.
- **Alerts** through any Slack-compatible incoming webhook, plus a CSV of each run's changes.
- **API and dashboard** (FastAPI): latest prices, search, stock filter, history per product, recent changes and run log.

## Architecture

```mermaid
flowchart LR
    S[Store website] -->|Playwright or httpx| F[Fetcher<br/>delay, retries, backoff]
    F --> P[Parser<br/>selectors in one place]
    P --> D[Change detection<br/>vs last good run]
    P --> DB[(PostgreSQL<br/>runs, products,<br/>snapshots, changes)]
    D --> DB
    D --> A[Alerts<br/>webhook + CSV]
    DB --> API[FastAPI<br/>JSON API + dashboard]
```

More detail, including the database tables and how failures are handled, is in [docs/architecture.md](docs/architecture.md).

## Project layout

```
demo_store/app.py     the synthetic store (48 products, prices change by "store day")
monitor/fetchers.py   Playwright and httpx fetchers with delay, retries and backoff
monitor/parser.py     selectors and parsing of listing pages
monitor/changes.py    change detection and the "looks broken" check
monitor/db.py         schema and queries (psycopg 3)
monitor/alerts.py     webhook message and CSV export
monitor/run.py        one monitoring run, and the CLI (with a simple scheduler)
monitor/api.py        FastAPI endpoints and the dashboard
scripts/demo.sh       simulates a week of daily runs against the demo store
scripts/plot_history.py  draws the price chart above
tests/                unit tests and an end-to-end test
sample_output/        output from a 7-day demo run
```

## Run it

You need Python 3.11+ and PostgreSQL. If you have Docker, `docker compose up -d` starts a PostgreSQL on port 5432 that matches the default settings. If something else already uses 5432 on your machine, set `PG_PORT=5433` in `.env` and change the port in `DATABASE_URL` to match.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium   # only needed for the Playwright fetcher

cp .env.example .env               # then edit if your database differs
set -a && source .env && set +a
```

Start the demo store in one terminal:

```bash
STORE_DAY=1 uvicorn demo_store.app:app --port 8001
```

Run the monitor in another:

```bash
python -m monitor.run                      # one run with the Playwright fetcher
python -m monitor.run --fetcher http       # one run over plain HTTP
python -m monitor.run --every 24h          # keep running once a day
```

Restart the store with `STORE_DAY=2` and run the monitor again to see changes being detected. `scripts/demo.sh` does this for 7 days in a row (`bash scripts/demo.sh`).

Start the API and open http://localhost:8000 for the dashboard, or http://localhost:8000/docs for the API docs:

```bash
uvicorn monitor.api:app --port 8000
```

### API

| Endpoint | What it returns |
|---|---|
| `GET /health` | status and the last run |
| `GET /runs` | the run log |
| `GET /products?search=&in_stock=&limit=` | latest price and stock per product |
| `GET /products/{sku}/history` | every price and stock reading for one product |
| `GET /changes?kind=&limit=` | recent changes, newest first |

Example responses are in `sample_output/api_*.json`.

## Tests

```bash
docker compose exec db createdb -U postgres pricemon_test   # once, if you use the Docker database
export PRICEMON_TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/pricemon_test
pytest -q
```

The unit tests cover price parsing, listing parsing (including a changed layout), change detection and the "looks broken" check. The end-to-end test starts the demo store, runs the monitor on two store days over HTTP, and checks the API. The database tests are skipped if `PRICEMON_TEST_DATABASE_URL` is not set.

## Sample output

From `bash scripts/demo.sh` (7 daily runs, HTTP fetcher, 48 products each run):

| Run | Changes found |
|---|---|
| 1 | 0 (first run, nothing to compare) |
| 2 | 14 |
| 3 | 21 |
| 4 | 11 |
| 5 | 7 |
| 6 | 16 |
| 7 | 10 |

Each run's changes are in `sample_output/changes_run_N.csv`. The rendered dashboard is `sample_output/dashboard.html`.

## Pointing it at a real store

1. Check that you are allowed to collect the data: read the site's terms and robots.txt, and prefer an official API or feed if there is one.
2. Change `SELECTORS` in `monitor/parser.py` to match the site's product cards, price, stock label and next-page link.
3. Set `STORE_URL`, keep `REQUEST_DELAY_S` at 1 second or more, and set `MAX_PAGES`.
4. Run once by hand and check the CSV before scheduling it.

## Notes and limits

- The store and all its products and prices are synthetic. No real site is scraped by this project.
- The scheduler in `--every` is a simple loop, enough for one machine. For production you would use cron, a systemd timer, or a task queue such as Celery beat.
- Prices are compared as decimals, so currency formatting (commas, symbols) does not cause false changes.
- The test suite exercises the HTTP fetcher. The Playwright fetcher uses the same parser and retry logic; run it once with `python -m monitor.run` after `python -m playwright install chromium` to check it on your machine.
