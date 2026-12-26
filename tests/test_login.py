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
