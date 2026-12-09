import hashlib
import hmac
import importlib
import os
import time
from pathlib import Path

import pytest
from fastapi import HTTPException

from api.v1.endpoints import auth as auth_ep
from api.v1.endpoints import generate_note as gn_ep
from api.v1.endpoints import transcription as tr_ep
from services import audio_download_service as ads
from services import auth_service
from services import transcription_output_service as tos


@pytest.mark.asyncio
async def test_attack_unauthenticated_note_generation_blocked(client, monkeypatch):
    called = False

    def spy_download(link: str):
        nonlocal called
        called = True
        return None

    monkeypatch.setattr(gn_ep, "download_audio_with_metadata", spy_download)

    resp = await client.post(
        "/api/v1/note/generate",
        data={"link": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert resp.status_code == 401
    assert called is False


@pytest.mark.asyncio
async def test_attack_unauthenticated_transcription_blocked(client, monkeypatch):
    called = False

    def spy_download(link: str):
        nonlocal called
        called = True
        return None

    monkeypatch.setattr(tr_ep, "download_audio", spy_download)

    resp = await client.post(
        "/api/v1/yt/process",
        json={"link": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert resp.status_code == 401
    assert called is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "malicious_url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8000/api/v1/auth/login",
        "http://localhost:22/",
        "file:///etc/passwd",
        "https://evil.com/payload.mp3",
        "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
        "   ",
        "javascript:alert(1)",
    ],
)
async def test_attack_ssrf_and_non_youtube_urls_blocked_on_generate_note(
    authenticated_client, monkeypatch, malicious_url
):
    called = False

    def spy_download(link: str):
        nonlocal called
        called = True
        return None

    monkeypatch.setattr(gn_ep, "download_audio_with_metadata", spy_download)

    resp = await authenticated_client.post(
        "/api/v1/note/generate",
        data={"link": malicious_url},
    )
    assert resp.status_code == 400
    assert called is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "malicious_url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8080/internal",
        "https://evil.com/audio.mp3",
        "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
    ],
)
async def test_attack_ssrf_blocked_on_yt_process(
    authenticated_client, monkeypatch, malicious_url
):
    called = False

    def spy_download(link: str):
        nonlocal called
        called = True
        return None

    monkeypatch.setattr(tr_ep, "download_audio", spy_download)

    resp = await authenticated_client.post(
        "/api/v1/yt/process",
        json={"link": malicious_url},
    )
    assert resp.status_code in (400, 422)
    assert called is False


@pytest.mark.asyncio
async def test_attack_xss_in_error_message_and_valid_notes_containing_word_error(
    authenticated_client, monkeypatch, isolated_storage
):
    audio_file = isolated_storage["media"] / "err.m4a"
    audio_file.write_bytes(b"audio")

    monkeypatch.setattr(
        gn_ep,
        "download_audio_with_metadata",
        lambda link: ads.AudioDownload(
            file_path=str(audio_file), title="Python Errors"
        ),
    )
    monkeypatch.setattr(
        gn_ep,
        "transcribe_audio_whisper",
        lambda fp: "This lecture explains ValueError, TypeError, and Error handling.",
    )

    # 1. Valid study notes containing the word "Error" must NOT be treated as failure
    monkeypatch.setattr(
        gn_ep,
        "generate_note_from_transcription",
        lambda tr: "## Chapter · 01 Error Handling\n\n- Catch `ValueError` safely.",
    )
    ok_resp = await authenticated_client.post(
        "/api/v1/note/generate",
        data={"link": "https://www.youtube.com/watch?v=err12345678"},
    )
    assert ok_resp.status_code == 200
    assert "Python Errors" in ok_resp.text
    assert "rawMarkdownData" in ok_resp.text

    # 2. Actual AI error containing HTML/XSS must be escaped and not leak raw payload
    audio_file2 = isolated_storage["media"] / "err2.m4a"
    audio_file2.write_bytes(b"audio")
    monkeypatch.setattr(
        gn_ep,
        "download_audio_with_metadata",
        lambda link: ads.AudioDownload(file_path=str(audio_file2), title="XSS Test"),
    )
    monkeypatch.setattr(
        gn_ep,
        "generate_note_from_transcription",
        lambda tr: "Error: <script>alert('xss')</script>",
    )
    err_resp = await authenticated_client.post(
        "/api/v1/note/generate",
        data={"link": "https://www.youtube.com/watch?v=xss12345678"},
    )
    assert "<script>alert('xss')</script>" not in err_resp.text


