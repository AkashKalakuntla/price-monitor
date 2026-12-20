from decimal import Decimal

from monitor.changes import detect_changes, looks_broken
from monitor.parser import Item


def item(sku, price, in_stock=True):
    return Item(sku, f"Product {sku}", None, f"http://store.test/{sku}", Decimal(price), in_stock)


def test_first_run_reports_nothing():
    assert detect_changes({}, [item("A", "10.00")]) == []


def test_price_drop_and_rise():
    prev = {"A": (Decimal("10.00"), True), "B": (Decimal("20.00"), True)}
    changes = {c.sku: c for c in detect_changes(prev, [item("A", "8.00"), item("B", "23.00")])}
    assert changes["A"].kind == "price_drop" and changes["A"].pct_change == Decimal("-20.00")
    assert changes["B"].kind == "price_rise" and changes["B"].pct_change == Decimal("15.00")


def test_small_moves_below_threshold_are_ignored():
    prev = {"A": (Decimal("100.00"), True)}
    assert detect_changes(prev, [item("A", "100.50")], min_pct=1.0) == []


def test_stock_changes_and_new_products():
    prev = {"A": (Decimal("10.00"), True), "B": (Decimal("10.00"), False)}
    kinds = {(c.sku, c.kind) for c in detect_changes(prev, [item("A", "10.00", False), item("B", "10.00"), item("C", "5.00")])}
    assert kinds == {("A", "out_of_stock"), ("B", "back_in_stock"), ("C", "new_product")}


def test_sudden_drop_in_items_is_flagged():
    assert looks_broken(48, 10)
    assert not looks_broken(48, 46)
    assert looks_broken(None, 0)
