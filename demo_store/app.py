"""A small, fictional online store used as a safe scraping target for the demo.

Every product, price and stock level here is synthetic. Prices move from one
"store day" to the next so the monitor has real changes to detect. Set the day
with the STORE_DAY environment variable (default 1).

Run:  uvicorn demo_store.app:app --port 8001
"""
from __future__ import annotations

import os
import random
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse

STORE_NAME = "Northwind Home Goods (demo store)"
PAGE_SIZE = 12

_CATALOGUE = [
    ("Kitchen", ["Steel water bottle", "Ceramic mug", "Chef knife", "Cutting board", "Spice rack",
                 "Glass jar set", "Cast iron pan", "Tea kettle", "Measuring cups", "Salad bowl",
                 "Coffee grinder", "Dish rack", "Oven mitts", "Bread box", "Olive oil cruet", "Pepper mill"]),
    ("Living", ["Desk lamp", "Throw blanket", "Wall clock", "Plant pot", "Photo frame", "Floor cushion",
                "Bookend pair", "Scented candle", "Table runner", "Door mat", "Wool rug", "Curtain set",
                "Side table", "Mirror", "Vase", "Coasters"]),
    ("Fitness", ["Yoga mat", "Resistance bands", "Foam roller", "Jump rope", "Dumbbell set", "Gym towel",
                 "Water flask", "Kettlebell", "Ab wheel", "Grip trainer", "Balance ball", "Ankle weights",
                 "Exercise bench", "Pull-up bar", "Massage ball", "Step platform"]),
]


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    category: str
    price: Decimal
    in_stock: bool


def _money(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def build_catalogue(day: int) -> list[Product]:
    """Deterministic catalogue for a given store day.

    Base prices never change. On each day about one product in five gets a new
    price (between -20% and +15%) and a few products go in or out of stock.
    """
    products: list[Product] = []
    n = 0
    for category, names in _CATALOGUE:
        for name in names:
            n += 1
            sku = f"NW-{n:04d}"
            base = random.Random(f"base-{sku}").uniform(4, 120)
            factor = 1.0
            in_stock = True
            for d in range(2, day + 1):
                rng = random.Random(f"{sku}-day-{d}")
                if rng.random() < 0.2:
                    factor = rng.uniform(0.8, 1.15)
                if rng.random() < 0.08:
                    in_stock = not in_stock
            products.append(Product(sku, name, category, _money(base * factor), in_stock))
    return products


def current_day() -> int:
    return max(1, int(os.environ.get("STORE_DAY", "1")))


def _page(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title} | {STORE_NAME}</title></head>
<body><header><h1>{STORE_NAME}</h1><p class="notice">Demo store. All products and prices are synthetic.</p></header>
<main>{body}</main></body></html>"""


def render_listing(products: list[Product], page: int) -> str:
    pages = max(1, -(-len(products) // PAGE_SIZE))
    if page < 1 or page > pages:
        raise HTTPException(status_code=404)
    chunk = products[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
    items = "\n".join(
        f"""<article class="product" data-sku="{p.sku}">
  <h3><a href="/product/{p.sku}">{p.name}</a></h3>
  <p class="category">{p.category}</p>
  <p class="price">${p.price:,}</p>
  <p class="stock {'in-stock' if p.in_stock else 'out-of-stock'}">{'In stock' if p.in_stock else 'Out of stock'}</p>
</article>"""
        for p in chunk
    )
    nav = f'<a class="next" href="/catalogue/page-{page + 1}.html">next</a>' if page < pages else ""
    return _page(f"Catalogue page {page}", f'<section class="products">{items}</section><nav>{nav}</nav>')


app = FastAPI(title=STORE_NAME)


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    return render_listing(build_catalogue(current_day()), 1)


@app.get("/catalogue/page-{page}.html", response_class=HTMLResponse)
def catalogue(page: int) -> str:
    return render_listing(build_catalogue(current_day()), page)


@app.get("/product/{sku}", response_class=HTMLResponse)
def product(sku: str) -> str:
    for p in build_catalogue(current_day()):
        if p.sku == sku:
            return _page(p.name, f'<article class="product-detail" data-sku="{p.sku}"><h2>{p.name}</h2>'
                                 f'<p class="price">${p.price:,}</p></article>')
    raise HTTPException(status_code=404)


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots() -> str:
    return "User-agent: *\nAllow: /\nCrawl-delay: 1\n"
