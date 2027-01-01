"""`suprsonic login` against a stand-in for the API: no network, no account."""

import json
import stat

import httpx
import pytest

from suprsonic import Suprsonic, login

STARTED = {
    "device_code": "secret", "user_code": "BCDF-GHJK", "verification_uri_complete": "https://suprsonic.ai/app/connect?code=BCDF-GHJK",
    "expires_in": 900, "interval": 5, "token_endpoint": "https://suprsonic.ai/v1/oauth/token",
}


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("SUPRSONIC_API_KEY", raising=False)
    return tmp_path


def api(*answers, started=(200, STARTED)):
    """What the token endpoint answers, in order; `asked` keeps every request."""
    left, asked = list(answers), []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append((request.url.path, dict(httpx.QueryParams(request.content.decode()))))
        if request.url.path == "/v1/oauth/device":
            return httpx.Response(started[0], json=started[1])
        answer = left.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(200 if "access_token" in answer else 400, json=answer)

    return httpx.Client(transport=httpx.MockTransport(handle)), asked


def test_it_shows_the_link_waits_and_returns_the_key():
    client, asked = api({"error": "authorization_pending"}, httpx.ConnectError("gone"), {"error": "slow_down"}, {"access_token": "omk_new"})
    said, slept = [], []
    assert login.sign_in("yt-dlp", said.append, client=client, sleep=slept.append) == "omk_new"
    assert STARTED["verification_uri_complete"] in said[0] and "BCDF-GHJK" in said[0]
    assert asked[0] == ("/v1/oauth/device", {"client_id": "yt-dlp"})
    assert asked[-1] == ("/v1/oauth/token", {"grant_type": login.GRANT_TYPE, "device_code": "secret"})
    assert slept == [5, 5, 5, 10]


@pytest.mark.parametrize("answer", [
    {"error": "access_denied", "error_description": "The person did not allow it."},
    {"error": "expired_token", "error_description": "The code has expired."},
])
def test_a_refusal_ends_it_with_its_reason(answer):
    client, _ = api(answer)
    with pytest.raises(login.SignInError, match=answer["error_description"]):
        login.sign_in("suprsonic", lambda _: None, client=client, sleep=lambda _: None)


def test_too_many_sign_ins_say_so():
    client, _ = api(started=(429, {"error": "slow_down", "error_description": "Too many sign-ins from this address."}))
    with pytest.raises(login.SignInError, match="Too many"):
        login.sign_in("suprsonic", lambda _: None, client=client)


def test_the_key_is_kept_for_its_owner_alone_and_the_sdk_reads_it(monkeypatch):
    with pytest.raises(ValueError, match="suprsonic login"):
        Suprsonic()
    place = login.save_key("omk_saved")
    assert stat.S_IMODE(place.stat().st_mode) == 0o600
    assert Suprsonic()._api_key == "omk_saved"
    monkeypatch.setenv("SUPRSONIC_API_KEY", "omk_env")
    assert Suprsonic()._api_key == "omk_env"


def test_the_command_signs_in_tells_what_is_left_and_signs_out(monkeypatch, capsys):
    monkeypatch.setattr(login, "sign_in", lambda name, say: "omk_new")
    monkeypatch.setattr(login.httpx, "get", lambda *_, **__: httpx.Response(
        200, content=json.dumps({"data": {"email": "a@b.test", "credits": 25, "plan": "Free"}}), request=httpx.Request("GET", "https://x")))
    assert login.main(["status"]) == 1
    assert login.main(["login"]) == 0
    assert login.saved_key() == "omk_new"
    assert login.main(["status"]) == 0
    assert "a@b.test: 25 credits left" in capsys.readouterr().out
    assert login.main(["logout"]) == 0
    assert login.saved_key() == ""


