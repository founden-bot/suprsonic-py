"""Unit tests for the Suprsonic Python SDK client (env key, SuprsonicError, account, ask, idempotency, non-JSON fallback)."""

from __future__ import annotations

import httpx
import pytest

from suprsonic import AsyncSuprsonic, Suprsonic, SuprsonicError


def test_reads_api_key_from_env_and_raises_clear_error_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SUPRSONIC_API_KEY", raising=False)
    monkeypatch.setattr("suprsonic.client.saved_key", lambda: "")
    with pytest.raises(ValueError, match="SUPRSONIC_API_KEY"):
        Suprsonic()

    monkeypatch.setenv("SUPRSONIC_API_KEY", "omk_env_123")
    client = Suprsonic()
    assert client._api_key == "omk_env_123"
    client.close()


def test_account_ask_idempotency_and_error_handling() -> None:
    seen: list[tuple[str, str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("Idempotency-Key")))
        if request.url.path == "/v1/account":
            return httpx.Response(200, json={"email": "dev@example.com", "credits": 25, "balance_usd": 0.0, "plan": "free"})
        if request.headers.get("Idempotency-Key") == "err-402":
            return httpx.Response(
                402,
                json={
                    "detail": {
                        "title": "Insufficient credits",
                        "detail": "Your account has 0 credits remaining.",
                        "error_category": "billing",
                        "alternative_action": "Top up at https://suprsonic.ai/app/api?buy_pack=dev_29",
                    }
                },
            )
        if request.headers.get("Idempotency-Key") == "err-502":
            return httpx.Response(502, text="<html>Bad Gateway</html>")
        return httpx.Response(200, json={"success": True, "data": {"ok": True}, "credits_used": 1})

    client = Suprsonic("omk_test_key", transport=httpx.MockTransport(handler))

    acct = client.account()
    assert acct["credits"] == 25

    res_ask = client.ask("Find Stripe pricing", idempotency_key="ask-1")
    assert res_ask.success is True
    assert res_ask.raise_for_status() is res_ask

    res_402 = client.run("search", query="stripe", idempotency_key="err-402")
    assert res_402.success is False
    with pytest.raises(SuprsonicError) as exc_info:
        res_402.raise_for_status()
    assert exc_info.value.status == 402
    assert "buy_pack=dev_29" in str(exc_info.value)

    res_502 = client.run("search", query="stripe", idempotency_key="err-502")
    assert res_502.success is False
    assert res_502.error is not None
    assert res_502.error["status"] == 502
    assert res_502.error["is_retriable"] is True

    assert ("GET", "/v1/account", None) in seen
    assert ("POST", "/v1/agent", "ask-1") in seen
    client.close()


@pytest.mark.asyncio
async def test_async_client_account_and_ask() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/account":
            return httpx.Response(200, json={"credits": 9000, "balance_usd": 25.0})
        return httpx.Response(200, json={"success": True, "data": {"answer": "done"}, "credits_used": 1})

    async with AsyncSuprsonic("omk_async_key", transport=httpx.MockTransport(handler)) as client:
        acct = await client.account()
        assert acct["balance_usd"] == 25.0
        res = await client.ask("Enrich stripe.com", idempotency_key="async-1")
        assert res.success is True


