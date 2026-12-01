"""
tests/test_cache_headers.py
===========================
HTML pages and /static assets must send `Cache-Control: no-cache`.

Without it Chrome applies heuristic freshness to FileResponse (Last-Modified but no
Cache-Control) and can show a stale welcome/plan/quiz page for weeks after an update
(seen live: the tutor button missing from a cached Welcome page). JSON API responses
are not pages and must be left alone.

Run: pytest tests/test_cache_headers.py -v
"""

import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

import app as app_module  # noqa: E402


@pytest.fixture(scope="module")
def client():
    # No `with` block: the lifespan (DB open, Ollama pre-warm) is not run, and these
    # routes serve static files without touching the DB.
    return TestClient(app_module.app)


@pytest.mark.parametrize("path", ["/welcome", "/plan", "/quiz", "/chat", "/builder"])
def test_html_pages_revalidate(client, path):
    res = client.get(path)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/html")
    assert res.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("path", ["/static/feedback.js", "/static/shared.css"])
def test_static_assets_revalidate(client, path):
    res = client.get(path)
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-cache"


def test_json_api_responses_are_not_given_cache_control(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/json")
    assert "cache-control" not in res.headers


def test_static_assets_still_answer_conditional_requests_with_304(client):
    # no-cache makes the browser ASK every time; StaticFiles keeps that cheap by
    # answering a matching If-None-Match with 304. (Plain FileResponse page routes
    # always return the full 200 -- Starlette only does 304 for StaticFiles -- which
    # is fine for a local server and still guarantees the page is never stale.)
    first = client.get("/static/feedback.js")
    etag = first.headers.get("etag")
    assert etag, "static assets must keep sending an ETag for revalidation"
    again = client.get("/static/feedback.js", headers={"If-None-Match": etag})
    assert again.status_code == 304
    assert again.headers["cache-control"] == "no-cache"
