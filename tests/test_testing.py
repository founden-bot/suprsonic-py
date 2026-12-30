"""Public offline tests run with no socket, user key or extra dependency."""

import asyncio
import json
import socket

import httpx
import pytest

from suprsonic import AsyncSuprsonic, Suprsonic, SuprsonicError
from suprsonic.testing import VideoDownload
from suprsonic.testing.__main__ import SimulatedVideoTests  # noqa: F401 (collected by pytest)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("the test client tried to use a real connection or saved login")

    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr("suprsonic.client.saved_key", forbidden)
    monkeypatch.setenv("SUPRSONIC_API_KEY", "ambient-key-ignored")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:8080")


def test_manual_collection_and_independent_runs():
    case = VideoDownload(url="https://example.invalid/another", idempotency_key="import-7")
    for _ in range(2):
        with case.client() as api:
            job = api.video_download(case.url, background=True, idempotency_key="import-7")
            assert job.data and job.data["status"] == "processing" and job.credits_used == 0
            ready = api.video_download(job_id=job.data["job_id"], background=True)
            assert ready.data and ready.data["job_id"] == job.data["job_id"]
            assert ready.request_id == "req_simulated_done" and ready.provider is None
            assert ready.data["download_url"].endswith(".invalid/simulated.mp4")
            assert ready.credits_used == 3


@pytest.mark.asyncio
async def test_async_concurrent_clients_and_raise_on_error():
    case = VideoDownload("video_private", idempotency_key="import-9")

    async def run():
        async with case.async_client(raise_on_error=True) as api:
            with pytest.raises(SuprsonicError) as caught:
                await api.video_download(case.url, wait=True, background=True, poll_interval=0, idempotency_key="import-9")
            assert (caught.value.status, caught.value.code, caught.value.is_retriable) == (422, "video_private", False)

    await asyncio.gather(run(), run())
    refused = VideoDownload("insufficient_credits")
    async with refused.async_client() as api:
        result = await api.video_download(refused.url, background=True, wait=True)
        assert not result.success and result.data is None and result.credits_used == 0
        assert result.error and result.error["status"] == 402 and result.error["error_category"] == "billing"
        assert result.error["payment_url"] == "https://account.invalid/credits"


def test_rejects_mismatches_and_incomplete_sequences():
    case = VideoDownload()
    with pytest.raises(AssertionError, match="expected start"):
        with case.client():
            pass
    with pytest.raises(AssertionError, match="expected poll"):
        with case.client() as api:
            api.video_download(case.url, background=True)
    with pytest.raises(AssertionError, match="wrong start"):
        with case.client() as api:
            api.video_download("https://wrong.invalid/file", background=True)
    with pytest.raises(AssertionError, match="wrong poll"):
        with case.client() as api:
            api.video_download(case.url, background=True)
            api.video_download(job_id="unrelated", background=True)
    with pytest.raises(AssertionError, match="Idempotency-Key on poll"):
        with VideoDownload(idempotency_key="start").client() as api:
            job = api.video_download(case.url, background=True, idempotency_key="start")
            assert job.data
            api.video_download(job_id=job.data["job_id"], background=True, idempotency_key="start")
    with pytest.raises(AssertionError, match="expected POST /v1/agent"):
        with case.client() as api:
            api.account()
    with pytest.raises(AssertionError, match="extra request"):
        with case.client() as api:
            api.video_download(case.url, background=True, wait=True, poll_interval=0)
            with pytest.raises(AssertionError):  # even if the worker handles a transport failure
                api.video_download(case.url, background=True)


@pytest.mark.asyncio
async def test_injected_transport_receives_positional_and_keyword_calls():
    seen = []

    def echo(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"success": True, "data": {}})

    with Suprsonic("test", transport=httpx.MockTransport(echo)) as api:
        api.companies("example.invalid")
        api.companies(domain="example.invalid")
    async with AsyncSuprsonic("test", transport=httpx.MockTransport(echo)) as other:
        await other.companies("example.invalid")
        await other.companies(domain="example.invalid")
    assert seen == [{"capability": "companies", "params": {"domain": "example.invalid"}}] * 4