def test_video_download_polling_and_google_maps_helpers() -> None:
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        payload = json.loads(request.content.decode("utf-8"))
        calls.append(payload)
        cap = payload.get("capability")
        params = payload.get("params", {})
        if cap == "video-download" and "url" in params:
            return httpx.Response(200, json={"success": True, "data": {"status": "processing", "job_id": "vdl_42"}, "credits_used": 0})
        if cap == "video-download" and params.get("job_id") == "vdl_42" and any("upload_url" in c["params"] for c in calls):
            state = "delivered" if [c["params"].get("job_id") for c in calls[-2:]] == ["vdl_42"] * 2 else "waiting"
            return httpx.Response(200, json={"success": True, "data": {"status": "done", "job_id": "vdl_42", "upload": {"state": state}}, "credits_used": 3})
        if cap == "video-download" and params.get("job_id") == "vdl_42":
            return httpx.Response(200, json={"success": True, "data": {"status": "done", "job_id": "vdl_42", "download_url": "https://cdn.example/v.mp4"}, "credits_used": 3})
        return httpx.Response(200, json={"success": True, "data": {"ok": True}, "credits_used": 1})

    client = Suprsonic("omk_test_key", transport=httpx.MockTransport(handler))

    info = client.video_info("https://www.youtube.com/watch?v=jNQXAC9IVRw")
    assert info.success is True

    caps = client.video_info(
        "https://www.youtube.com/watch?v=jNQXAC9IVRw",
        captions="original",
        caption_times=True,
    )
    assert caps.success is True
    assert any(
        c["capability"] == "video-info"
        and c["params"].get("captions") == "original"
        and c["params"].get("caption_times") is True
        for c in calls
    )

    chan = client.video_info("https://www.tiktok.com/@nasa", max_videos=50)
    assert chan.success is True
    assert any(
        c["capability"] == "video-info" and c["params"].get("max_videos") == 50
        for c in calls
    )

    watch = client.video_watch("https://www.youtube.com/watch?v=jNQXAC9IVRw", start_seconds=30, end_seconds=90, frames=12)
    assert watch.success is True
    assert "included_only" not in calls[-1]["params"]
    client.video_watch("https://www.youtube.com/watch?v=jNQXAC9IVRw", start_seconds=30, end_seconds=90,
                       frame_times=[31.2], included_only=True)
    assert calls[-1]["params"]["included_only"] is True and calls[-1]["params"]["frame_times"] == [31.2]
    assert any(
        c["capability"] == "video-watch"
        and c["params"].get("start_seconds") == 30
        and c["params"].get("end_seconds") == 90
        and c["params"].get("frames") == 12
        for c in calls
    )

    dl = client.video_download("https://www.youtube.com/watch?v=jNQXAC9IVRw", quality="720", format="mp4", wait=True, poll_interval=0.0, max_wait=5.0)
    assert dl.success is True and dl.data is not None and dl.data["download_url"] == "https://cdn.example/v.mp4"

    client.video_download("https://www.youtube.com/watch?v=jNQXAC9IVRw", start_seconds=0, end_seconds=9.5, wait=True, poll_interval=0.0)
    part = next(c["params"] for c in calls if c["capability"] == "video-download" and "end_seconds" in c["params"])
    assert (part["start_seconds"], part["end_seconds"]) == (0, 9.5)

    before = len(calls)
    pending = client.video_download("https://example.com/v", format="m4a", background=True)
    assert pending.data and pending.data["job_id"] == "vdl_42" and pending.credits_used == 0
    ready = client.video_download(job_id=pending.data["job_id"], background=True)
    assert ready.data and ready.data["download_url"]
    assert [c["params"]["background"] for c in calls[before:]] == [True, True]
    before = len(calls)
    client.video_download("https://example.com/v", background=True, wait=True, poll_interval=0)
    assert [c["params"]["background"] for c in calls[before:]] == [True, True]

    # Asked for with a webhook_url, the file is sent there: one call, never waited for.
    before = len(calls)
    client.video_download("https://www.youtube.com/watch?v=jNQXAC9IVRw", webhook_url="https://api.example.com/hooks/video", wait=True)
    assert [c["params"].get("webhook_url") for c in calls[before:]] == ["https://api.example.com/hooks/video"]

    # Sent to the caller's own storage, it is waited for until the file has arrived there.
    before = len(calls)
    put = "https://bucket.example.com/v.mp4?signature=1"
    saved = client.video_download("https://example.com/v", upload_url=put, upload_headers={"x-tag": "a"}, wait=True, poll_interval=0)
    assert saved.data and saved.data["upload"]["state"] == "delivered"
    assert calls[before]["params"]["upload_url"] == put and calls[before]["params"]["upload_headers"] == {"x-tag": "a"}
    assert [c["params"].get("job_id") for c in calls[before:]] == [None, "vdl_42", "vdl_42"]

    maps = client.google_maps("coffee shops in Austin", ll="@30.2672,-97.7431,13z")
    reviews = client.google_maps_reviews("ChIJN1t_tDeuEmsRUsoyG83frY4", sort_by="newest")
    assert maps.success is True and reviews.success is True
    assert any(c["capability"] == "search" and c["params"]["vertical"] == "maps" for c in calls)
    assert any(c["capability"] == "search" and c["params"]["vertical"] == "reviews" for c in calls)
    client.close()


