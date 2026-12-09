import pytest

from api.v1.endpoints import transcription as tr_ep


@pytest.mark.asyncio
async def test_process_video_success_and_cleans_audio(
    authenticated_client, monkeypatch, isolated_storage
):
    audio_file = isolated_storage["media"] / "clip.m4a"
    audio_file.write_bytes(b"audio")

    monkeypatch.setattr(tr_ep, "download_audio", lambda link: str(audio_file))
    monkeypatch.setattr(
        tr_ep, "transcribe_audio_whisper", lambda fp: "Hello transcript"
    )

    resp = await authenticated_client.post(
        "/api/v1/yt/process",
        json={"link": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "Hello transcript" in body.values()
    assert not audio_file.exists()


@pytest.mark.asyncio
async def test_process_video_download_failure_returns_400(
    authenticated_client, monkeypatch, isolated_storage
):
    monkeypatch.setattr(tr_ep, "download_audio", lambda link: None)
    resp = await authenticated_client.post(
        "/api/v1/yt/process",
        json={"link": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_process_video_invalid_url_returns_422(authenticated_client):
    resp = await authenticated_client.post(
        "/api/v1/yt/process",
        json={"link": "not-a-valid-url"},
    )
    assert resp.status_code == 422
