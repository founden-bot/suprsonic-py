"""One background MP4 job per loopback server. This module has no upstream client or live fallback."""
from __future__ import annotations

import json
from contextlib import contextmanager
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from threading import Lock, Thread
from typing import Any, Iterator

from . import _KEY, _video_fixture


class _Job:
    def __init__(self, outcome: str):
        self.fixture = _video_fixture()
        self.steps = self.fixture["scenarios"][outcome]
        self.sample = files(__package__).joinpath("simulated.mp4").read_bytes()
        self.started = False
        self.start_key: str | None = None
        self.start_body: dict | None = None
        self.collected = False
        self.lock = Lock()

    def reply(self, name: str, origin: str) -> tuple[int, dict, bool]:
        response = deepcopy(self.fixture["responses"][name])
        body = response["body"]
        if name == "processing":
            body["data"]["retry_after_seconds"] = 0
        if name == "done":
            body["data"].update(download_url=origin + "/simulated.mp4", duration_seconds=2,
                                filesize_mb=len(self.sample) / 1_000_000, thumbnail_url=None)
            if self.collected:
                body["credits_used"] = 0
            self.collected = True
        return response["status"], body, False

    def problem(self, status: int, detail: str) -> tuple[int, dict, bool]:
        body = deepcopy(self.fixture["responses"]["video_private"]["body"])
        body["metadata"]["request_id"] = "req_simulated_invalid"
        body["error"] = {"status": status, "title": "Simulated request failed", "detail": detail,
                         "message": detail, "is_retriable": False, "error_category": "permanent"}
        return status, body, False

    def call(self, sent: Any, key: str | None, origin: str) -> tuple[int, dict, bool]:
        """The caller holds the lock from the start comparison through delivery."""
        start = self.fixture["requests"]["start"]
        if not isinstance(sent, dict) or sent.get("capability") != start["capability"] or not isinstance(sent.get("params"), dict):
            return self.problem(400, "Send capability video-download and a params object.")
        params = sent["params"]
        if self.started and key and key == self.start_key:
            if sent != self.start_body:
                return self.problem(422, "This Idempotency-Key already started a job. Omit it on a job_id check.")
            status, body, _ = self.reply(self.steps[0][1], origin)
            return status, body, True
        if params.get("background") is not True:
            return self.problem(400, "Send background=true on the start and each job_id check.")
        for field in ("format", "quality"):
            if field in params and params[field] != start["params"][field]:
                return self.problem(400, f"The local fixture expects {field}={start['params'][field]}.")
        if "job_id" in params:
            if params.keys() - {"job_id", "background", "quality", "format"}:
                return self.problem(400, "Check the job with job_id instead of url or delivery options.")
            if not self.started or params["job_id"] != self.fixture["requests"]["poll"]["params"]["job_id"]:
                return self.problem(422, "Use the job_id this server returned when you started the download.")
            return self.reply(self.steps[1][1], origin)
        if params.keys() - start["params"].keys() or not isinstance(params.get("url"), str) or not params["url"].strip():
            return self.problem(400, "Send a video url. This simulation supports whole background MP4 files only.")
        if self.started and self.start_body != sent:
            return self.problem(409, "This server holds one job. Start a new test server for a different request.")
        answer = self.reply(self.steps[0][1], origin)
        if answer[0] == 200 and not self.started:
            self.started, self.start_key, self.start_body = True, key, sent
        return answer


@contextmanager
def video_server(outcome: str = "done", *, port: int = 0) -> Iterator[str]:
    """Yield the base URL for an isolated test. Only the literal key 'simulated' works."""
    job = _Job(outcome)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass  # URLs and credentials never belong in the test log.

        def setup(self) -> None:
            super().setup()
            self.connection.settimeout(10)

        def send_bytes(self, status: int, raw: bytes, kind: str, headers: dict[str, str]) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Suprsonic-Simulation", "true")
            self.send_header("Cache-Control", "no-store")
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(raw)

        def answer(self, result: tuple[int, dict, bool]) -> None:
            status, body, replayed = result
            headers = {"X-Credits-Used": str(body["credits_used"]), "X-Request-Id": body["metadata"]["request_id"]}
            if replayed:
                headers["Idempotent-Replayed"] = "true"
            self.send_bytes(status, json.dumps(body).encode(), "application/json", headers)

        def do_GET(self) -> None:
            if self.headers.get("Host") != host or self.path != "/simulated.mp4" or not job.collected:
                return self.answer(job.problem(404, "Collect the completed job first."))
            self.send_bytes(200, job.sample, "video/mp4", {})

        def do_POST(self) -> None:
            if self.headers.get("Host") != host or self.path not in (job.fixture["path"], "/v1/video/download"):
                return self.answer(job.problem(404, "Use POST /v1/agent or /v1/video/download on the printed local URL."))
            if self.headers.get("Authorization") != "Bearer " + _KEY:
                return self.answer(job.problem(401, "Set Authorization to Bearer simulated. Keep live keys out of tests."))
            if self.headers.get_content_type() != "application/json":
                return self.answer(job.problem(415, "Send Content-Type application/json."))
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 65536 or self.headers.get("Transfer-Encoding"):
                    return self.answer(job.problem(400, "Send a JSON request with a Content-Length of 1 to 65536 bytes."))
                sent = json.loads(self.rfile.read(size))
            except (ValueError, RecursionError):
                return self.answer(job.problem(400, "Send valid JSON."))
            if self.path == "/v1/video/download":
                sent = {"capability": "video-download", "params": sent}
            with job.lock:
                response = job.call(sent, self.headers.get("Idempotency-Key"), origin)
            self.answer(response)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        origin = "http://" + host
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield origin
        finally:
            server.shutdown()
            thread.join()
