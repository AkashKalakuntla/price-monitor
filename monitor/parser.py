"""Turns store HTML into product records.

Selectors live in one place (SELECTORS) so adapting the monitor to another
store means changing this module only.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import urljoin

from bs4 import BeautifulSoup

SELECTORS = {
    "item": "article.product",
    "name": "h3 a",
    "category": ".category",
    "price": ".price",
    "stock": ".stock",
    "next_page": "a.next",
}

_PRICE_RE = re.compile(r"(\d[\d,]*\.?\d*)")


@dataclass(frozen=True)
class Item:
    sku: str
    name: str
    category: str | None
    url: str
    price: Decimal
    in_stock: bool


class ParseError(ValueError):
    pass


def parse_price(text: str) -> Decimal:
    match = _PRICE_RE.search(text.replace("\u00a0", " "))
    if not match:
        raise ParseError(f"no price in {text!r}")
    try:
        return Decimal(match.group(1).replace(",", ""))
    except InvalidOperation as exc:
        raise ParseError(f"bad price {text!r}") from exc


def parse_listing(html: str, page_url: str) -> tuple[list[Item], str | None]:
    """Return the items on a listing page and the URL of the next page, if any."""
    soup = BeautifulSoup(html, "lxml")
    items: list[Item] = []
    for node in soup.select(SELECTORS["item"]):
        link = node.select_one(SELECTORS["name"])
        price = node.select_one(SELECTORS["price"])
        if link is None or price is None:
            raise ParseError("product card is missing a name or price; the page layout may have changed")
        stock = node.select_one(SELECTORS["stock"])
        category = node.select_one(SELECTORS["category"])
        sku = node.get("data-sku") or link["href"].rstrip("/").rsplit("/", 1)[-1]
        items.append(Item(
            sku=sku,
            name=link.get_text(strip=True),
            category=category.get_text(strip=True) if category else None,
            url=urljoin(page_url, link["href"]),
            price=parse_price(price.get_text()),
            in_stock=bool(stock and "out-of-stock" not in (stock.get("class") or [])),
        ))
    nxt = soup.select_one(SELECTORS["next_page"])
    return items, (urljoin(page_url, nxt["href"]) if nxt else None)
