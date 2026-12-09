from types import SimpleNamespace

from services import audio_transcribe_service as ats


def test_transcription_succeeded():
    assert ats.transcription_succeeded("Hello world") is True
    assert ats.transcription_succeeded("") is False
    assert ats.transcription_succeeded(None) is False
    assert ats.transcription_succeeded("Transcription Failed: oops") is False


def test_transcribe_audio_whisper_missing_file(tmp_path):
    missing = tmp_path / "nope.m4a"
    result = ats.transcribe_audio_whisper(str(missing))
    assert result.startswith(ats.TRANSCRIPTION_FAILED_PREFIX)
    assert "File not found" in result


def test_transcribe_audio_whisper_success(monkeypatch, tmp_path):
    audio = tmp_path / "sample.m4a"
    audio.write_bytes(b"fake audio")

    class FakeBatchedModel:
        def transcribe(self, file_path, batch_size=16, vad_filter=True, beam_size=5):
            assert file_path == str(audio)
            return (
                [SimpleNamespace(text="First"), SimpleNamespace(text="second")],
                SimpleNamespace(duration=12.3),
            )

    monkeypatch.setattr(ats, "getmodel", lambda: FakeBatchedModel())
    result = ats.transcribe_audio_whisper(str(audio))
    assert result == "First second"
    assert ats.transcription_succeeded(result) is True


def test_transcribe_audio_whisper_handles_exception(monkeypatch, tmp_path):
    audio = tmp_path / "sample.m4a"
    audio.write_bytes(b"fake audio")

    def boom():
        raise RuntimeError("model crash")

    monkeypatch.setattr(ats, "getmodel", boom)
    result = ats.transcribe_audio_whisper(str(audio))
    assert result.startswith(ats.TRANSCRIPTION_FAILED_PREFIX)
