"""Compares two runs and lists what changed."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class Change:
    sku: str
    name: str
    kind: str  # price_drop | price_rise | out_of_stock | back_in_stock | new_product
    old_price: Decimal | None
    new_price: Decimal | None
    pct_change: Decimal | None


def _pct(old: Decimal, new: Decimal) -> Decimal:
    return ((new - old) / old * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def detect_changes(previous: dict[str, tuple[Decimal, bool]], items, min_pct: float = 1.0) -> list[Change]:
    """Return price and stock changes between the previous run and the current items.

    Price moves smaller than ``min_pct`` percent are ignored to avoid noise.
    On the very first run (no previous data) nothing is reported.
    """
    if not previous:
        return []
    changes: list[Change] = []
    threshold = Decimal(str(min_pct))
    for it in items:
        if it.sku not in previous:
            changes.append(Change(it.sku, it.name, "new_product", None, it.price, None))
            continue
        old_price, old_stock = previous[it.sku]
        if old_price != it.price and old_price > 0:
            pct = _pct(old_price, it.price)
            if abs(pct) >= threshold:
                kind = "price_drop" if it.price < old_price else "price_rise"
                changes.append(Change(it.sku, it.name, kind, old_price, it.price, pct))
        if old_stock and not it.in_stock:
            changes.append(Change(it.sku, it.name, "out_of_stock", old_price, it.price, None))
        elif not old_stock and it.in_stock:
            changes.append(Change(it.sku, it.name, "back_in_stock", old_price, it.price, None))
    return changes


def looks_broken(previous_count: int | None, current_count: int, max_drop: float = 0.5) -> bool:
    """True when this run found far fewer items than the last one.

    A sudden drop usually means the site layout changed or requests were
    blocked, so the run is flagged instead of reporting mass "removals".
    """
    if not previous_count:
        return current_count == 0
    return current_count < previous_count * (1 - max_drop)
