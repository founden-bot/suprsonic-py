"""Suprsonic Python SDK client."""

from __future__ import annotations

import asyncio
import math
import os
import time
from dataclasses import dataclass
from typing import Any

import httpx

# Auto-generated convenience methods from unified-apis.json
from suprsonic._generated import GeneratedSyncMethods, GeneratedAsyncMethods, _given
from suprsonic._version import __version__
from suprsonic.login import saved_key


class SuprsonicError(Exception):
    """Raised when a Suprsonic API call fails (via result.raise_for_status() or raise_on_error=True)."""

    def __init__(self, payload: dict[str, Any], fallback_status: int = 500):
        self.payload = payload
        self.status: int = int(payload.get("status") or fallback_status)
        self.title: str = str(payload.get("title") or "Suprsonic API request failed")
        self.detail: str = str(payload.get("detail") or self.title)
        self.code: str | None = payload.get("code")
        self.error_category: str | None = payload.get("error_category")
        self.is_retriable: bool = bool(payload.get("is_retriable"))
        self.retry_after_seconds: int | float | None = payload.get("retry_after_seconds")
        self.alternative_action: str | None = payload.get("alternative_action")
        msg = self.detail
        if self.alternative_action and self.alternative_action not in msg:
            msg = f"{msg} {self.alternative_action}"
        super().__init__(msg)


def _resolve_api_key(api_key: str | None) -> str:
    resolved = (api_key or os.environ.get("SUPRSONIC_API_KEY") or "").strip() or saved_key()
    if not resolved:
        raise ValueError(
            "Suprsonic API key is required. Run `suprsonic login` in a terminal (it shows a link and saves the key on this "
            "machine), pass api_key='omk_...' or set SUPRSONIC_API_KEY. 25 free credits, no card: "
            "https://suprsonic.ai/get-api-key?utm_source=python-sdk&utm_medium=error"
        )
    return resolved


def _parse_agent_response(resp: httpx.Response) -> SuprsonicResult:
    try:
        body = resp.json()
    except ValueError:
        snippet = (resp.text or "").strip()[:300]
        return SuprsonicResult(
            success=False,
            error={
                "title": f"HTTP {resp.status_code}",
                "status": resp.status_code,
                "detail": snippet or f"Non-JSON response from Suprsonic (HTTP {resp.status_code})",
                "is_retriable": resp.status_code >= 500 or resp.status_code == 429,
                "error_category": "transient" if resp.status_code >= 500 else "permanent",
            },
        )

    if not isinstance(body, dict):
        return SuprsonicResult(
            success=False,
            error={"title": f"HTTP {resp.status_code}", "status": resp.status_code, "detail": str(body)[:300]},
        )

    # Older gateways returned {"detail": ...} instead of the current error envelope.
    if "detail" in body and "success" not in body:
        detail = body["detail"]
        if isinstance(detail, dict):
            return SuprsonicResult(
                success=False,
                error={"status": resp.status_code, **detail},
            )
        return SuprsonicResult(
            success=False,
            error={"title": str(detail), "detail": str(detail), "status": resp.status_code},
        )

    return SuprsonicResult(
        success=bool(body.get("success", False)),
        data=body.get("data"),
        error=body.get("error"),
        metadata=body.get("metadata"),
        credits_used=body.get("credits_used", 0),
    )


@dataclass
class SuprsonicResult:
    """Result from a Suprsonic API call."""

    success: bool
    data: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None
    credits_used: int = 0

    @property
    def provider(self) -> str | None:
        return (self.metadata or {}).get("provider_used")

    @property
    def latency_ms(self) -> int:
        return (self.metadata or {}).get("response_time_ms", 0)

    @property
    def request_id(self) -> str | None:
        return (self.metadata or {}).get("request_id")

    def raise_for_status(self) -> SuprsonicResult:
        """Raise SuprsonicError when success is False; return self otherwise."""
        if not self.success:
            raise SuprsonicError(self.error or {"title": "Suprsonic API call failed"})
        return self