@pytest.mark.asyncio
async def test_async_video_download_polling() -> None:
    requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        payload = json.loads(request.content.decode("utf-8"))
        requests.append(payload["params"])
        if payload.get("params", {}).get("job_id") == "vdl_async":
            return httpx.Response(200, json={"success": True, "data": {"status": "done", "download_url": "https://cdn.example/a.mp3"}, "credits_used": 2})
        return httpx.Response(200, json={"success": True, "data": {"status": "processing", "job_id": "vdl_async"}, "credits_used": 0})

    async with AsyncSuprsonic("omk_async_key", transport=httpx.MockTransport(handler)) as client:
        dl = await client.video_download("https://www.youtube.com/watch?v=jNQXAC9IVRw", format="mp3", wait=True, poll_interval=0.0, max_wait=5.0)
        assert dl.success is True and dl.data is not None and dl.data["download_url"] == "https://cdn.example/a.mp3"

        assert all("background" not in p for p in requests)
        pending = await client.video_download("https://example.com/v", background=True)
        assert pending.data and pending.data["job_id"] == "vdl_async"
        done = await client.video_download(job_id="vdl_async", background=True)
        assert done.credits_used == 2 and requests[-1]["background"] is True
        await client.video_download("https://example.com/v", background=True, wait=True, poll_interval=0)
        assert len(requests) == 6 and all(p["background"] for p in requests[2:])

        caps = await client.video_info("https://www.tiktok.com/@nasa/video/7722259756647288077", captions="original", caption_times=True)
        assert caps.success is True
        watch = await client.video_watch("https://www.youtube.com/watch?v=jNQXAC9IVRw", end_seconds=60,
                                         frame_times=[5.25], included_only=True)
        assert watch.success is True
        assert requests[-1]["included_only"] is True and requests[-1]["frame_times"] == [5.25]


def test_make_tool_functions_includes_video_and_subtitle_tools() -> None:
    import json
    from suprsonic.integrations import make_tool_functions

    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        seen.append(payload)
        cap = payload.get("capability")
        if cap == "video-download":
            return httpx.Response(200, json={"success": True, "data": {"status": "done", "download_url": "https://cdn.example/reel.mp4"}, "credits_used": 3})
        if cap == "video-watch":
            return httpx.Response(200, json={"success": True, "data": {"title": "Demo", "transcript": "Hello"}, "credits_used": 5})
        if cap == "video-info":
            return httpx.Response(200, json={"success": True, "data": {"title": "Demo", "captions": {"transcript": "Hi"}}, "credits_used": 1})
        if cap == "subtitle":
            return httpx.Response(200, json={"success": True, "data": {"srt": "1\n00:00:00,000 --> 00:00:02,000\nHi"}, "credits_used": 2})
        return httpx.Response(200, json={"success": True, "data": {"ok": True}, "credits_used": 1})

    client = Suprsonic("omk_test_key", transport=httpx.MockTransport(handler))

    tools = make_tool_functions(client=client)
    assert len(tools) == 15
    for name in ("suprsonic_video_download", "suprsonic_video_watch", "suprsonic_video_info", "suprsonic_subtitle"):
        assert name in tools

    dl_out = json.loads(tools["suprsonic_video_download"]("https://www.instagram.com/reel/abc/", format="mp4", quality="720"))
    assert dl_out["download_url"] == "https://cdn.example/reel.mp4"

    watch_out = json.loads(tools["suprsonic_video_watch"]("https://www.youtube.com/watch?v=jNQXAC9IVRw",
                                                        end_seconds=60, included_only=True, frame_times=[17]))
    assert seen[-1]["params"]["included_only"] is True and seen[-1]["params"]["frame_times"] == [17]
    assert watch_out["transcript"] == "Hello"

    info_out = json.loads(tools["suprsonic_video_info"]("https://www.youtube.com/watch?v=jNQXAC9IVRw", captions="original"))
    assert info_out["captions"]["transcript"] == "Hi"

    sub_out = json.loads(tools["suprsonic_subtitle"]("https://www.instagram.com/reel/abc/", format="srt"))
    assert "00:00:00,000" in sub_out["srt"]
    client.close()


