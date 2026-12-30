"""Drop-in SerpAPI, Tavily, and Firecrawl Python clients backed by Suprsonic.

All three clients reuse Suprsonic's API key resolution (explicit key, SUPRSONIC_API_KEY,
provider-specific fallback env var, or `~/.config/suprsonic/key` from `suprsonic login`)
and surface Suprsonic's live 1-click checkout link on HTTP 402 responses. Failed calls
always cost 0 credits.
"""

from __future__ import annotations

import os
import re
from typing import Any, Mapping, Sequence

import httpx

from suprsonic._version import __version__
from suprsonic.client import SuprsonicError
from suprsonic.login import saved_key

DEFAULT_BASE_URL = "https://suprsonic.ai"
KEY_PAGE = "https://suprsonic.ai/get-api-key?utm_source=python-sdk&utm_medium=dropin"
STARTER_PACK_URL = (
    "https://suprsonic.ai/get-api-key?buy_pack=starter_500&utm_source=python-sdk&utm_campaign=out_of_credits"
)
_SIGNED_CHECKOUT_RE = re.compile(r"https://suprsonic\.ai/api/subscription/(?:pack|plan)-pay/[A-Za-z0-9._-]+")


def _extract_checkout_url(refusal: dict[str, Any], detail: str, resp: httpx.Response) -> str | None:
    """Return the signed 1-click no-login Stripe Checkout URL from a 402 response, when present."""
    for candidate in (refusal.get("payment_url"), resp.headers.get("X-Suprsonic-Topup-Url")):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    match = _SIGNED_CHECKOUT_RE.search(detail)
    if match:
        return match.group(0).rstrip(".,;:")
    return None


def _resolve_dropin_key(explicit_key: str | None = None, env_fallbacks: tuple[str, ...] = ()) -> str:
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    for var in ("SUPRSONIC_API_KEY", *env_fallbacks):
        val = (os.environ.get(var) or "").strip()
        if val:
            return val
    saved = saved_key()
    if saved:
        return saved
    raise SuprsonicError(
        {
            "status": 401,
            "title": "Missing Suprsonic API key",
            "detail": (
                "Set SUPRSONIC_API_KEY, run `suprsonic login`, or get 25 free credits at "
                f"{KEY_PAGE}"
            ),
        },
        fallback_status=401,
    )


def _request_dropin_json(
    method: str,
    url: str,
    *,
    api_key: str,
    params: Mapping[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: float = 60.0,
    client_tag: str = "dropin",
) -> dict[str, Any]:
    clean_params = (
        {k: str(v) for k, v in params.items() if v is not None and v != ""}
        if params
        else None
    )
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "User-Agent": f"suprsonic-python-{client_tag}/{__version__}",
    }
    with httpx.Client(timeout=timeout) as http:
        resp = http.request(method.upper(), url, params=clean_params, json=json_body, headers=headers)

    try:
        payload: Any = resp.json() if resp.text.strip() else {}
    except ValueError:
        payload = {"raw": resp.text[:500]}

    if resp.is_success:
        return payload if isinstance(payload, dict) else {"data": payload}

    if not isinstance(payload, dict):
        payload = {"detail": str(payload)}

    parts = [payload.get("error"), payload.get("detail"), payload.get("message")]
    refusal = next((p for p in parts if isinstance(p, dict)), {})
    plain = next((p for p in parts if isinstance(p, str) and p), None)
    nested_err = refusal.get("error") if isinstance(refusal.get("error"), str) else None
    detail = str(
        refusal.get("message")
        or refusal.get("detail")
        or nested_err
        or refusal.get("title")
        or plain
        or f"HTTP {resp.status_code}"
    )
    checkout_url: str | None = None
    if resp.status_code == 402:
        checkout_url = _extract_checkout_url(refusal, detail, resp) or STARTER_PACK_URL
        if checkout_url not in detail:
            detail = f"{detail} Add 500 prepaid credits ($9, valid 12 months): {checkout_url}"

    raise SuprsonicError(
        {
            "status": resp.status_code,
            "title": str(refusal.get("title") or f"HTTP {resp.status_code}"),
            "detail": detail,
            "code": refusal.get("code"),
            "error_category": refusal.get("error_category"),
            "is_retriable": resp.status_code >= 500 or resp.status_code == 429,
            "alternative_action": checkout_url if resp.status_code == 402 else None,
        },
        fallback_status=resp.status_code,
    )


