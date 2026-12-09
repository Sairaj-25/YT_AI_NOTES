import json
import re
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from api.v1.endpoints import auth as auth_ep
from api.v1.endpoints import generate_note as gn_ep
from services.audio_download_service import AudioDownload


def _extract_raw_markdown_json(html: str) -> str:
    match = re.search(
        r'<script id="rawMarkdownData" type="application/json">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert match is not None, "Expected rawMarkdownData script block in rendered HTML"
    return json.loads(match.group(1))


@pytest.mark.asyncio
async def test_e2e_signup_generate_cache_and_logout(
    client, monkeypatch, isolated_storage
):
    # 1. Unauthenticated visitor hits / -> redirected to /login
    r_home = await client.get("/", follow_redirects=False)
    assert r_home.status_code == 303
    assert r_home.headers["location"] == "/login"

    # 2. User registers
    r_reg = await client.post(
        "/api/v1/auth/register",
        data={
            "name": "E2E Learner",
            "email": "learner@example.com",
            "password": "StrongPass123!",
            "confirm_password": "StrongPass123!",
        },
    )
    assert r_reg.status_code == 200
    assert "E2E Learner" in r_reg.text

    # 3. Authenticated visitor loads dashboard
    r_dash = await client.get("/")
    assert r_dash.status_code == 200
    assert "E2E Learner" in r_dash.text

    # 4. User submits a YouTube short link -> pipeline executes
    audio_file = isolated_storage["media"] / "python_course.m4a"
    audio_file.write_bytes(b"fake-audio")
    pipeline_runs = 0

    def fake_download(link: str):
        nonlocal pipeline_runs
        pipeline_runs += 1
        return AudioDownload(file_path=str(audio_file), title="Python Course")

    monkeypatch.setattr(gn_ep, "download_audio_with_metadata", fake_download)
    monkeypatch.setattr(
        gn_ep,
        "transcribe_audio_whisper",
        lambda fp: "Today we learn Python decorators, generators, and async IO.",
    )
    monkeypatch.setattr(
        gn_ep,
        "generate_note_from_transcription",
        lambda tr: (
            "## Chapter · 01 Python\n\n### Decorators\n- Wrap functions cleanly."
        ),
    )

    r_note1 = await client.post(
        "/api/v1/note/generate",
        data={"link": "https://youtu.be/abcDEF12345?t=12"},
    )
    assert r_note1.status_code == 200
    assert "Python Course" in r_note1.text
    assert "## Chapter · 01 Python" in _extract_raw_markdown_json(r_note1.text)
    assert pipeline_runs == 1
    assert not audio_file.exists()
    assert (isolated_storage["output"] / "Python Course.txt").exists()

    # 5. Another user logs out, registers, logs in, and requests the same video via embed URL -> cache hit
    await client.get("/logout", follow_redirects=False)
    assert (await client.get("/", follow_redirects=False)).status_code == 303

    await client.post(
        "/api/v1/auth/register",
        data={
            "name": "Second User",
            "email": "second@example.com",
            "password": "StrongPass456!",
            "confirm_password": "StrongPass456!",
        },
    )
    await client.get("/logout", follow_redirects=False)

    # Wrong password fails, then right password succeeds
    bad_login = await client.post(
        "/api/v1/auth/login",
        data={"username": "second@example.com", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    good_login = await client.post(
        "/api/v1/auth/login",
        data={"username": "second@example.com", "password": "StrongPass456!"},
    )
    assert good_login.status_code == 200

    r_note2 = await client.post(
        "/api/v1/note/generate",
        data={"link": "https://www.youtube.com/embed/abcDEF12345"},
    )
    assert r_note2.status_code == 200
    assert "## Chapter · 01 Python" in _extract_raw_markdown_json(r_note2.text)
    assert pipeline_runs == 1


@pytest.mark.asyncio
async def test_e2e_github_oauth_to_note_generation(
    client, monkeypatch, isolated_storage
):
    monkeypatch.setattr(auth_ep, "github_oauth_configured", lambda: True)
    monkeypatch.setattr(auth_ep.settings, "GITHUB_CLIENT_ID", "gh-client")
    monkeypatch.setattr(auth_ep.settings, "GITHUB_CALLBACK_URL", "")

    r_init = await client.get("/api/v1/auth/github/login", follow_redirects=False)
    assert r_init.status_code == 302
    state = parse_qs(urlparse(r_init.headers["location"]).query)["state"][0]

    class FakeGitHubClient:
        async def fetch_access_token(self, code: str, redirect_uri: str):
            return {"access_token": "gh-token"}

        async def get(self, endpoint: str, token: dict):
            if endpoint == "user":
                return SimpleNamespace(
                    json=lambda: {
                        "id": 777,
                        "login": "dev777",
                        "name": "Dev Seven",
                        "avatar_url": "https://avatars.githubusercontent.com/u/777",
                    }
                )
            return SimpleNamespace(
                json=lambda: [
                    {"email": "dev777@example.com", "primary": True, "verified": True}
                ]
            )

    monkeypatch.setattr(auth_ep.oauth, "github", FakeGitHubClient())

    r_cb = await client.get(
        f"/api/v1/auth/github/callback?code=xyz&state={state}",
        follow_redirects=False,
    )
    assert r_cb.status_code == 303

    r_home = await client.get("/")
    assert r_home.status_code == 200
    assert "Dev Seven" in r_home.text

    audio_file = isolated_storage["media"] / "gh_vid.m4a"
    audio_file.write_bytes(b"audio")
    monkeypatch.setattr(
        gn_ep,
        "download_audio_with_metadata",
        lambda link: AudioDownload(file_path=str(audio_file), title="OAuth Video"),
    )
    monkeypatch.setattr(
        gn_ep,
        "transcribe_audio_whisper",
        lambda fp: "Detailed transcript about OAuth2 security and state verification.",
    )
    monkeypatch.setattr(
        gn_ep,
        "generate_note_from_transcription",
        lambda tr: "## Chapter · 01 OAuth\n\n- Always verify state.",
    )

    r_gen = await client.post(
        "/api/v1/note/generate",
        data={"link": "https://www.youtube.com/watch?v=987654321ab"},
    )
    assert r_gen.status_code == 200
    assert "OAuth Video" in r_gen.text