def test_a_question_about_a_video_waits_until_it_is_answered() -> None:
    import json

    asked: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(json.loads(request.content)["params"])
        done = "source_job_id" in asked[-1]
        data = {"status": "done", "answer": "He likes their trunks [0:05].", "moments": []} if done else {
            "status": "processing", "source_job_id": "vdl_7", "retry_after_seconds": 0.01}
        return httpx.Response(200, json={"success": True, "data": data, "credits_used": 5 if done else 0})

    client = Suprsonic("omk_test_key", transport=httpx.MockTransport(handler))
    url = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
    pending = client.video_watch(url, question="What does he like?")
    assert pending.data and pending.data["status"] == "processing"
    asked.clear()
    result = client.video_watch(url, question="What does he like?", wait=True)
    assert result.data and result.data["answer"].startswith("He likes") and result.credits_used == 5
    assert [("source_job_id" in params, params["question"]) for params in asked] == [
        (False, "What does he like?"), (True, "What does he like?")]


def test_account_unwraps_live_envelope_and_usage_reconcile_helpers() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/account":
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "email": "live@example.com",
                        "plan": "Free",
                        "credits": 5,
                        "balance_usd": 0.0,
                        "billing_proof": {"calls_succeeded": 4, "calls_failed": 3, "credits_charged": 20, "failed_credits_charged": 0},
                        "topup_url": "https://suprsonic.ai/api/subscription/pack-pay/signed",
                    },
                    "credits_used": 0,
                },
            )
        if request.url.path == "/v1/usage":
            return httpx.Response(
                200,
                json={"success": True, "data": {"summary": {"calls_succeeded": 4, "calls_failed": 3, "failed_credits_charged": 0}}, "credits_used": 0},
            )
        if request.url.path == "/v1/usage/reconcile":
            return httpx.Response(
                200,
                json={"success": True, "data": {"matched": True, "unbilled_failures": 3}, "credits_used": 0},
            )
        return httpx.Response(404)

    client = Suprsonic("omk_test_key", transport=httpx.MockTransport(handler))
    acct = client.account()
    assert acct["email"] == "live@example.com"
    assert acct["credits"] == 5
    assert acct["billing_proof"]["failed_credits_charged"] == 0
    assert acct["topup_url"].endswith("/signed")

    usage = client.usage(days=14)
    assert usage["summary"]["failed_credits_charged"] == 0

    rec = client.reconcile({"delivered": []})
    assert rec["matched"] is True
    client.close()


@pytest.mark.asyncio
async def test_topup_uses_same_terms_and_error_for_sync_and_async_clients() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and request.url.path == "/v1/account/topup"
        assert request.url.params["source"] == "job"
        if request.url.params["pack"] == "dev":
            return httpx.Response(200, json={"success": True, "data": {"selected_offer": {"id": "dev_29"}}})
        return httpx.Response(422, json={"detail": "Offer unavailable"})

    with Suprsonic("omk_test", transport=httpx.MockTransport(respond)) as client:
        assert client.topup("dev", source="job") == {"selected_offer": {"id": "dev_29"}}
        with pytest.raises(SuprsonicError, match="Offer unavailable"):
            client.topup("trial", source="job")
    async with AsyncSuprsonic("omk_test", transport=httpx.MockTransport(respond)) as async_client:
        assert await async_client.topup("dev", source="job") == {"selected_offer": {"id": "dev_29"}}
        with pytest.raises(SuprsonicError, match="Offer unavailable"):
            await async_client.topup("trial", source="job")