class _CapabilityNamespace:
    """Namespace for capability-specific methods (e.g. client.emails.find())."""

    def __init__(self, client: Suprsonic, capability: str):
        self._client = client
        self._capability = capability

    def find(self, **params: Any) -> SuprsonicResult:
        return self._client.run(self._capability, **params)

    def __call__(self, *args: Any, **params: Any) -> SuprsonicResult:
        # A namespace also replaces a generated method. Keep its positional argument order.
        if args:
            return getattr(GeneratedSyncMethods, self._capability)(self._client, *args, **params)
        return self.find(**params)


def _topup_params(pack: str | None, source: str | None) -> dict[str, str]:
    return {k: v for k, v in (("pack", pack), ("source", source)) if v}


def _topup_response(resp: httpx.Response) -> dict[str, Any]:
    if resp.status_code >= 400:
        result = _parse_agent_response(resp)
        raise SuprsonicError(result.error or {"title": f"HTTP {resp.status_code}"}, resp.status_code)
    try:
        body = resp.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        if body.get("success") is False:
            raise SuprsonicError(body.get("error") or {"title": "Checkout unavailable"})
        data = body.get("data", body)
        if isinstance(data, dict):
            return data
    raise SuprsonicError({"title": "Invalid checkout response"}, 502)


def _job_check(job_id: str, background: bool) -> dict[str, Any]:
    """Only the job and the wait preference carry over from a start to a check."""
    return {"job_id": job_id, "background": True} if background else {"job_id": job_id}


def _on_its_way(data: dict[str, Any]) -> bool:
    """Whether a download, or the upload it was asked to make, still has to end."""
    return data.get("status") == "processing" or (data.get("upload") or {}).get("state") == "waiting"


def _headers(api_key: str, client_name: str | None, max_credits: int | None = None,
             max_cost_usd: float | None = None) -> dict[str, str]:
    """The headers of every request: the key, and who is calling as a User-Agent of product tokens
    (`suprsonic-python/0.3.7`, after the integration that wraps the SDK when it names itself in `client_name`, such as
    `langchain-suprsonic/0.1.2`), so Suprsonic can tell which tool its calls come through."""
    if max_credits is not None and (type(max_credits) is not int or max_credits < 0):
        raise ValueError("max_credits must be a non-negative integer")
    if max_cost_usd is not None and (type(max_cost_usd) not in (int, float)
                                     or not math.isfinite(max_cost_usd) or max_cost_usd < 0):
        raise ValueError("max_cost_usd must be a non-negative number")
    agent = f"suprsonic-python/{__version__}"
    name = (client_name or "").strip()
    return {
        **({"X-Suprsonic-Max-Credits": str(max_credits)} if max_credits is not None else {}),
        **({"X-Suprsonic-Max-Cost-Usd": str(max_cost_usd)} if max_cost_usd is not None else {}),
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": f"{name} {agent}" if name else agent,
    }


