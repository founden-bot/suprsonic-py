"""Public HTTP example, with real loopback sockets and an isolated transport for the paid handoff."""
import json
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest

from suprsonic import AsyncSuprsonic, Suprsonic
from suprsonic.testing import video
from suprsonic.testing.server import video_server

START = {"capability": "video-download", "params": {"url": "https://source.invalid/demo", "background": True}}
AUTH = {"Authorization": "Bearer simulated"}


def test_corrections_replay_collection_and_actual_file():
    with video_server() as base, httpx.Client(base_url=base, trust_env=False) as http:
        assert base.startswith("http://127.0.0.1:")
        assert http.get("/simulated.mp4").status_code == 404
        assert http.post("/v1/agent", json=START).status_code == 401
        http.headers.update(AUTH)
        assert http.post("/v1/agent", headers={"Host": "other.invalid"}, json=START).status_code == 404
        assert http.post("/v1/agent", content=b"{", headers={"Content-Type": "application/json"}).status_code == 400
        assert http.post("/v1/agent", json={"capability": "other"}).status_code == 400
        wrong = http.post("/v1/agent", json={**START, "params": {"url": "source"}})
        assert "background=true" in wrong.json()["error"]["message"]
        key = {"Idempotency-Key": "start-1"}
        first = http.post("/v1/agent", json=START, headers=key)
        assert first.headers["X-Suprsonic-Simulation"] == "true"
        assert first.json()["credits_used"] == 0
        repeat = http.post("/v1/agent", json=START, headers=key)
        assert repeat.json() == first.json() and repeat.headers["Idempotent-Replayed"] == "true"
        check = {"job_id": first.json()["data"]["job_id"], "background": True}
        blocked = http.post("/v1/agent", json={**START, "params": check}, headers=key)
        assert blocked.status_code == 422 and "Idempotency-Key" in blocked.json()["error"]["message"]
        assert http.post("/v1/video/download", json={**check, "job_id": "wrong"}).status_code == 422

        def collect(_):
            return http.post("/v1/video/download", json=check).json()

        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(collect, range(2)))
        assert sorted(r["credits_used"] for r in responses) == [0, 3]
        url = responses[0]["data"]["download_url"]
        assert url.startswith(base + "/")
        file = httpx.get(url, trust_env=False)
        assert file.headers["Content-Type"] == "video/mp4" and file.content[4:8] == b"ftyp"


@pytest.mark.parametrize("scenario,status", [("video_private", 422), ("insufficient_credits", 402)])
def test_own_worker_receives_the_refusal(scenario, status):
    with video_server(scenario) as base, Suprsonic("simulated", base, transport=httpx.HTTPTransport()) as api:
        result = api.video_download("https://source.invalid/mine", background=True, wait=True, poll_interval=0)
        assert not result.success and result.error and result.error["status"] == status
        assert result.credits_used == 0
        assert httpx.get(base + "/simulated.mp4", trust_env=False).status_code == 404


def test_offline_worker_ignores_saved_key_and_does_not_replace_files(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPRSONIC_API_KEY", "wrong")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    out = tmp_path / "import.mp4"
    assert video.main(["video", "--output", str(out)]) == 0
    before = out.read_bytes()
    assert before[4:8] == b"ftyp"
    with pytest.raises(SystemExit):
        video.main(["video", "--output", str(out)])
    assert out.read_bytes() == before


def test_live_requires_explicit_approval_and_a_fresh_validation(monkeypatch, tmp_path, capsys):
    requests = []
    receipt: dict[str, Any] = {"validated": True, "executed": False, "estimate": {"max_credits": 3, "max_usd": 0},
               "funding": {"status": "covered", "summary": "Covered."}}

    def handle(request):
        requests.append(request)
        if request.url.path == "/v1/agent/validate":
            return httpx.Response(200, json={"success": True, "data": receipt, "credits_used": 0})
        return httpx.Response(422, json={"success": False, "error": {"status": 422, "code": "video_private"}})

    monkeypatch.setattr(video, "Suprsonic", lambda **kw: Suprsonic("test", transport=httpx.MockTransport(handle), **kw))
    args = ["video", "--url", "https://source.invalid/test", "--output", str(tmp_path / "first.mp4")]
    for extra in (["--live"], ["--liv", "--start-key", "example", "--max-credits", "3"], ["--live", "--max-credits", "3"]):
        with pytest.raises(SystemExit):
            video.main(args + extra)
    assert not requests
    assert video.main(args + ["--check"]) == 0
    live = args + ["--live", "--start-key", "example", "--max-credits"]
    assert video.main(live + ["2"]) == 1
    receipt["funding"] = {"status": "short", "summary": "Short", "offer": {"id": "test", "url": "PRIVATE_PAYMENT"}}
    assert video.main(live + ["3"]) == 1
    assert "PRIVATE_PAYMENT" not in capsys.readouterr().out
    receipt["funding"] = {"status": "covered", "summary": "Covered."}
    assert video.main(live + ["3"]) == 1
    assert "video_private" in capsys.readouterr().err
    assert [r.url.path for r in requests] == ["/v1/agent/validate"] * 4 + ["/v1/agent"]
    assert requests[-1].content == requests[-2].content
    assert requests[-1].headers["Idempotency-Key"] == "example"
    assert all("Idempotency-Key" not in r.headers for r in requests[:-1])
    assert all(r.headers["X-Suprsonic-Max-Cost-Usd"] == "0" for r in requests)
    assert requests[-1].headers["X-Suprsonic-Max-Credits"] == "3"


@pytest.mark.asyncio
async def test_async_client_and_zero_limits():
    def handle(request):
        assert request.url.path == "/v1/agent/validate" and json.loads(request.content) == START
        assert request.headers["X-Suprsonic-Max-Credits"] == "0"
        assert request.headers["X-Suprsonic-Max-Cost-Usd"] == "0"
        return httpx.Response(200, json={"success": True, "credits_used": 0})

    async with AsyncSuprsonic("test", max_credits=0, max_cost_usd=0, transport=httpx.MockTransport(handle)) as api:
        assert (await api.validate("video-download", url="https://source.invalid/demo", background=True)).success
    with pytest.raises(ValueError):
        Suprsonic("test", max_credits=-1)
    with pytest.raises(ValueError):
        AsyncSuprsonic("test", max_cost_usd=float("nan"))
