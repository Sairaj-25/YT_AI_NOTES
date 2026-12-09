from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from api.v1.endpoints import auth as auth_ep


@pytest.mark.asyncio
async def test_register_success_sets_session_and_returns_html(client):
    resp = await client.post(
        "/api/v1/auth/register",
        data={
            "name": "Jane Doe",
            "email": "jane@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert resp.status_code == 200
    assert "Account created:" in resp.text
    assert "Jane Doe" in resp.text

    home = await client.get("/", follow_redirects=False)
    assert home.status_code == 200


@pytest.mark.asyncio
async def test_register_duplicate_email_returns_400(client):
    payload = {
        "name": "Jane Doe",
        "email": "jane@example.com",
        "password": "Password123!",
        "confirm_password": "Password123!",
    }
    first = await client.post("/api/v1/auth/register", data=payload)
    assert first.status_code == 200

    second = await client.post("/api/v1/auth/register", data=payload)
    assert second.status_code == 400
    assert "Email already registered" in second.text


@pytest.mark.asyncio
async def test_login_success_and_failure_and_logout(client):
    await client.post(
        "/api/v1/auth/register",
        data={
            "name": "Bob",
            "email": "bob@example.com",
            "password": "SecretPassword1!",
            "confirm_password": "SecretPassword1!",
        },
    )
    await client.get("/logout", follow_redirects=False)

    bad = await client.post(
        "/api/v1/auth/login",
        data={"username": "bob@example.com", "password": "wrong"},
    )
    assert bad.status_code == 401
    assert "Invalid email or password" in bad.text

    good = await client.post(
        "/api/v1/auth/login",
        data={"username": "bob@example.com", "password": "SecretPassword1!"},
    )
    assert good.status_code == 200
    assert "Welcome back, Bob!" in good.text

    out = await client.get("/logout", follow_redirects=False)
    assert out.status_code == 303
    assert out.headers["location"] == "/"

    home = await client.get("/", follow_redirects=False)
    assert home.status_code == 303
    assert home.headers["location"] == "/login"


@pytest.mark.asyncio
async def test_github_login_unconfigured_returns_500(client, monkeypatch):
    monkeypatch.setattr(auth_ep, "github_oauth_configured", lambda: False)
    resp = await client.get("/api/v1/auth/github/login", follow_redirects=False)
    assert resp.status_code == 500


@pytest.mark.asyncio
async def test_github_login_and_callback_flow(client, monkeypatch):
    monkeypatch.setattr(auth_ep, "github_oauth_configured", lambda: True)
    monkeypatch.setattr(auth_ep.settings, "GITHUB_CLIENT_ID", "client-123")
    monkeypatch.setattr(auth_ep.settings, "GITHUB_CALLBACK_URL", "")

    login_resp = await client.get("/api/v1/auth/github/login", follow_redirects=False)
    assert login_resp.status_code == 302
    location = login_resp.headers["location"]
    assert location.startswith("https://github.com/login/oauth/authorize?")
    state = parse_qs(urlparse(location).query)["state"][0]

    class FakeOAuthGithub:
        async def fetch_access_token(self, code: str, redirect_uri: str):
            assert code == "gh-code-123"
            return {"access_token": "tok"}

        async def get(self, endpoint: str, token: dict):
            if endpoint == "user":
                return SimpleNamespace(
                    json=lambda: {
                        "id": 999,
                        "login": "ghuser",
                        "name": "GitHub User",
                        "avatar_url": "https://avatars/999",
                    }
                )
            if endpoint == "user/emails":
                return SimpleNamespace(
                    json=lambda: [
                        {
                            "email": "ghuser@example.com",
                            "primary": True,
                            "verified": True,
                        }
                    ]
                )
            raise AssertionError(f"Unexpected endpoint: {endpoint}")

    monkeypatch.setattr(auth_ep.oauth, "github", FakeOAuthGithub())

    cb_resp = await client.get(
        f"/api/v1/auth/github/callback?code=gh-code-123&state={state}",
        follow_redirects=False,
    )
    assert cb_resp.status_code == 303
    assert cb_resp.headers["location"] == "/"

    home = await client.get("/")
    assert home.status_code == 200
    assert "GitHub User" in home.text


@pytest.mark.asyncio
async def test_github_callback_rejects_invalid_state_and_missing_code(client):
    bad_state = await client.get(
        "/api/v1/auth/github/callback?code=abc&state=tampered",
        follow_redirects=False,
    )
    assert bad_state.status_code == 400
    assert "GitHub login failed:" in bad_state.text

    valid_state = auth_ep.make_state(auth_ep.settings.SESSION_SECRET_KEY)
    missing_code = await client.get(
        f"/api/v1/auth/github/callback?state={valid_state}",
        follow_redirects=False,
    )
    assert missing_code.status_code == 400

    gh_error = await client.get(
        "/api/v1/auth/github/callback?error=access_denied&error_description=User+denied",
        follow_redirects=False,
    )
    assert gh_error.status_code == 400