class Suprsonic(GeneratedSyncMethods):
    """
    Suprsonic Python client.

    Usage:
        client = Suprsonic("omk_your_key_here")
        result = client.search("latest AI news")
        result = client.emails.find(first_name="Yuma", last_name="Heymans", domain="o-mega.ai")
        result = client.run("scrape", url="https://example.com", mode="thorough")

    All convenience methods (search, scrape, tts, screenshot, execute_code, etc.)
    are auto-generated from unified-apis.json. Use client.run() for any capability.
    """

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = "https://suprsonic.ai",
        timeout: float = 120.0,
        client_name: str | None = None,
        raise_on_error: bool = False,
        *,
        max_credits: int | None = None,
        max_cost_usd: float | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        resolved_key = _resolve_api_key(api_key)
        self._api_key = resolved_key
        self._base_url = base_url.rstrip("/")
        self._raise_on_error = raise_on_error
        self._http = httpx.Client(
            base_url=self._base_url,
            headers=_headers(resolved_key, client_name, max_credits, max_cost_usd),
            timeout=timeout,
            transport=transport,
        )

        # Capability namespaces
        self.emails = _CapabilityNamespace(self, "emails")
        self.profiles = _CapabilityNamespace(self, "profiles")
        self.companies = _CapabilityNamespace(self, "companies")
        self.documents = _CapabilityNamespace(self, "documents")

    def account(self) -> dict[str, Any]:
        """Verify the API key and fetch live credits, billing proof, and prepaid USD balance (GET /v1/account, 0 credits)."""
        resp = self._http.get("/v1/account")
        if resp.status_code >= 400:
            res = _parse_agent_response(resp)
            raise SuprsonicError(res.error or {"title": f"HTTP {resp.status_code}", "status": resp.status_code}, resp.status_code)
        body = resp.json()
        if isinstance(body, dict) and isinstance(body.get("data"), dict):
            return body["data"]
        return body

    def topup(self, pack: str | None = None, *, source: str | None = None) -> dict[str, Any]:
        """Get private checkout links and terms for this account without spending credits or paying."""
        resp = self._http.get("/v1/account/topup", params=_topup_params(pack, source))
        return _topup_response(resp)

    def usage(self, **params: Any) -> dict[str, Any]:
        """Read itemized calls, debits, refunds, and live balance for programmatic audit (GET /v1/usage, 0 credits)."""
        clean = {k: v for k, v in params.items() if v is not None}
        resp = self._http.get("/v1/usage", params=clean)
        if resp.status_code >= 400:
            res = _parse_agent_response(resp)
            raise SuprsonicError(res.error or {"title": f"HTTP {resp.status_code}", "status": resp.status_code}, resp.status_code)
        body = resp.json()
        if isinstance(body, dict) and isinstance(body.get("data"), dict):
            return body["data"]
        return body

    def reconcile(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Reconcile a recurring job's delivered outputs against authoritative server charges (POST /v1/usage/reconcile, 0 credits)."""
        resp = self._http.post("/v1/usage/reconcile", json=payload)
        if resp.status_code >= 400:
            res = _parse_agent_response(resp)
            raise SuprsonicError(res.error or {"title": f"HTTP {resp.status_code}", "status": resp.status_code}, resp.status_code)
        body = resp.json()
        if isinstance(body, dict) and isinstance(body.get("data"), dict):
            return body["data"]
        return body

    def ask(self, request: str, *, idempotency_key: str | None = None) -> SuprsonicResult:
        """Send a plain-English request to POST /v1/agent so Suprsonic routes the capability automatically."""
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        resp = self._http.post("/v1/agent", json={"request": request}, headers=headers)
        result = _parse_agent_response(resp)
        if self._raise_on_error:
            result.raise_for_status()
        return result

    def validate(self, capability: str, **params: Any) -> SuprsonicResult:
        """Check a named request and its price without execution. Read data["funding"]["status"] before running."""
        resp = self._http.post("/v1/agent/validate", json={"capability": capability, "params": params})
        result = _parse_agent_response(resp)
        if self._raise_on_error:
            result.raise_for_status()
        return result

    def run(self, capability: str, *, idempotency_key: str | None = None, **params: Any) -> SuprsonicResult:
        """
        Call any Suprsonic capability via the Agent API.

        Args:
            capability: Capability name (search, scrape, emails, profiles, etc.)
            idempotency_key: Optional Idempotency-Key header for safe retries without double billing.
            **params: Parameters for the capability.

        Returns:
            SuprsonicResult with .success, .data, .error, .metadata, .credits_used
        """
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        resp = self._http.post("/v1/agent", json={"capability": capability, "params": params}, headers=headers)
        result = _parse_agent_response(resp)
        if self._raise_on_error:
            result.raise_for_status()
        return result

    def video_info(
        self,
        url: str,
        *,
        max_videos: int | None = None,
        captions: str | None = None,
        caption_times: bool = False,
        idempotency_key: str | None = None,
    ) -> SuprsonicResult:
        """Inspect video metadata, formats and YouTube/TikTok captions, or list a channel, playlist or account (POST /v1/video/info)."""
        params: dict[str, Any] = {"url": url}
        if max_videos is not None:
            params["max_videos"] = max_videos
        if captions is not None:
            params["captions"] = captions
        if caption_times:
            params["caption_times"] = True
        return self.run("video-info", idempotency_key=idempotency_key, **params)

    def video_watch(
        self,
        url: str,
        *,
        start_seconds: float | None = 0,
        end_seconds: float | None = None,
        frames: int | None = 24,
        language: str | None = None,
        question: str | None = None,
        frame_times: list[float] | None = None,
        included_only: bool | None = None,
        wait: bool = False,
        max_wait: float = 300.0,
        idempotency_key: str | None = None,
    ) -> SuprsonicResult:
        """Watch a video from its link: time-stamped frames and transcript (POST /v1/video/watch).

        A `question` about it is answered in data["answer"], with the times it rests on in data["moments"].
        Use frame_times for individual stills. With included_only=True, a request outside the paid part
        or its remaining allowance fails without charging. See data["follow_up"] for the current limits.
        A long video answers status='processing' first, at 0 credits: wait=True asks again until it is watched
        or max_wait seconds have gone.
        """
        params = _given(
            url=url, start_seconds=start_seconds, end_seconds=end_seconds, frames=frames, language=language,
            question=question, frame_times=frame_times, included_only=included_only,
        )
        result = self.run("video-watch", idempotency_key=idempotency_key, **params)
        deadline = time.monotonic() + max_wait
        while wait and result.success and isinstance(result.data, dict) and result.data.get("status") == "processing":
            if time.monotonic() >= deadline:
                break
            if result.data.get("source_job_id"):
                params["source_job_id"] = result.data["source_job_id"]
            time.sleep(max(0.0, min(result.data.get("retry_after_seconds") or 3.0, deadline - time.monotonic())))
            result = self.run("video-watch", **params)
        return result

    def video_download(
        self,
        url: str | None = None,
        *,
        job_id: str | None = None,
        quality: str = "720",
        format: str = "mp4",
        start_seconds: float | None = None,
        end_seconds: float | None = None,
        webhook_url: str | None = None,
        upload_url: str | None = None,
        upload_headers: dict[str, str] | None = None,
        background: bool = False,
        wait: bool = False,
        poll_interval: float = 3.0,
        max_wait: float = 120.0,
        idempotency_key: str | None = None,
    ) -> SuprsonicResult:
        """Download a public video or extract MP3/M4A audio (POST /v1/video/download).

        For whole files, background=True returns the current status without holding the HTTP
        connection open for the download. Pass it again with job_id for a short check.
        When wait=True and a long video answers status='processing' with a job_id, polls that
        job_id automatically (at 0 credits while processing) until the download_url is ready or
        max_wait seconds elapse.

        With start_seconds and end_seconds the file is that part of the video alone (up to 180
        seconds). More parts of the same video, quality and format within a day are not charged again.

        With webhook_url the call returns at once, and the file's link, or why there is none, is sent to
        that https address when the download ends. There is nothing to wait for, so wait is ignored.

        With upload_url, an address your storage signed for one PUT (S3, R2, Google Cloud Storage, Azure), the
        file goes straight there. wait=True then waits until it has arrived: data["upload"]["state"] is
        "delivered", or "gave_up" with the storage's last_answer. upload_headers are sent with that PUT.
        """
        params: dict[str, Any] = {"quality": quality, "format": format}
        if background:
            params["background"] = True
        if webhook_url is not None:
            params["webhook_url"] = webhook_url
            wait = False
        if upload_url is not None:
            params["upload_url"] = upload_url
        if upload_headers is not None:
            params["upload_headers"] = upload_headers
        if start_seconds is not None:
            params["start_seconds"] = start_seconds
        if end_seconds is not None:
            params["end_seconds"] = end_seconds
        if job_id is not None:
            params["job_id"] = job_id
        if url is not None:
            params["url"] = url
        result = self.run("video-download", idempotency_key=idempotency_key, **params)
        if not wait or not result.success or not isinstance(result.data, dict):
            return result
        deadline = time.monotonic() + max_wait
        while result.success and isinstance(result.data, dict) and _on_its_way(result.data):
            poll_job_id = result.data.get("job_id")
            if not poll_job_id or time.monotonic() >= deadline:
                break
            time.sleep(max(0.0, min(poll_interval, deadline - time.monotonic())))
            result = self.run("video-download", **_job_check(poll_job_id, background))
        return result

    def google_maps(
        self,
        query: str,
        *,
        country: str = "us",
        language: str = "en",
        page: int = 1,
        ll: str | None = None,
        idempotency_key: str | None = None,
    ) -> SuprsonicResult:
        """Search Google Maps places (20 places/page with address, phone, website, rating, place_id)."""
        params: dict[str, Any] = {
            "query": query,
            "mode": "serp",
            "vertical": "maps",
            "country": country,
            "language": language,
            "page": page,
        }
        if ll is not None:
            params["ll"] = ll
        return self.run("search", idempotency_key=idempotency_key, **params)

    def google_maps_reviews(
        self,
        query: str,
        *,
        country: str = "us",
        language: str = "en",
        sort_by: str = "most_relevant",
        page_token: str | None = None,
        idempotency_key: str | None = None,
    ) -> SuprsonicResult:
        """Fetch paginated Google Maps reviews by place_id, data_id, or cid."""
        params: dict[str, Any] = {
            "query": query,
            "mode": "serp",
            "vertical": "reviews",
            "country": country,
            "language": language,
            "sort_by": sort_by,
        }
        if page_token is not None:
            params["page_token"] = page_token
        return self.run("search", idempotency_key=idempotency_key, **params)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Suprsonic:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()


class _AsyncCapabilityNamespace:
    """Async namespace for capability-specific methods (e.g. await client.emails.find())."""

    def __init__(self, client: AsyncSuprsonic, capability: str):
        self._client = client
        self._capability = capability

    async def find(self, **params: Any) -> SuprsonicResult:
        return await self._client.run(self._capability, **params)

    async def __call__(self, *args: Any, **params: Any) -> SuprsonicResult:
        if args:
            return await getattr(GeneratedAsyncMethods, self._capability)(self._client, *args, **params)
        return await self.find(**params)


class AsyncSuprsonic(GeneratedAsyncMethods):
    """
    Async Suprsonic Python client.

    Usage:
        async with AsyncSuprsonic("omk_your_key_here") as client:
            result = await client.search("latest AI news")
            result = await client.emails.find(first_name="Yuma", last_name="Heymans", domain="o-mega.ai")
            result = await client.run("scrape", url="https://example.com", mode="thorough")

    All convenience methods are auto-generated from unified-apis.json.
    """

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = "https://suprsonic.ai",
        timeout: float = 120.0,
        client_name: str | None = None,
        raise_on_error: bool = False,
        *,
        max_credits: int | None = None,
        max_cost_usd: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        resolved_key = _resolve_api_key(api_key)
        self._api_key = resolved_key
        self._base_url = base_url.rstrip("/")
        self._raise_on_error = raise_on_error
        self._http = httpx.AsyncClient(
            base_url=self._base_url,
            headers=_headers(resolved_key, client_name, max_credits, max_cost_usd),
            timeout=timeout,
            transport=transport,
        )

        # Capability namespaces
        self.emails = _AsyncCapabilityNamespace(self, "emails")
        self.profiles = _AsyncCapabilityNamespace(self, "profiles")
        self.companies = _AsyncCapabilityNamespace(self, "companies")
        self.documents = _AsyncCapabilityNamespace(self, "documents")

    async def account(self) -> dict[str, Any]:
        """Verify the API key and fetch live credits, billing proof, and prepaid USD balance (GET /v1/account, 0 credits)."""
        resp = await self._http.get("/v1/account")
        if resp.status_code >= 400:
            res = _parse_agent_response(resp)
            raise SuprsonicError(res.error or {"title": f"HTTP {resp.status_code}", "status": resp.status_code}, resp.status_code)
        body = resp.json()
        if isinstance(body, dict) and isinstance(body.get("data"), dict):
            return body["data"]
        return body

    async def topup(self, pack: str | None = None, *, source: str | None = None) -> dict[str, Any]:
        """Get private checkout links and terms for this account without spending credits or paying."""
        resp = await self._http.get("/v1/account/topup", params=_topup_params(pack, source))
        return _topup_response(resp)

    async def usage(self, **params: Any) -> dict[str, Any]:
        """Read itemized calls, debits, refunds, and live balance for programmatic audit (GET /v1/usage, 0 credits)."""
        clean = {k: v for k, v in params.items() if v is not None}
        resp = await self._http.get("/v1/usage", params=clean)
        if resp.status_code >= 400:
            res = _parse_agent_response(resp)
            raise SuprsonicError(res.error or {"title": f"HTTP {resp.status_code}", "status": resp.status_code}, resp.status_code)
        body = resp.json()
        if isinstance(body, dict) and isinstance(body.get("data"), dict):
            return body["data"]
        return body

    async def reconcile(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Reconcile a recurring job's delivered outputs against authoritative server charges (POST /v1/usage/reconcile, 0 credits)."""
        resp = await self._http.post("/v1/usage/reconcile", json=payload)
        if resp.status_code >= 400:
            res = _parse_agent_response(resp)
            raise SuprsonicError(res.error or {"title": f"HTTP {resp.status_code}", "status": resp.status_code}, resp.status_code)
        body = resp.json()
        if isinstance(body, dict) and isinstance(body.get("data"), dict):
            return body["data"]
        return body

    async def ask(self, request: str, *, idempotency_key: str | None = None) -> SuprsonicResult:
        """Send a plain-English request to POST /v1/agent so Suprsonic routes the capability automatically."""
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        resp = await self._http.post("/v1/agent", json={"request": request}, headers=headers)
        result = _parse_agent_response(resp)
        if self._raise_on_error:
            result.raise_for_status()
        return result

    async def validate(self, capability: str, **params: Any) -> SuprsonicResult:
        """Check a named request and its price without execution. Read data["funding"]["status"] before running."""
        resp = await self._http.post("/v1/agent/validate", json={"capability": capability, "params": params})
        result = _parse_agent_response(resp)
        if self._raise_on_error:
            result.raise_for_status()
        return result

    async def run(self, capability: str, *, idempotency_key: str | None = None, **params: Any) -> SuprsonicResult:
        """
        Call any Suprsonic capability via the Agent API.

        Args:
            capability: Capability name (search, scrape, emails, profiles, etc.)
            idempotency_key: Optional Idempotency-Key header for safe retries without double billing.
            **params: Parameters for the capability.

        Returns:
            SuprsonicResult with .success, .data, .error, .metadata, .credits_used
        """
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        resp = await self._http.post("/v1/agent", json={"capability": capability, "params": params}, headers=headers)
        result = _parse_agent_response(resp)
        if self._raise_on_error:
            result.raise_for_status()
        return result

    async def video_info(
        self,
        url: str,
        *,
        max_videos: int | None = None,
        captions: str | None = None,
        caption_times: bool = False,
        idempotency_key: str | None = None,
    ) -> SuprsonicResult:
        """Inspect video metadata, formats and YouTube/TikTok captions, or list a channel, playlist or account (POST /v1/video/info)."""
        params: dict[str, Any] = {"url": url}
        if max_videos is not None:
            params["max_videos"] = max_videos
        if captions is not None:
            params["captions"] = captions
        if caption_times:
            params["caption_times"] = True
        return await self.run("video-info", idempotency_key=idempotency_key, **params)

    async def video_watch(
        self,
        url: str,
        *,
        start_seconds: float | None = 0,
        end_seconds: float | None = None,
        frames: int | None = 24,
        language: str | None = None,
        question: str | None = None,
        frame_times: list[float] | None = None,
        included_only: bool | None = None,
        wait: bool = False,
        max_wait: float = 300.0,
        idempotency_key: str | None = None,
    ) -> SuprsonicResult:
        """Watch a video from its link: time-stamped frames and transcript (POST /v1/video/watch).

        A `question` about it is answered in data["answer"], with the times it rests on in data["moments"].
        Use frame_times for individual stills. With included_only=True, a request outside the paid part
        or its remaining allowance fails without charging. See data["follow_up"] for the current limits.
        A long video answers status='processing' first, at 0 credits: wait=True asks again until it is watched
        or max_wait seconds have gone.
        """
        params = _given(
            url=url, start_seconds=start_seconds, end_seconds=end_seconds, frames=frames, language=language,
            question=question, frame_times=frame_times, included_only=included_only,
        )
        result = await self.run("video-watch", idempotency_key=idempotency_key, **params)
        deadline = time.monotonic() + max_wait
        while wait and result.success and isinstance(result.data, dict) and result.data.get("status") == "processing":
            if time.monotonic() >= deadline:
                break
            if result.data.get("source_job_id"):
                params["source_job_id"] = result.data["source_job_id"]
            await asyncio.sleep(max(0.0, min(result.data.get("retry_after_seconds") or 3.0, deadline - time.monotonic())))
            result = await self.run("video-watch", **params)
        return result

    async def video_download(
        self,
        url: str | None = None,
        *,
        job_id: str | None = None,
        quality: str = "720",
        format: str = "mp4",
        start_seconds: float | None = None,
        end_seconds: float | None = None,
        webhook_url: str | None = None,
        upload_url: str | None = None,
        upload_headers: dict[str, str] | None = None,
        background: bool = False,
        wait: bool = False,
        poll_interval: float = 3.0,
        max_wait: float = 120.0,
        idempotency_key: str | None = None,
    ) -> SuprsonicResult:
        """Download a public video or extract MP3/M4A audio (POST /v1/video/download).

        For whole files, background=True returns the current status without holding the HTTP
        connection open for the download. Pass it again with job_id for a short check.
        When wait=True and a long video answers status='processing' with a job_id, polls that
        job_id automatically (at 0 credits while processing) until the download_url is ready or
        max_wait seconds elapse.

        With start_seconds and end_seconds the file is that part of the video alone (up to 180
        seconds). More parts of the same video, quality and format within a day are not charged again.

        With webhook_url the call returns at once, and the file's link, or why there is none, is sent to
        that https address when the download ends. There is nothing to wait for, so wait is ignored.

        With upload_url, an address your storage signed for one PUT (S3, R2, Google Cloud Storage, Azure), the
        file goes straight there. wait=True then waits until it has arrived: data["upload"]["state"] is
        "delivered", or "gave_up" with the storage's last_answer. upload_headers are sent with that PUT.
        """
        params: dict[str, Any] = {"quality": quality, "format": format}
        if background:
            params["background"] = True
        if webhook_url is not None:
            params["webhook_url"] = webhook_url
            wait = False
        if upload_url is not None:
            params["upload_url"] = upload_url
        if upload_headers is not None:
            params["upload_headers"] = upload_headers
        if start_seconds is not None:
            params["start_seconds"] = start_seconds
        if end_seconds is not None:
            params["end_seconds"] = end_seconds
        if job_id is not None:
            params["job_id"] = job_id
        if url is not None:
            params["url"] = url
        result = await self.run("video-download", idempotency_key=idempotency_key, **params)
        if not wait or not result.success or not isinstance(result.data, dict):
            return result
        deadline = time.monotonic() + max_wait
        while result.success and isinstance(result.data, dict) and _on_its_way(result.data):
            poll_job_id = result.data.get("job_id")
            if not poll_job_id or time.monotonic() >= deadline:
                break
            await asyncio.sleep(max(0.0, min(poll_interval, deadline - time.monotonic())))
            result = await self.run("video-download", **_job_check(poll_job_id, background))
        return result

    async def google_maps(
        self,
        query: str,
        *,
        country: str = "us",
        language: str = "en",
        page: int = 1,
        ll: str | None = None,
        idempotency_key: str | None = None,
    ) -> SuprsonicResult:
        """Search Google Maps places (20 places/page with address, phone, website, rating, place_id)."""
        params: dict[str, Any] = {
            "query": query,
            "mode": "serp",
            "vertical": "maps",
            "country": country,
            "language": language,
            "page": page,
        }
        if ll is not None:
            params["ll"] = ll
        return await self.run("search", idempotency_key=idempotency_key, **params)

    async def google_maps_reviews(
        self,
        query: str,
        *,
        country: str = "us",
        language: str = "en",
        sort_by: str = "most_relevant",
        page_token: str | None = None,
        idempotency_key: str | None = None,
    ) -> SuprsonicResult:
        """Fetch paginated Google Maps reviews by place_id, data_id, or cid."""
        params: dict[str, Any] = {
            "query": query,
            "mode": "serp",
            "vertical": "reviews",
            "country": country,
            "language": language,
            "sort_by": sort_by,
        }
        if page_token is not None:
            params["page_token"] = page_token
        return await self.run("search", idempotency_key=idempotency_key, **params)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> AsyncSuprsonic:
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.aclose()
