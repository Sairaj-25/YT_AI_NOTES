from services import audio_download_service as ads


class FakeYDL:
    def __init__(self, info, prepared_name="media/fallback.m4a", raise_err=False):
        self._info = info
        self._prepared_name = prepared_name
        self._raise_err = raise_err

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def extract_info(self, link: str, download: bool = True):
        if self._raise_err:
            raise RuntimeError("yt-dlp failed")
        return self._info

    def prepare_filename(self, info):
        return self._prepared_name


def test_downloaded_file_path_prefers_requested_downloads():
    ydl = FakeYDL(info={})
    path = ads.downloaded_file_path(
        {"requested_downloads": [{"filepath": "media/song.m4a"}]}, ydl
    )
    assert path == "media/song.m4a"


def test_downloaded_file_path_falls_back_to_prepare_filename():
    ydl = FakeYDL(info={}, prepared_name="media/fallback.webm")
    path = ads.downloaded_file_path({"title": "Sample"}, ydl)
    assert path == "media/fallback.webm"


def test_download_audio_with_metadata_success(monkeypatch, isolated_storage):
    fake_file = isolated_storage["media"] / "video.m4a"
    fake_file.write_bytes(b"audio")

    monkeypatch.setattr(
        ads,
        "YoutubeDL",
        lambda opts: FakeYDL(
            {
                "title": "Sample Video",
                "requested_downloads": [{"filepath": str(fake_file)}],
            }
        ),
    )

    result = ads.download_audio_with_metadata(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    )
    assert result == ads.AudioDownload(file_path=str(fake_file), title="Sample Video")


def test_download_audio_with_metadata_returns_none_on_exception(
    monkeypatch, isolated_storage
):
    monkeypatch.setattr(ads, "YoutubeDL", lambda opts: FakeYDL({}, raise_err=True))
    assert (
        ads.download_audio_with_metadata("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        is None
    )


def test_download_audio_with_metadata_rejects_non_youtube_url(
    monkeypatch, isolated_storage
):
    called = False

    def spy_ydl(opts):
        nonlocal called
        called = True
        return FakeYDL({})

    monkeypatch.setattr(ads, "YoutubeDL", spy_ydl)
    assert ads.download_audio_with_metadata("https://evil.com/file.mp3") is None
    assert called is False


def test_download_audio_with_metadata_uses_unique_outtmpl(
    monkeypatch, isolated_storage
):
    outtmpls = []

    def spy_ydl(opts):
        outtmpls.append(opts["outtmpl"])
        return FakeYDL(
            {
                "title": "Same Title",
                "requested_downloads": [{"filepath": "media/x.m4a"}],
            }
        )

    monkeypatch.setattr(ads, "YoutubeDL", spy_ydl)
    ads.download_audio_with_metadata("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    ads.download_audio_with_metadata("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert len(outtmpls) == 2
    assert outtmpls[0] != outtmpls[1]


def test_download_audio_returns_file_path(monkeypatch, isolated_storage):
    monkeypatch.setattr(
        ads,
        "download_audio_with_metadata",
        lambda link: ads.AudioDownload(file_path="media/a.m4a", title="T"),
    )
    assert (
        ads.download_audio("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        == "media/a.m4a"
    )


def test_delete_downloaded_audio_inside_media_root(isolated_storage):
    target = isolated_storage["media"] / "temp.m4a"
    target.write_bytes(b"data")
    assert ads.delete_downloaded_audio(str(target)) is True
    assert not target.exists()


def test_delete_downloaded_audio_missing_file(isolated_storage):
    missing = isolated_storage["media"] / "missing.m4a"
    assert ads.delete_downloaded_audio(str(missing)) is False


def test_delete_downloaded_audio_rejects_outside_media_root(isolated_storage, tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("keep me", encoding="utf-8")
    assert ads.delete_downloaded_audio(str(outside)) is False
    assert outside.exists()
