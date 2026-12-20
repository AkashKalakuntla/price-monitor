"""Turns changes into a readable summary and sends it to a webhook (Slack-compatible)."""
from __future__ import annotations

import csv
import logging
from pathlib import Path

import httpx

from .changes import Change

log = logging.getLogger(__name__)

_LABELS = {
    "price_drop": "Price drop",
    "price_rise": "Price rise",
    "out_of_stock": "Out of stock",
    "back_in_stock": "Back in stock",
    "new_product": "New product",
}


def format_summary(changes: list[Change], store_url: str) -> str:
    if not changes:
        return f"No changes at {store_url}."
    lines = [f"{len(changes)} change(s) at {store_url}:"]
    for c in sorted(changes, key=lambda c: (c.kind, c.sku)):
        if c.kind in ("price_drop", "price_rise"):
            lines.append(f"- {_LABELS[c.kind]}: {c.name} ({c.sku}) ${c.old_price} -> ${c.new_price} ({c.pct_change:+}%)")
        else:
            lines.append(f"- {_LABELS[c.kind]}: {c.name} ({c.sku}) at ${c.new_price}")
    return "\n".join(lines)


def send_webhook(url: str, text: str) -> bool:
    try:
        resp = httpx.post(url, json={"text": text}, timeout=10)
        resp.raise_for_status()
        return True
    except httpx.HTTPError as exc:
        log.error("alert webhook failed: %s", exc)
        return False


def export_csv(changes: list[Change], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sku", "name", "change", "old_price", "new_price", "pct_change"])
        for c in changes:
            w.writerow([c.sku, c.name, c.kind, c.old_price or "", c.new_price or "", c.pct_change or ""])
