"""Crawls the demo store twice (two store days), stores both runs and checks the API."""

from fastapi.testclient import TestClient

from monitor.config import load_settings
from monitor.fetchers import HttpFetcher
from monitor.run import run_once


def test_two_runs_detect_changes_and_api_serves_them(store_url, database_url, monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("STORE_URL", store_url)
    settings = load_settings()
    fetcher = HttpFetcher(delay_s=0, backoff_s=0)
    try:
        monkeypatch.setenv("STORE_DAY", "1")
        first = run_once(settings, fetcher, tmp_path)
        monkeypatch.setenv("STORE_DAY", "2")
        second = run_once(settings, fetcher, tmp_path)
    finally:
        fetcher.close()

    assert first["status"] == "ok" and first["items"] == 48 and first["pages"] == 4
    assert first["changes"] == 0
    assert second["status"] == "ok" and second["changes"] > 0
    assert (tmp_path / f"changes_run_{second['run_id']}.csv").exists()

    from monitor.api import app

    client = TestClient(app)
    assert client.get("/health").json()["last_run"]["id"] == second["run_id"]
    assert len(client.get("/products").json()) == 48
    changes = client.get("/changes").json()
    assert len(changes) == second["changes"]
    sku = changes[0]["sku"]
    assert len(client.get(f"/products/{sku}/history").json()["history"]) == 2
    assert "Price monitor" in client.get("/").text


def test_partial_crawl_is_flagged_and_not_used_as_baseline(store_url, database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("STORE_URL", store_url)
    monkeypatch.setenv("STORE_DAY", "1")
    fetcher = HttpFetcher(delay_s=0, backoff_s=0)

    full = run_once(load_settings(), fetcher)
    assert full["status"] == "ok" and full["items"] == 48

    # Only the first listing page: a quarter of the products, as if the crawl broke.
    monkeypatch.setenv("MAX_PAGES", "1")
    partial = run_once(load_settings(), fetcher)
    assert partial["status"] == "warning"

    # The next full run is compared with the last good run, so no product shows up as "new".
    monkeypatch.delenv("MAX_PAGES")
    again = run_once(load_settings(), fetcher)
    assert again["status"] == "ok"
    assert again["changes"] == 0
