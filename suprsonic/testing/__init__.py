"""Offline video integration tests. Run a complete example with python -m suprsonic.testing."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from importlib.resources import files
from typing import Literal, NoReturn

import httpx

from suprsonic.client import AsyncSuprsonic, Suprsonic

_ORIGIN = "https://suprsonic.invalid"
_KEY = "simulated"
Outcome = Literal["done", "video_private", "insufficient_credits"]


def _video_fixture() -> dict:
    return json.loads(files(__package__).joinpath("video-download.json").read_text(encoding="utf-8"))


class VideoDownload:
    """One simulated background MP4 download at 720p. Each context gets its own request sequence.

    Pass the client to the same function you use in production. Expect exactly one start and,
    except for a credit refusal, one job check. Set poll_interval=0 in tests to skip the delay.
    If your code sends an Idempotency-Key on the start, specify its expected value here.
    """

    def __init__(
        self, outcome: Outcome = "done", *, url: str | None = None, idempotency_key: str | None = None,
    ):
        self._fixture = _video_fixture()
        if outcome not in self._fixture["scenarios"]:
            raise ValueError(f"Unknown simulated video outcome: {outcome}")
        self._steps = self._fixture["scenarios"][outcome]
        start = self._fixture["requests"]["start"]["params"]
        if url is not None:
            start["url"] = url
        self.url: str = start["url"]
        self._key = idempotency_key

    @contextmanager
    def _transport(self) -> Iterator[httpx.MockTransport]:
        fixture = self._fixture
        pending = list(self._steps)
        mismatch: str | None = None

        def reject(reason: str) -> NoReturn:
            nonlocal mismatch
            mismatch = f"Simulated video download: {reason}"
            raise AssertionError(mismatch)

        def handle(request: httpx.Request) -> httpx.Response:
            if not pending:
                reject("unexpected extra request")
            step, reply = pending[0]
            if request.method != fixture["method"] or request.url != _ORIGIN + fixture["path"]:
                reject(f"expected {fixture['method']} {fixture['path']} for {step}")
            if request.headers.get("Authorization") != f"Bearer {_KEY}":
                reject("expected the simulated bearer token")
            if request.headers.get("Idempotency-Key") != (self._key if step == "start" else None):
                reject(f"unexpected Idempotency-Key on {step}")
            if request.headers.get("Content-Type", "").partition(";")[0] != "application/json":
                reject(f"expected JSON for {step}")
            try:
                sent = json.loads(request.content)
            except ValueError:
                reject(f"invalid JSON for {step}")
            expected = fixture["requests"][step]
            # An explicit video_download(job_id=...) includes the two SDK defaults. Automatic
            # polling omits them. The file format and quality were chosen on the start.
            if step == "poll" and isinstance(sent, dict) and isinstance(sent.get("params"), dict):
                for field in ("format", "quality"):
                    if sent["params"].get(field) == fixture["requests"]["start"]["params"][field]:
                        del sent["params"][field]
            # JSON comparison also distinguishes true from 1. Keep input values out of test logs.
            if json.dumps(sent, sort_keys=True) != json.dumps(expected, sort_keys=True):
                reject(f"wrong {step} body, expected video-download with {', '.join(expected['params'])}")
            pending.pop(0)
            response = fixture["responses"][reply]
            body = response["body"]
            return httpx.Response(response["status"], json=body, headers={
                "X-Request-Id": body["metadata"]["request_id"],
                "X-Credits-Used": str(body["credits_used"]),
                "X-Suprsonic-Simulation": "true",
            })

        yield httpx.MockTransport(handle)
        if mismatch:  # Even an application that catches the transport error cannot pass the test.
            raise AssertionError(mismatch)
        if pending:
            raise AssertionError(f"Simulated video download: expected {pending[0][0]} request was never sent")

    @contextmanager
    def client(self, *, raise_on_error: bool = False) -> Iterator[Suprsonic]:
        """Run a synchronous test without credentials, sockets or a live fallback."""
        with self._transport() as transport:
            with Suprsonic(_KEY, _ORIGIN, raise_on_error=raise_on_error, transport=transport) as client:
                yield client

    @asynccontextmanager
    async def async_client(self, *, raise_on_error: bool = False) -> AsyncIterator[AsyncSuprsonic]:
        """Run the same scenario with the asynchronous SDK."""
        with self._transport() as transport:
            async with AsyncSuprsonic(_KEY, _ORIGIN, raise_on_error=raise_on_error, transport=transport) as client:
                yield client
