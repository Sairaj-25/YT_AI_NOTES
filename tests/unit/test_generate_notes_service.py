from types import SimpleNamespace

from services import generate_notes_service as gns


def test_generate_note_rejects_short_or_empty_transcript():
    assert gns.generate_note_from_transcription("").startswith("Error:")
    assert gns.generate_note_from_transcription("   too short   ").startswith("Error:")


def test_generate_note_returns_markdown(monkeypatch):
    class FakeModels:
        def generate_content(self, model, contents, config):
            assert "long enough transcript" in contents
            return SimpleNamespace(text="  ## Chapter · 01 Intro\n\n- Key point  ")

    fake_client = SimpleNamespace(models=FakeModels())
    monkeypatch.setattr(gns, "gemini_client", fake_client)

    transcript = "This is a long enough transcript to pass the minimum character check."
    result = gns.generate_note_from_transcription(transcript)
    assert result == "## Chapter · 01 Intro\n\n- Key point"


def test_generate_note_handles_empty_response(monkeypatch):
    class FakeModels:
        def generate_content(self, model, contents, config):
            return SimpleNamespace(text="")

    monkeypatch.setattr(gns, "gemini_client", SimpleNamespace(models=FakeModels()))
    result = gns.generate_note_from_transcription("A" * 50)
    assert result == "Error: Empty response from AI"


def test_generate_note_handles_api_exception(monkeypatch):
    class FakeModels:
        def generate_content(self, model, contents, config):
            raise RuntimeError("quota exceeded")

    monkeypatch.setattr(gns, "gemini_client", SimpleNamespace(models=FakeModels()))
    result = gns.generate_note_from_transcription("A" * 50)
    assert result.startswith("Error")