def test_status_shows_welcome_confirmation_billing_proof_and_usage_command(monkeypatch, capsys):
    login.save_key("omk_saved")

    def fake_get(url, *_, **__):
        if url.endswith("/v1/account"):
            return httpx.Response(
                200,
                content=json.dumps({
                    "success": True,
                    "data": {
                        "email": "dev@b.test",
                        "credits": 4,
                        "plan": "Free",
                        "billing_proof": {
                            "window_days": 30,
                            "calls_succeeded": 12,
                            "calls_failed": 3,
                            "credits_charged": 21,
                            "failed_credits_charged": 0,
                        },
                        "topup_url": "https://suprsonic.ai/api/subscription/pack-pay/tok",
                        "topup_offer": {"price_usd": 9, "credits": 500},
                    },
                }),
                request=httpx.Request("GET", url),
            )
        return httpx.Response(
            200,
            content=json.dumps({
                "success": True,
                "data": {
                    "summary": {"calls_total": 15, "calls_failed": 3, "api_calls_credits": 21, "api_calls_usd": 0.0, "failed_credits_charged": 0},
                    "balance": {"credits": 4, "balance_usd": 0.0},
                },
            }),
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(login.httpx, "get", fake_get)
    assert login.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "12 succeeded (21 cr), 3 failed (0 cr charged)" in out
    assert "pack-pay/tok" in out

    seen_params = []

    def fake_get_usage(url, *_, params=None, **__):
        seen_params.append((url, params))
        return fake_get(url)

    monkeypatch.setattr(login.httpx, "get", fake_get_usage)
    assert login.main(["usage"]) == 0
    assert seen_params[-1][1] == {"days": 7, "limit": 10}
    usage_out = capsys.readouterr().out
    assert "Usage ledger (last 7d, 0 credits to check):" in usage_out
    assert "Succeeded: 12 calls (21 credits charged)" in usage_out
    assert "Failed:    3 calls (0 credits charged" in usage_out

    monkeypatch.setattr(
        login.httpx,
        "get",
        lambda url, *_, **__: httpx.Response(
            403,
            content=json.dumps({"success": False, "error": {"status": 403, "message": "Upgrade to Max to use extended API history."}}),
            request=httpx.Request("GET", url),
        ),
    )
    assert login.main(["usage", "--days", "30"]) == 1
    assert "Upgrade to Max to use extended API history. Pass --days 7 (included on all plans)." in capsys.readouterr().out

    monkeypatch.setattr(login.httpx, "get", lambda url, *_, **__: httpx.Response(
        200,
        content=json.dumps({
            "success": True,
            "data": {
                "email": "pending@b.test",
                "credits": 0,
                "plan": "Free",
                "welcome_credits": {"status": "confirm_email", "credits": 25, "email": "pending@b.test", "action_url": "https://suprsonic.ai/app/api"},
            },
        }),
        request=httpx.Request("GET", url),
    ))
    assert login.main(["status"]) == 0
    pending_out = capsys.readouterr().out
    assert "confirm your email (pending@b.test) to unlock 25 free credits" in pending_out
    assert "suprsonic resend" in pending_out
    assert "/plans" not in pending_out

    monkeypatch.setattr(login.httpx, "post", lambda url, *_, **__: httpx.Response(
        200,
        content=json.dumps({"success": True, "data": {"result": "sent", "email": "pending@b.test", "credits": 25}}),
        request=httpx.Request("POST", url),
    ))
    assert login.main(["resend"]) == 0
    assert "Confirmation link sent to your email (pending@b.test)" in capsys.readouterr().out


def test_topup_prints_only_selected_checkout_link(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("SUPRSONIC_API_KEY", raising=False)
    login.save_key("omk_topup_py")
    seen_urls: list[str] = []

    def fake_get(self, url, *_, **kwargs):
        seen_urls.append(f"{url}?{kwargs.get('params')}")
        return httpx.Response(
            200,
            content=json.dumps({
                "success": True,
                "data": {
                    "plan": "Free",
                    "credits": 18,
                    "recommended": "starter_500",
                    "checkout_url": "https://suprsonic.ai/api/subscription/pack-pay/signed-py",
                    "selected_offer": {
                        "id": "starter_500",
                        "alias": "starter",
                        "kind": "credit_pack",
                        "name": "Suprsonic Starter Pack",
                        "credits": 500,
                        "price_usd": 9,
                        "url": "https://suprsonic.ai/api/subscription/pack-pay/signed-py",
                    },
                    "offers": [
                        {
                            "id": "starter_500",
                            "alias": "starter",
                            "kind": "credit_pack",
                            "name": "Suprsonic Starter Pack",
                            "credits": 500,
                            "price_usd": 9,
                            "url": "https://suprsonic.ai/api/subscription/pack-pay/signed-py",
                        },
                        {
                            "id": "dev_29",
                            "alias": "dev",
                            "kind": "credit_pack",
                            "name": "Suprsonic Developer Pack",
                            "credits": 2500,
                            "price_usd": 29,
                            "url": "https://suprsonic.ai/api/subscription/pack-pay/signed-dev",
                        },
                    ],
                },
            }),
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx.Client, "get", fake_get)
    assert login.main(["topup", "starter"]) == 0
    out = capsys.readouterr().out
    assert "pack-pay/signed-py" in out
    assert "pack-pay/signed-dev" not in out
    assert "$9 once" in out
    assert "'pack': 'starter'" in seen_urls[0]


def test_topup_shows_renewal_before_opening_only_a_complete_offer(monkeypatch, capsys):
    import webbrowser
    monkeypatch.setenv("SUPRSONIC_API_KEY", "omk_test")
    opened = []
    url = "https://suprsonic.ai/api/subscription/plan-pay/test"
    offer = {"kind": "trial", "name": "7-day trial", "price_usd": 0, "credits": 300,
             "then_usd_per_month": 32, "card_required": True, "url": url}
    data = {"selected_offer": offer, "checkout_url": url}
    monkeypatch.setattr(webbrowser, "open", lambda link: opened.append(link) or True)
    monkeypatch.setattr(httpx.Client, "get", lambda *args, **kwargs: httpx.Response(200, json={"success": True, "data": data}))
    assert login.main(["topup", "--open", "trial"]) == 0
    assert "card required, then $32/month unless canceled" in capsys.readouterr().out
    data["checkout_url"] = "https://suprsonic.ai/api/subscription/pack-pay/wrong"
    assert login.main(["topup", "trial", "--open"]) == 1
    data["checkout_url"] = url
    del offer["then_usd_per_month"]
    assert login.main(["topup", "trial", "--open"]) == 1
    assert opened == [url]
    assert url not in capsys.readouterr().out