@pytest.mark.asyncio
async def test_attack_xss_in_user_name_and_note_title_and_markdown_script_breakout(
    client, monkeypatch, isolated_storage
):
    xss_name = '<script>alert("name")</script>'
    reg = await client.post(
        "/api/v1/auth/register",
        data={
            "name": xss_name,
            "email": "xss@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert reg.status_code == 200
    assert "<script>alert" not in reg.text

    home = await client.get("/")
    assert "<script>alert" not in home.text

    audio_file = isolated_storage["media"] / "xss.m4a"
    audio_file.write_bytes(b"audio")
    monkeypatch.setattr(
        gn_ep,
        "download_audio_with_metadata",
        lambda link: ads.AudioDownload(
            file_path=str(audio_file), title='"><script>alert(1)</script>'
        ),
    )
    monkeypatch.setattr(
        gn_ep,
        "transcribe_audio_whisper",
        lambda fp: "A valid transcript long enough to pass validation checks.",
    )
    monkeypatch.setattr(
        gn_ep,
        "generate_note_from_transcription",
        lambda tr: "</script><script>alert('pwn')</script>\n\n# Safe",
    )

    resp = await client.post(
        "/api/v1/note/generate",
        data={"link": "https://www.youtube.com/watch?v=xss98765432"},
    )
    assert resp.status_code == 200
    assert "</script><script>alert('pwn')" not in resp.text
    assert "<script>alert(1)</script>" not in resp.text


def test_attack_client_side_app_js_sanitizes_markdown_html():
    app_js = Path("static/app.js").read_text(encoding="utf-8")
    # app.js must sanitize marked.parse output and never inject raw text into innerHTML in styleChapterBanner
    assert "sanitize" in app_js.lower() or "DOMPurify" in app_js
    assert "h2.innerHTML =" not in app_js


@pytest.mark.asyncio
async def test_attack_register_invalid_inputs_do_not_500_or_bypass_validation(client):
    # Invalid email should not 500
    r_bad_email = await client.post(
        "/api/v1/auth/register",
        data={
            "name": "Valid Name",
            "email": "not-an-email",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert r_bad_email.status_code in (400, 422)

    # Whitespace name rejected
    r_blank_name = await client.post(
        "/api/v1/auth/register",
        data={
            "name": "   ",
            "email": "blank@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert r_blank_name.status_code in (400, 422)

    # Short/empty password rejected
    r_short_pw = await client.post(
        "/api/v1/auth/register",
        data={
            "name": "Short Pw",
            "email": "short@example.com",
            "password": "123",
            "confirm_password": "123",
        },
    )
    assert r_short_pw.status_code in (400, 422)

    # Mismatched confirm_password rejected
    r_mismatch = await client.post(
        "/api/v1/auth/register",
        data={
            "name": "Mismatch",
            "email": "mismatch@example.com",
            "password": "Password123!",
            "confirm_password": "DifferentPassword123!",
        },
    )
    assert r_mismatch.status_code in (400, 422)


@pytest.mark.asyncio
async def test_attack_email_case_and_whitespace_normalization(client):
    r1 = await client.post(
        "/api/v1/auth/register",
        data={
            "name": "Case User",
            "email": "CaseUser@Example.COM",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert r1.status_code == 200
    await client.get("/logout", follow_redirects=False)

    # Duplicate with different case/whitespace must fail
    r_dup = await client.post(
        "/api/v1/auth/register",
        data={
            "name": "Attacker",
            "email": "  caseuser@example.com  ",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
    )
    assert r_dup.status_code == 400

    # Login with different case must succeed
    r_login = await client.post(
        "/api/v1/auth/login",
        data={"username": "caseuser@example.com", "password": "Password123!"},
    )
    assert r_login.status_code == 200


def test_attack_path_traversal_and_symlink_protection(isolated_storage, tmp_path):
    output_dir: Path = isolated_storage["output"]
    saved = tos.save_transcription_text("content", "../../../etc/cron.d/pwn")
    assert saved is not None
    assert Path(saved).resolve().is_relative_to(output_dir.resolve())

    # None title must not crash
    assert tos.save_transcription_text("content", None) is not None  # type: ignore[arg-type]

    # Symlink escape in delete_downloaded_audio must be refused
    outside_target = tmp_path / "sensitive.txt"
    outside_target.write_text("do not delete", encoding="utf-8")
    symlink_in_media = isolated_storage["media"] / "evil_link.m4a"
    os.symlink(outside_target, symlink_in_media)

    assert ads.delete_downloaded_audio(str(symlink_in_media)) is False
    assert outside_target.exists()


def test_attack_oauth_future_timestamp_rejected():
    secret = "secret-key"
    future_ts = str(int(time.time()) + 3600)
    raw = f"nonce123.{future_ts}"
    sig = hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
    forged_future_state = f"{raw}.{sig}"
    assert auth_ep.verify_state(forged_future_state, secret) is False


@pytest.mark.asyncio
async def test_attack_github_unverified_email_and_account_takeover_prevented(
    db_session,
):
    # Profile claims an email that user/emails explicitly lists as unverified
    with pytest.raises(HTTPException):
        auth_service.pick_github_email(
            {"email": "victim@example.com"},
            [{"email": "victim@example.com", "primary": True, "verified": False}],
        )

    # Create existing GitHub user 111
    u1 = await auth_service.get_or_create_github_user(
        db_session,
        {"id": 111, "login": "user111"},
        [{"email": "shared@example.com", "primary": True, "verified": True}],
    )
    assert u1.github_id == "111"

    # A different github_id claiming the same email must NOT overwrite u1.github_id
    with pytest.raises(HTTPException) as exc:
        await auth_service.get_or_create_github_user(
            db_session,
            {"id": 222, "login": "attacker222"},
            [{"email": "shared@example.com", "primary": True, "verified": True}],
        )
    assert exc.value.status_code in (400, 409)


@pytest.mark.asyncio
async def test_attack_yt_process_does_not_leak_internal_file_path(
    authenticated_client, monkeypatch, isolated_storage
):
    audio_file = isolated_storage["media"] / "secret_dir_clip.m4a"
    audio_file.write_bytes(b"audio")
    monkeypatch.setattr(tr_ep, "download_audio", lambda link: str(audio_file))
    monkeypatch.setattr(
        tr_ep, "transcribe_audio_whisper", lambda fp: "Valid transcript"
    )

    resp = await authenticated_client.post(
        "/api/v1/yt/process",
        json={"link": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "file_path" not in body
    assert body.get("transcript") == "Valid transcript"


@pytest.mark.asyncio
async def test_attack_security_headers_present(client):
    resp = await client.get("/login")
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"


def test_attack_modules_import_safely_without_api_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("DATABASE_URL", "")
    from core.config import get_settings

    get_settings.cache_clear()
    import services.generate_notes_service as gns

    try:
        reloaded = importlib.reload(gns)
        assert reloaded.generate_note_from_transcription("A" * 50).startswith("Error")
    finally:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("DATABASE_URL", raising=False)
        get_settings.cache_clear()
        importlib.reload(gns)


@pytest.mark.asyncio
async def test_attack_github_callback_network_error_does_not_500(client, monkeypatch):
    valid_state = auth_ep.make_state(auth_ep.settings.SESSION_SECRET_KEY)

    class BrokenOAuth:
        async def fetch_access_token(self, code: str, redirect_uri: str):
            raise RuntimeError("GitHub upstream down")

    monkeypatch.setattr(auth_ep.oauth, "github", BrokenOAuth())
    resp = await client.get(
        f"/api/v1/auth/github/callback?code=abc&state={valid_state}",
        follow_redirects=False,
    )
    assert resp.status_code == 502
    assert "GitHub login failed:" in resp.text


@pytest.mark.asyncio
async def test_attack_oversized_youtube_url_rejected(authenticated_client, monkeypatch):
    called = False

    def spy_download(link: str):
        nonlocal called
        called = True
        return None

    monkeypatch.setattr(gn_ep, "download_audio_with_metadata", spy_download)
    huge_link = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&pad=" + ("a" * 3000)
    resp = await authenticated_client.post(
        "/api/v1/note/generate",
        data={"link": huge_link},
    )
    assert resp.status_code == 400
    assert called is False
