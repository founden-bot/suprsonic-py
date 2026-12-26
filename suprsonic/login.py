"""``suprsonic login``: connect this machine to a Suprsonic account, with nothing to copy.

It shows one link. Once you open it, sign in or make an account, and allow it, this program receives a key by itself and
keeps it in ``~/.config/suprsonic/key``, readable by you alone. The SDK, the yt-dlp plugin and our other command-line
tools read it there whenever ``SUPRSONIC_API_KEY`` is not set. A coding agent can run it too: it shows you the link.

    suprsonic login      connect (works over SSH and in a container: open the link on any device)
    suprsonic status     the account behind the key, and what is left on it
    suprsonic logout     forget the key on this machine
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from suprsonic._version import __version__

BASE_URL = "https://suprsonic.ai"
GRANT_TYPE = "urn:ietf:params:oauth:grant-type:device_code"
AGENT = {"User-Agent": f"suprsonic-python/{__version__}"}


class SignInError(Exception):
    """The sign-in ended without a key; its text says why."""


def key_file() -> Path:
    """Where the key of this machine is kept, for every Suprsonic tool on it."""
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "suprsonic" / "key"


def saved_key() -> str:
    """The key an earlier sign-in left on this machine, or an empty string."""
    try:
        return key_file().read_text(encoding="utf-8").strip()
    except (OSError, ValueError, RuntimeError):  # none, one that is no text, or a user without a home
        return ""


def save_key(key: str) -> Path:
    path = key_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(f"key.{os.getpid()}")
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
        file.write(key + "\n")
    os.replace(new, path)
    return path


def sign_in(
    program: str,
    say: Callable[[str], None],
    *,
    base_url: str = BASE_URL,
    client: httpx.Client | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Show the link through ``say``, wait until the person allowed it, and return the key.

    ``program`` is what the person reads as the one asking, and what their key is named after."""
    http = client or httpx.Client(timeout=30, headers=AGENT)
    try:
        try:
            started = http.post(f"{base_url}/v1/oauth/device", data={"client_id": program})
            asked: dict[str, Any] = started.json()
        except (httpx.HTTPError, ValueError) as error:
            raise SignInError(f"Suprsonic could not be reached: {error}") from error
        if started.status_code != 200:
            raise SignInError(str(asked.get("error_description") or f"Suprsonic answered HTTP {started.status_code}"))
        say(f"Open this link on any device and allow it:\n\n  {asked['verification_uri_complete']}\n\n"
            f"It shows the code {asked['user_code']}. A new account gets free credits, no card.\n"
            f"Waiting for you, {asked['expires_in'] // 60} minutes at most.")
        pause, until = float(asked.get("interval") or 5), time.monotonic() + asked["expires_in"]
        while time.monotonic() < until:
            sleep(pause)
            try:
                answer: dict[str, Any] = http.post(
                    asked["token_endpoint"], data={"grant_type": GRANT_TYPE, "device_code": asked["device_code"]}).json()
            except (httpx.HTTPError, ValueError):
                continue  # a dropped connection while a person signs in is no answer
            if answer.get("access_token"):
                return str(answer["access_token"])
            if answer.get("error") == "slow_down":
                pause += 5
            elif answer.get("error") in ("access_denied", "expired_token", "invalid_grant"):
                raise SignInError(str(answer.get("error_description") or answer["error"]))
        raise SignInError("Nobody allowed it in time. Run it again for a new link.")
    finally:
        if client is None:
            http.close()


def _account(key: str) -> dict[str, Any] | None:
    """The account a key opens, None when it opens none."""
    answer = httpx.get(f"{BASE_URL}/v1/account", headers={"Authorization": f"Bearer {key}", **AGENT}, timeout=30)
    if answer.status_code in (401, 403):
        return None
    answer.raise_for_status()
    return answer.json().get("data") or {}


def _told(account: dict[str, Any]) -> str:
    said = f"{account.get('email') or 'your account'}: {account.get('credits', 0):,} credits left, {account.get('plan')} plan"
    return f"{said}. More credits: {BASE_URL}/plans"


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="suprsonic", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("login", "status", "logout"))
    parser.add_argument("--name", default="suprsonic", help="the program that will use the key, as your account lists it")
    told = parser.parse_args(arguments)

    def say(line: str) -> None:
        print(line, flush=True)

    if told.command == "logout":
        had = key_file().exists()
        key_file().unlink(missing_ok=True)
        say(f"Signed out on this machine. To end the key itself, revoke it at {BASE_URL}/app/api" if had
            else "No key was saved on this machine.")
        return 0

    given = (os.environ.get("SUPRSONIC_API_KEY") or "").strip()
    try:
        if told.command == "status":
            key = given or saved_key()
            account = _account(key) if key else None
            if account is None:
                say("The key on this machine opens no account. Run: suprsonic login" if key else "Not signed in. Run: suprsonic login")
                return 1
            say(_told(account) + f"\nKey: {'SUPRSONIC_API_KEY' if given else key_file()}")
            return 0
        key = sign_in(told.name, say)
        place = save_key(key)
        say(f"\nSigned in. {_told(_account(key) or {})}\nThe key is in {place}: Suprsonic's tools read it there.")
        say("For your own code: export SUPRSONIC_API_KEY=\"$(cat " + str(place) + ")\"")
        if given:
            say("SUPRSONIC_API_KEY is also set in this shell, and goes before it.")
        return 0
    except KeyboardInterrupt:
        say("\nStopped. No key was made.")
        return 130
    except (SignInError, httpx.HTTPError, OSError) as error:
        say(f"Not signed in: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
