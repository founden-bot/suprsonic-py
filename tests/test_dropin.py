"""Unit tests for Suprsonic's built-in SerpAPI, Tavily, and Firecrawl drop-in clients."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from suprsonic import FirecrawlApp, GoogleSearch, SuprsonicError, TavilyClient
from suprsonic import dropin


def _patch_httpx(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    real_client = httpx.Client

    def _client_factory(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(dropin.httpx, "Client", _client_factory)


def test_google_search_dropin_calls_serpapi_route(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, str, dict[str, str], str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, dict(request.url.params), request.headers.get("Authorization")))
        return httpx.Response(200, json={"organic_results": [{"position": 1, "title": "Suprsonic"}]})

    _patch_httpx(monkeypatch, handler)
    res = GoogleSearch({"q": "video download api", "num": 5, "api_key": "omk_serp_1"}).get_dict()
    assert res["organic_results"][0]["title"] == "Suprsonic"
    assert seen == [("GET", "/v1/serpapi/search.json", {"q": "video download api", "num": "5", "engine": "google"}, "Bearer omk_serp_1")]


def test_tavily_dropin_search_and_extract(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, str, dict[str, Any]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, json.loads(request.content.decode())))
        return httpx.Response(200, json={"results": [{"url": "https://suprsonic.ai"}]})

    _patch_httpx(monkeypatch, handler)
    client = TavilyClient(api_key="omk_tav_1")
    r1 = client.search("n8n video download node", max_results=3, include_domains=["suprsonic.ai"])
    r2 = client.extract("https://suprsonic.ai/apis/video-download")
    assert r1["results"][0]["url"] == "https://suprsonic.ai"
    assert r2["results"][0]["url"] == "https://suprsonic.ai"
    assert seen[0] == (
        "POST",
        "/v1/tavily/search",
        {
            "query": "n8n video download node",
            "max_results": 3,
            "topic": "general",
            "include_answer": False,
            "include_domains": ["suprsonic.ai"],
        },
    )
    assert seen[1] == ("POST", "/v1/tavily/extract", {"urls": ["https://suprsonic.ai/apis/video-download"]})


def test_firecrawl_dropin_and_402_checkout_url(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "empty" in request.content.decode():
            return httpx.Response(
                402,
                json={"error": {"title": "Insufficient credits", "message": "0 credits left.", "payment_url": "https://suprsonic.ai/api/subscription/pack-pay/tok"}},
            )
        return httpx.Response(200, json={"success": True, "data": {"markdown": "# Hello"}})

    _patch_httpx(monkeypatch, handler)
    app = FirecrawlApp(api_key="omk_fc_1")
    ok = app.scrape_url("https://example.com")
    assert ok["data"]["markdown"] == "# Hello"

    with pytest.raises(SuprsonicError) as exc:
        app.scrape_url("https://empty.example.com")
    assert exc.value.status == 402
    assert "pack-pay/tok" in str(exc.value)
