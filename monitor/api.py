"""Read-only API and a small dashboard over the monitoring data.

    uvicorn monitor.api:app --port 8000
"""
from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from jinja2 import Environment

from . import db
from .config import load_settings

app = FastAPI(title="Price Monitor API", version="1.0")


def get_conn() -> Iterator:
    conn = db.connect(load_settings().database_url)
    try:
        yield conn
    finally:
        conn.close()


@app.get("/health")
def health(conn=Depends(get_conn)) -> dict:
    last = conn.execute("SELECT id, status, finished_at, items_found FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    return {"status": "ok", "last_run": last}


@app.get("/runs")
def runs(limit: int = Query(20, le=200), conn=Depends(get_conn)) -> list[dict]:
    return conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT %s", (limit,)).fetchall()


LATEST_SQL = """
SELECT p.sku, p.name, p.category, p.url, s.price, s.in_stock, s.run_id
FROM products p
JOIN LATERAL (SELECT price, in_stock, run_id FROM snapshots WHERE sku = p.sku ORDER BY run_id DESC LIMIT 1) s ON true
"""


@app.get("/products")
def products(search: str | None = None, in_stock: bool | None = None,
             limit: int = Query(100, le=1000), conn=Depends(get_conn)) -> list[dict]:
    sql, params = LATEST_SQL + " WHERE true", []
    if search:
        sql += " AND p.name ILIKE %s"
        params.append(f"%{search}%")
    if in_stock is not None:
        sql += " AND s.in_stock = %s"
        params.append(in_stock)
    sql += " ORDER BY p.sku LIMIT %s"
    params.append(limit)
    return conn.execute(sql, params).fetchall()


@app.get("/products/{sku}/history")
def history(sku: str, conn=Depends(get_conn)) -> dict:
    product = conn.execute("SELECT * FROM products WHERE sku = %s", (sku,)).fetchone()
    if not product:
        raise HTTPException(status_code=404, detail="unknown sku")
    points = conn.execute(
        "SELECT r.id AS run_id, r.started_at, s.price, s.in_stock FROM snapshots s "
        "JOIN runs r ON r.id = s.run_id WHERE s.sku = %s ORDER BY r.id",
        (sku,),
    ).fetchall()
    return {"product": product, "history": points}


@app.get("/changes")
def changes(kind: str | None = None, limit: int = Query(100, le=1000), conn=Depends(get_conn)) -> list[dict]:
    sql = ("SELECT c.*, p.name FROM changes c JOIN products p ON p.sku = c.sku "
           + ("WHERE c.kind = %s " if kind else "") + "ORDER BY c.id DESC LIMIT %s")
    params = ([kind] if kind else []) + [limit]
    return conn.execute(sql, params).fetchall()


_TEMPLATE = Environment(autoescape=True).from_string("""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Price monitor</title>
<style>
 body{font-family:system-ui,sans-serif;margin:2rem;color:#1e293b}
 table{border-collapse:collapse;width:100%;margin:1rem 0 2rem}
 th,td{text-align:left;padding:.4rem .6rem;border-bottom:1px solid #e2e8f0}
 .price_drop{color:#15803d}.price_rise{color:#b91c1c}.out_of_stock{color:#b45309}
 .muted{color:#64748b}
</style></head><body>
<h1>Price monitor</h1>
<p class="muted">Last run: {% if run %}#{{ run.id }} ({{ run.status }}), {{ run.items_found }} products,
 {{ run.finished_at }}{% else %}none yet{% endif %}</p>
<h2>Latest changes</h2>
<table><tr><th>Product</th><th>Change</th><th>Old</th><th>New</th><th>%</th></tr>
{% for c in changes %}<tr><td>{{ c.name }} <span class="muted">{{ c.sku }}</span></td>
<td class="{{ c.kind }}">{{ c.kind.replace('_', ' ') }}</td><td>{{ c.old_price or '' }}</td>
<td>{{ c.new_price or '' }}</td><td>{{ c.pct_change or '' }}</td></tr>
{% else %}<tr><td colspan="5" class="muted">No changes yet. Run the monitor twice to see some.</td></tr>{% endfor %}
</table>
<h2>Products</h2>
<table><tr><th>SKU</th><th>Name</th><th>Category</th><th>Price</th><th>Stock</th></tr>
{% for p in products %}<tr><td>{{ p.sku }}</td><td>{{ p.name }}</td><td>{{ p.category or '' }}</td>
<td>${{ p.price }}</td><td>{{ 'In stock' if p.in_stock else 'Out of stock' }}</td></tr>{% endfor %}
</table></body></html>""")


@app.get("/", response_class=HTMLResponse)
def dashboard(conn=Depends(get_conn)) -> str:
    run = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    latest_changes = conn.execute(
        "SELECT c.*, p.name FROM changes c JOIN products p ON p.sku = c.sku ORDER BY c.id DESC LIMIT 25"
    ).fetchall()
    prods = conn.execute(LATEST_SQL + " ORDER BY p.sku LIMIT 200").fetchall()
    return _TEMPLATE.render(run=run, changes=latest_changes, products=prods)
