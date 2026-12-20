from decimal import Decimal

import pytest

from demo_store.app import build_catalogue, render_listing
from monitor.parser import ParseError, parse_listing, parse_price


@pytest.mark.parametrize("text,expected", [
    ("$24.99", "24.99"), ("$1,299.00", "1299.00"), (" Price: $7 ", "7"), ("₹ 1,499.50", "1499.50"),
])
def test_parse_price(text, expected):
    assert parse_price(text) == Decimal(expected)


def test_parse_price_rejects_text_without_number():
    with pytest.raises(ParseError):
        parse_price("Call for price")


def test_parse_listing_reads_every_card_and_next_link():
    html = render_listing(build_catalogue(1), 1)
    items, nxt = parse_listing(html, "http://store.test/")
    assert len(items) == 12
    assert nxt == "http://store.test/catalogue/page-2.html"
    first = items[0]
    assert first.sku == "NW-0001"
    assert first.url == "http://store.test/product/NW-0001"
    assert first.price > 0


def test_last_page_has_no_next_link():
    html = render_listing(build_catalogue(1), 4)
    _, nxt = parse_listing(html, "http://store.test/catalogue/page-4.html")
    assert nxt is None


def test_layout_change_is_reported_not_silently_skipped():
    html = '<article class="product" data-sku="X1"><h3><a href="/p/X1">Lamp</a></h3></article>'
    with pytest.raises(ParseError):
        parse_listing(html, "http://store.test/")
