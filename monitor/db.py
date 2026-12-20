"""PostgreSQL storage: products, one snapshot per product per run, detected changes."""
from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

import psycopg
from psycopg.rows import dict_row

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id            BIGSERIAL PRIMARY KEY,
    started_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ,
    store_url     TEXT NOT NULL,
    pages_fetched INT NOT NULL DEFAULT 0,
    items_found   INT NOT NULL DEFAULT 0,
    status        TEXT NOT NULL DEFAULT 'running',   -- running | ok | warning | failed
    note          TEXT
);

CREATE TABLE IF NOT EXISTS products (
    sku        TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    category   TEXT,
    url        TEXT NOT NULL,
    first_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS snapshots (
    run_id   BIGINT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    sku      TEXT   NOT NULL REFERENCES products(sku),
    price    NUMERIC(12, 2) NOT NULL,
    in_stock BOOLEAN NOT NULL,
    PRIMARY KEY (run_id, sku)
);
CREATE INDEX IF NOT EXISTS snapshots_sku_idx ON snapshots (sku, run_id DESC);

CREATE TABLE IF NOT EXISTS changes (
    id         BIGSERIAL PRIMARY KEY,
    run_id     BIGINT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    sku        TEXT   NOT NULL REFERENCES products(sku),
    kind       TEXT   NOT NULL,      -- price_drop | price_rise | out_of_stock | back_in_stock | new_product
    old_price  NUMERIC(12, 2),
    new_price  NUMERIC(12, 2),
    pct_change NUMERIC(7, 2),
    detected_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS changes_run_idx ON changes (run_id DESC);
"""


def connect(dsn: str) -> psycopg.Connection:
    return psycopg.connect(dsn, row_factory=dict_row)


def init_schema(conn: psycopg.Connection) -> None:
    with conn.transaction():
        conn.execute(SCHEMA)


def start_run(conn: psycopg.Connection, store_url: str) -> int:
    row = conn.execute("INSERT INTO runs (store_url) VALUES (%s) RETURNING id", (store_url,)).fetchone()
    conn.commit()
    return row["id"]


def finish_run(conn: psycopg.Connection, run_id: int, pages: int, items: int, status: str,
               note: str | None = None) -> None:
    conn.execute(
        "UPDATE runs SET finished_at = now(), pages_fetched = %s, items_found = %s, status = %s, note = %s "
        "WHERE id = %s",
        (pages, items, status, note, run_id),
    )
    conn.commit()


def previous_run(conn: psycopg.Connection, run_id: int, store_url: str) -> dict | None:
    return conn.execute(
        "SELECT * FROM runs WHERE id < %s AND store_url = %s AND status = 'ok' "
        "ORDER BY id DESC LIMIT 1",
        (run_id, store_url),
    ).fetchone()


def snapshot_map(conn: psycopg.Connection, run_id: int) -> dict[str, tuple[Decimal, bool]]:
    rows = conn.execute("SELECT sku, price, in_stock FROM snapshots WHERE run_id = %s", (run_id,))
    return {r["sku"]: (r["price"], r["in_stock"]) for r in rows}


def save_items(conn: psycopg.Connection, run_id: int, items: Iterable) -> None:
    with conn.transaction():
        for it in items:
            conn.execute(
                "INSERT INTO products (sku, name, category, url) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (sku) DO UPDATE SET name = EXCLUDED.name, category = EXCLUDED.category, "
                "url = EXCLUDED.url, last_seen = now()",
                (it.sku, it.name, it.category, it.url),
            )
            conn.execute(
                "INSERT INTO snapshots (run_id, sku, price, in_stock) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (run_id, sku) DO NOTHING",
                (run_id, it.sku, it.price, it.in_stock),
            )


def save_changes(conn: psycopg.Connection, run_id: int, changes: Iterable) -> None:
    with conn.transaction():
        for c in changes:
            conn.execute(
                "INSERT INTO changes (run_id, sku, kind, old_price, new_price, pct_change) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (run_id, c.sku, c.kind, c.old_price, c.new_price, c.pct_change),
            )
