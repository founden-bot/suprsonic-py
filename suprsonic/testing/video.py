"""One worker for the simulated handoff and an explicitly authorized live MP4 download."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from threading import Event
from typing import Any
from urllib.parse import urlencode

import httpx

from suprsonic import Suprsonic, SuprsonicError

from . import _KEY, _video_fixture
from .server import video_server


def _collect(client: Suprsonic, request: dict[str, Any], start_key: str, output: Path, *, simulated: bool) -> int:
    result = client.run(**request, idempotency_key=start_key).raise_for_status()
    data = result.data or {}
    deadline = time.monotonic() + 120
    while data.get("status") == "processing":
        print(f"Processing job {data['job_id']}. {result.credits_used} credits on this response.", flush=True)
        delay = 0 if simulated else float(data.get("retry_after_seconds") or 3)
        if time.monotonic() + delay > deadline:
            print("Still processing. Check this job_id without the start key to collect it.")
            return 2
        time.sleep(delay)
        result = client.run(request["capability"], job_id=data["job_id"], background=True).raise_for_status()
        data = result.data or {}
    if data.get("status") != "done" or not data.get("download_url"):
        raise ValueError("Expected a completed job and a download_url.")
    print(f"Job {data['job_id']} returned {result.credits_used} {'simulated ' if simulated else ''}credits used.")
    # Use a separate request. The API key must never accompany a file link.
    with httpx.stream("GET", data["download_url"], timeout=120, follow_redirects=not simulated,
                      trust_env=not simulated) as response:
        response.raise_for_status()
        with output.open("xb") as target:
            try:
                for chunk in response.iter_bytes():
                    target.write(chunk)
                if target.tell() == 0:
                    raise ValueError("The file was empty.")
            except BaseException:
                target.close()
                output.unlink(missing_ok=True)
                raise
    print(f"Saved {output.stat().st_size} bytes to {output}.")
    return 0


def _run(args: argparse.Namespace) -> int:
    start = _video_fixture()["requests"]["start"]
    if args.url:
        start["params"]["url"] = args.url
    request = {"capability": start["capability"], **start["params"]}
    if not (args.check or args.live):
        print("SIMULATED. Local HTTP only. No account or credits used.")
        with video_server(args.scenario) as base, Suprsonic(
            _KEY, base_url=base, transport=httpx.HTTPTransport(trust_env=False),
        ) as client:
            return _collect(client, request, "test-start", args.output, simulated=True)

    with Suprsonic(max_credits=args.max_credits, max_cost_usd=0, client_name="suprsonic-video-check") as client:
        result = client.validate(**request).raise_for_status()
        data = result.data or {}
        if data.get("validated") is not True or data.get("executed") is not False or result.credits_used != 0:
            raise ValueError("No validation receipt. Stopping before execution.")
        funding = data["funding"]
        print("Checked the request for free. " + funding["summary"])
        if funding["status"] != "covered":
            if funding.get("offer"):
                # A signed checkout link is private. Direct terminal users to the same pack after sign-in.
                query = urlencode({"buy_pack": funding["offer"]["id"], "utm_source": "python-sdk",
                                   "utm_campaign": "integration_test"})
                print("Review this option at https://suprsonic.ai/get-api-key?" + query)
            return 1
        if args.check:
            print("No video requested. To spend credits, use --live with --max-credits and --start-key.")
            return 0
        estimate = data["estimate"]
        if estimate["max_usd"] != 0 or estimate["max_credits"] is None or estimate["max_credits"] > args.max_credits:
            raise ValueError("The estimated charge is outside your approval. Stopping.")
        print(f"LIVE. Requesting one MP4 with a limit of {args.max_credits} credits.", flush=True)
        return _collect(client, request, args.start_key, args.output, simulated=False)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m suprsonic.testing", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Run a local test server for one simulated job.", allow_abbrev=False)
    serve.add_argument("--port", type=int, default=0, help="Local port. By default the OS chooses a free one.")
    video = commands.add_parser("video", help="Test the MP4 worker locally, check a request or explicitly run it.",
                                allow_abbrev=False)
    scenarios = list(_video_fixture()["scenarios"])
    for command in (serve, video):
        command.add_argument("--scenario", choices=scenarios, default="done")
    video.add_argument("--url", help="Source URL. Simulated locally unless --check or --live is specified.")
    video.add_argument("--output", type=Path, default=Path("example.mp4"))
    mode = video.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Validate the named request and estimate cost online for free.")
    mode.add_argument("--live", action="store_true", help="Validate, then make one billable request if covered.")
    video.add_argument("--max-credits", type=int, help="Maximum credits per call. Required for --live.")
    video.add_argument("--start-key", help="Unique Idempotency-Key for the start. Reuse it only for the same task.")
    args = parser.parse_args(argv)
    try:
        if args.command == "serve":
            with video_server(args.scenario, port=args.port) as base:
                print(f"SIMULATED {args.scenario}. Base URL {base} | Authorization: Bearer {_KEY}", flush=True)
                print("One background MP4 job. Stop with Ctrl+C.", flush=True)
                Event().wait()
                return 0
        if (args.check or args.live) and (not args.url or not args.url.strip() or args.scenario != "done"):
            parser.error("Use --url with a real source and omit --scenario for online requests.")
        if args.live and (not (args.start_key or "").strip() or args.max_credits is None):
            parser.error("--live requires --max-credits and a unique --start-key.")
        if not args.check and (args.output.exists() or not args.output.parent.is_dir()):
            parser.error("Choose an unused output filename in an existing directory.")
        return _run(args)
    except KeyboardInterrupt:
        return 130
    except SuprsonicError as exc:
        print(f"HTTP {exc.status} {exc.code or exc.title}. {exc}", file=sys.stderr)
    except httpx.HTTPError as exc:
        print(f"{type(exc).__name__}. Check your connection. Reuse the same start key for a retry.", file=sys.stderr)
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
    return 1