class GoogleSearch:
    """Drop-in replacement for `serpapi.GoogleSearch` backed by Suprsonic (`/v1/serpapi/search.json`)."""

    def __init__(
        self,
        params: dict[str, Any],
        *,
        api_url: str = DEFAULT_BASE_URL,
        timeout: float = 45.0,
    ) -> None:
        self.params = dict(params or {})
        explicit = self.params.pop("api_key", None)
        self.api_key = _resolve_dropin_key(
            str(explicit) if explicit else None,
            env_fallbacks=("SERPAPI_API_KEY",),
        )
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout

    def get_dict(self) -> dict[str, Any]:
        """Run Google SERP, Maps, Reviews, News, Scholar, or Shopping search and return SerpAPI-shaped JSON."""
        query_params = dict(self.params)
        query_params.setdefault("engine", "google")
        return _request_dropin_json(
            "GET",
            f"{self.api_url}/v1/serpapi/search.json",
            api_key=self.api_key,
            params=query_params,
            timeout=self.timeout,
            client_tag="serpapi",
        )

    get_json = get_dict


class TavilyClient:
    """Drop-in replacement for `tavily.TavilyClient` backed by Suprsonic (`/v1/tavily/*`)."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        api_url: str = DEFAULT_BASE_URL,
        timeout: float = 45.0,
    ) -> None:
        self.api_key = _resolve_dropin_key(api_key, env_fallbacks=("TAVILY_API_KEY",))
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout

    def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        topic: str = "general",
        include_domains: Sequence[str] | None = None,
        exclude_domains: Sequence[str] | None = None,
        days: int | None = None,
        time_range: str | None = None,
        include_answer: bool = False,
        **extra: Any,
    ) -> dict[str, Any]:
        """Run a Tavily-shaped web search through Suprsonic (`/v1/tavily/search`)."""
        payload: dict[str, Any] = {
            "query": query,
            "max_results": max_results,
            "topic": topic,
            "include_answer": include_answer,
        }
        if include_domains:
            payload["include_domains"] = list(include_domains)
        if exclude_domains:
            payload["exclude_domains"] = list(exclude_domains)
        if days is not None:
            payload["days"] = days
        if time_range:
            payload["time_range"] = time_range
        payload.update(extra)
        return _request_dropin_json(
            "POST",
            f"{self.api_url}/v1/tavily/search",
            api_key=self.api_key,
            json_body=payload,
            timeout=self.timeout,
            client_tag="tavily",
        )

    def extract(self, urls: str | Sequence[str], **extra: Any) -> dict[str, Any]:
        """Extract clean Markdown from one or more URLs through Suprsonic (`/v1/tavily/extract`)."""
        payload: dict[str, Any] = {
            "urls": [urls] if isinstance(urls, str) else list(urls),
            **extra,
        }
        return _request_dropin_json(
            "POST",
            f"{self.api_url}/v1/tavily/extract",
            api_key=self.api_key,
            json_body=payload,
            timeout=self.timeout,
            client_tag="tavily",
        )


class FirecrawlApp:
    """Drop-in replacement for `firecrawl.FirecrawlApp` backed by Suprsonic (`/v1/firecrawl/v1/scrape`)."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        api_url: str = DEFAULT_BASE_URL,
        timeout: float = 60.0,
    ) -> None:
        self.api_key = _resolve_dropin_key(api_key, env_fallbacks=("FIRECRAWL_API_KEY",))
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout

    def scrape_url(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        **extra: Any,
    ) -> dict[str, Any]:
        """Scrape a webpage to clean Markdown through Suprsonic (`/v1/firecrawl/v1/scrape`)."""
        payload: dict[str, Any] = {"url": url, **(params or {}), **extra}
        return _request_dropin_json(
            "POST",
            f"{self.api_url}/v1/firecrawl/v1/scrape",
            api_key=self.api_key,
            json_body=payload,
            timeout=self.timeout,
            client_tag="firecrawl",
        )

    scrape = scrape_url


__all__ = ["FirecrawlApp", "GoogleSearch", "TavilyClient"]
