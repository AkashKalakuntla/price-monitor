import os
import socket
import threading
import time

import pytest
import uvicorn

from demo_store.app import app as store_app


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def store_url():
    """Runs the demo store in a background thread for the test session."""
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(store_app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(50):
        if server.started:
            break
        time.sleep(0.1)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture()
def database_url():
    """A clean test database. Set PRICEMON_TEST_DATABASE_URL to run these tests."""
    url = os.environ.get("PRICEMON_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PRICEMON_TEST_DATABASE_URL is not set")
    import psycopg

    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS changes, snapshots, products, runs CASCADE")
    return url
