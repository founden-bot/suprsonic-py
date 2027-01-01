"""``suprsonic login``: connect this machine to a Suprsonic account, with nothing to copy.

It shows one link. Once you open it, sign in or make an account, and allow it, this program receives a key by itself and
keeps it in ``~/.config/suprsonic/key``, readable by you alone. The SDK, the yt-dlp plugin and our other command-line
tools read it there whenever ``SUPRSONIC_API_KEY`` is not set. A coding agent can run it too: it shows you the link.

    suprsonic login      connect (works over SSH and in a container: open the link on any device)
    suprsonic status     the account behind the key, billing proof, and what is left on it
    suprsonic topup dev  review the Developer pack and get a private checkout link
    suprsonic usage      audit delivered calls vs charges (0 credits)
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


def _usage(key: str, days: int = 7) -> tuple[dict[str, Any] | None, str | None]:
    """Itemized usage ledger from GET /v1/usage (0 credits). Returns (data, plan_error)."""
    answer = httpx.get(
        f"{BASE_URL}/v1/usage",
        params={"days": days, "limit": 10},
        headers={"Authorization": f"Bearer {key}", **AGENT},
        timeout=30,
    )
    if answer.status_code == 401:
        return None, None
    if answer.status_code == 403:
        reason = "Extended API history requires Max."
        try:
            body = answer.json()
            if isinstance(body, dict):
                err = body.get("error")
                raw = (err.get("message") or err.get("title")) if isinstance(err, dict) else body.get("detail")
                if isinstance(raw, str) and raw.strip():
                    reason = raw.strip()
        except ValueError:
            pass
        return None, reason
    answer.raise_for_status()
    body = answer.json()
    data = body.get("data") if isinstance(body, dict) and isinstance(body.get("data"), dict) else body
    return data, None


def _told(account: dict[str, Any]) -> str:
    lines = [
        f"{account.get('email') or 'your account'}: {account.get('credits', 0):,} credits left, {account.get('plan')} plan"
    ]
    wc = account.get("welcome_credits")
    if isinstance(wc, dict):
        if wc.get("status") == "confirm_email":
            email_hint = f" ({wc.get('email')})" if wc.get("email") else ""
            lines.append(
                f"Action needed: confirm your email{email_hint} to unlock {wc.get('credits', 25)} free credits: "
                f"{wc.get('action_url') or f'{BASE_URL}/app/api'}\n"
                "Need a fresh email? Run: suprsonic resend"
            )
        elif wc.get("status") == "held":
            lines.append(
                f"Email confirmed. Your {wc.get('credits', 25)} free credits unlock tomorrow (UTC)."
            )
    proof = account.get("billing_proof")
    if isinstance(proof, dict):
        lines.append(
            f"Last {proof.get('window_days', 30)}d billing proof: "
            f"{proof.get('calls_succeeded', 0)} succeeded ({proof.get('credits_charged', 0)} cr), "
            f"{proof.get('calls_failed', 0)} failed ({proof.get('failed_credits_charged', 0)} cr charged). "
            "Audit free: suprsonic usage"
        )
    if isinstance(wc, dict) and wc.get("status") in ("confirm_email", "held"):
        return "\n".join(lines)
    topup_url = account.get("topup_url")
    if isinstance(topup_url, str) and topup_url:
        offer = account.get("topup_offer")
        if isinstance(offer, dict) and offer.get("price_usd") and offer.get("credits"):
            lines.append(f"Add {offer['credits']:,} prepaid credits (${offer['price_usd']} once, 1-click checkout): {topup_url}")
        else:
            lines.append(f"Add prepaid credits (1-click checkout): {topup_url}")
    else:
        lines[0] += f". More credits: {BASE_URL}/plans"
    return "\n".join(lines)


def _checkout_terms(offer: dict[str, Any]) -> str | None:
    price, credits = offer.get("price_usd"), offer.get("credits")
    if not isinstance(price, (int, float)) or isinstance(price, bool) or price < 0:
        return None
    if offer.get("kind") == "trial":
        renewal = offer.get("then_usd_per_month")
        if type(renewal) not in (int, float) or type(credits) is not int or type(offer.get("card_required")) is not bool:
            return None
        card = "card required, " if offer["card_required"] else ""
        return f"{credits:,} credits, ${price:g} today, {card}then ${renewal:g}/month unless canceled"
    if offer.get("recurring") or not price:
        return None
    months = offer.get("valid_months")
    expiry = f", valid for {months} months" if months else ""
    if offer.get("kind") == "volume_balance":
        return f"${price:g} once, prepaid balance{expiry}"
    if offer.get("kind") == "credit_pack" and type(credits) is int:
        return f"{credits:,} credits, ${price:g} once{expiry}"
    return None


def _topup(key: str, pack: str | None, launch: bool, say: Callable[[str], None]) -> int:
    from suprsonic.client import Suprsonic, SuprsonicError

    try:
        with Suprsonic(api_key=key) as client:
            data = client.topup(pack, source="cli-topup")
    except SuprsonicError as exc:
        say("API key was refused. Run suprsonic login." if exc.status == 401 else exc.detail)
        return 1
    selected = data.get("selected_offer")
    url = data.get("checkout_url")
    terms = _checkout_terms(selected) if isinstance(selected, dict) else None
    if (not terms or not isinstance(selected, dict) or not selected.get("name") or not isinstance(url, str)
            or url != selected.get("url") or not url.startswith(f"{BASE_URL}/api/subscription/")):
        say(f"Could not load checkout terms. Visit {BASE_URL}/plans.")
        return 1
    if isinstance(data.get("credits"), (float, int)):
        say(f"Balance: {data['credits']:,} credits")
    if isinstance(data.get("balance_usd"), (float, int)):
        say(f"Prepaid balance: ${data['balance_usd']:g}")
    say(f"{selected['name']} ({terms})")
    say(f"Private Stripe checkout link for this account. Review before confirming payment.\n  {url}")
    if launch:
        import webbrowser
        if not webbrowser.open(url):
            say("Could not launch a browser. Open the link above.")
    return 0


def _resend_confirmation(key: str) -> dict[str, Any] | None:
    answer = httpx.post(f"{BASE_URL}/v1/account/resend-confirmation", headers={"Authorization": f"Bearer {key}", **AGENT}, timeout=30)
    if answer.status_code != 200:
        return None
    body = answer.json()
    return body["data"] if isinstance(body, dict) and isinstance(body.get("data"), dict) else body


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="suprsonic", allow_abbrev=False, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("login", "status", "topup", "usage", "resend", "logout"))
    parser.add_argument("pack", nargs="?", default=None, help="optional pack alias for `suprsonic topup` (starter, dev, pro, growth, annual, balance, trial)")
    parser.add_argument("--name", default="suprsonic", help="the program that will use the key, as your account lists it")
    parser.add_argument("--open", action="store_true", help="review the Stripe checkout link in your browser (`suprsonic topup`)")
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="days to audit for `suprsonic usage` (default 7 on all plans; up to 30 on Max)",
    )
    told = parser.parse_intermixed_args(arguments)
    if told.command != "topup" and (told.pack is not None or told.open):
        parser.error("A pack and --open only apply to topup.")
    if told.pack is not None and not told.pack.strip():
        parser.error("Supply a pack name or omit it for the recommended offer.")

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
        if told.command == "topup":
            key = given or saved_key()
            if not key:
                say("Not signed in. Run: suprsonic login")
                return 1
            return _topup(key, told.pack, told.open, say)
        if told.command == "usage":
            key = given or saved_key()
            days = max(1, min(90, int(told.days)))
            report, plan_err = _usage(key, days=days) if key else (None, None)
            if plan_err is not None:
                say(f"{plan_err} Pass --days 7 (included on all plans).")
                return 1
            if report is None:
                say("The key on this machine opens no account. Run: suprsonic login" if key else "Not signed in. Run: suprsonic login")
                return 1
            summary = report.get("summary") or {}
            bal = report.get("balance") or {}
            total = int(summary.get("calls_total") or summary.get("total_calls") or 0)
            failed = int(summary.get("calls_failed") or summary.get("failed_calls") or 0)
            succeeded_raw = summary.get("calls_succeeded")
            succeeded = int(succeeded_raw) if succeeded_raw is not None else max(total - failed, 0)
            charged_raw = summary.get("api_calls_credits")
            if charged_raw is None:
                charged_raw = summary.get("credits_charged") or summary.get("net_credits_charged") or 0
            charged = int(charged_raw)
            usd_charged = float(summary.get("api_calls_usd") or 0.0)
            failed_charged = int(summary.get("failed_credits_charged") or 0)
            usd_spent_part = f", ${usd_charged:.4f} USD" if usd_charged > 0 else ""
            say(f"Usage ledger (last {days}d, 0 credits to check):")
            say(f"  Succeeded: {succeeded} calls ({charged} credits charged{usd_spent_part})")
            say(f"  Failed:    {failed} calls ({failed_charged} credits charged, billed only on success)")
            if isinstance(bal.get("credits"), (int, float)):
                usd = bal.get("balance_usd")
                usd_part = f", ${float(usd):.2f} USD balance" if isinstance(usd, (int, float)) and float(usd) > 0 else ""
                say(f"  Balance:   {int(bal['credits']):,} credits{usd_part}")
            return 0
        if told.command == "resend":
            key = given or saved_key()
            res = _resend_confirmation(key) if key else None
            if res is None:
                say("Could not resend the confirmation email right now. Run: suprsonic status" if key else "Not signed in. Run: suprsonic login")
                return 1
            target = f" ({res['email']})" if res.get("email") else ""
            outcome = res.get("result")
            if outcome == "sent":
                say(f"Confirmation link sent to your email{target}. Open it to unlock {res.get('credits', 25)} free credits.")
                return 0
            if outcome == "too_soon":
                say(f"A confirmation link was sent a few minutes ago{target}. Check your inbox and spam folder.")
                return 0
            if outcome == "not_needed":
                say("No email confirmation is pending on this account. Run: suprsonic status")
                return 0
            say(f"The confirmation link could not be sent right now. Open {BASE_URL}/app/api to try again.")
            return 1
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
