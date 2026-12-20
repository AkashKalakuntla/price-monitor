"""Page fetchers.

PlaywrightFetcher renders pages in headless Chromium, which real stores often
need because prices are filled in by JavaScript. HttpFetcher is a lighter
option for plain HTML pages. Both retry with exponential backoff and wait
between requests so the target site is not overloaded.
"""
from __future__ import annotations

import logging
import time
from typing import Protocol

import httpx

log = logging.getLogger(__name__)

USER_AGENT = "price-monitor-demo/1.0"
RETRY_STATUSES = {429, 500, 502, 503, 504}


class FetchError(RuntimeError):
    pass


class Fetcher(Protocol):
    def fetch(self, url: str) -> str: ...
    def close(self) -> None: ...


class _Polite:
    """Shared delay and retry logic."""

    def __init__(self, delay_s: float = 1.0, retries: int = 3, backoff_s: float = 1.0) -> None:
        self.delay_s = delay_s
        self.retries = retries
        self.backoff_s = backoff_s
        self._last = 0.0

    def _wait_turn(self) -> None:
        gap = time.monotonic() - self._last
        if gap < self.delay_s:
            time.sleep(self.delay_s - gap)
        self._last = time.monotonic()

    def _retry(self, url: str, attempt_fn) -> str:
        last_error: Exception | None = None
        for attempt in range(1, self.retries + 1):
            self._wait_turn()
            try:
                return attempt_fn()
            except FetchError as exc:
                last_error = exc
                wait = self.backoff_s * 2 ** (attempt - 1)
                log.warning("fetch failed (%s), attempt %d/%d, retrying in %.1fs: %s",
                            url, attempt, self.retries, wait, exc)
                time.sleep(wait)
        raise FetchError(f"giving up on {url}: {last_error}")


class HttpFetcher(_Polite):
    def __init__(self, delay_s: float = 1.0, retries: int = 3, backoff_s: float = 1.0,
                 client: httpx.Client | None = None) -> None:
        super().__init__(delay_s, retries, backoff_s)
        self.client = client or httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=20,
                                             follow_redirects=True)

    def fetch(self, url: str) -> str:
        def attempt() -> str:
            try:
                resp = self.client.get(url)
            except httpx.HTTPError as exc:
                raise FetchError(str(exc)) from exc
            if resp.status_code in RETRY_STATUSES:
                raise FetchError(f"HTTP {resp.status_code}")
            resp.raise_for_status()
            return resp.text

        return self._retry(url, attempt)

    def close(self) -> None:
        self.client.close()


class PlaywrightFetcher(_Polite):
    def __init__(self, delay_s: float = 1.0, retries: int = 3, backoff_s: float = 1.0,
                 wait_for_selector: str | None = "article.product, article.product-detail") -> None:
        super().__init__(delay_s, retries, backoff_s)
        from playwright.sync_api import sync_playwright  # imported here so HttpFetcher works without it

        self.wait_for_selector = wait_for_selector
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        self._context = self._browser.new_context(user_agent=USER_AGENT)
        self._page = self._context.new_page()

    def fetch(self, url: str) -> str:
        from playwright.sync_api import Error as PlaywrightError

        def attempt() -> str:
            try:
                resp = self._page.goto(url, wait_until="networkidle", timeout=30_000)
                if resp is not None and resp.status in RETRY_STATUSES:
                    raise FetchError(f"HTTP {resp.status}")
                if resp is not None and resp.status >= 400:
                    raise FetchError(f"HTTP {resp.status}")
                if self.wait_for_selector:
                    self._page.wait_for_selector(self.wait_for_selector, timeout=10_000)
                return self._page.content()
            except PlaywrightError as exc:
                raise FetchError(str(exc)) from exc

        return self._retry(url, attempt)

    def close(self) -> None:
        self._context.close()
        self._browser.close()
        self._pw.stop()


def make_fetcher(kind: str, delay_s: float) -> Fetcher:
    if kind == "http":
        return HttpFetcher(delay_s=delay_s)
    if kind == "playwright":
        return PlaywrightFetcher(delay_s=delay_s)
    raise ValueError(f"unknown fetcher {kind!r}, use 'playwright' or 'http'")
