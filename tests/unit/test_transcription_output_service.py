from pathlib import Path

from services import transcription_output_service as tos


def test_safe_transcription_filename_sanitizes_unsafe_chars():
    filename = tos.safe_transcription_filename('  My: Video / "Part 1"? *<>|  ')
    assert filename == "My Video Part 1.txt"


def test_safe_transcription_filename_handles_empty_or_dots_only():
    assert tos.safe_transcription_filename("") == "transcription.txt"
    assert tos.safe_transcription_filename("...   ") == "transcription.txt"
    assert tos.safe_transcription_filename("///") == "transcription.txt"


def test_safe_transcription_filename_truncates_long_titles():
    long_title = "a" * 300
    filename = tos.safe_transcription_filename(long_title)
    assert filename.endswith(".txt")
    assert len(filename) == tos.FILENAME_MAX_LENGTH + 4


def test_save_transcription_text_writes_file(isolated_storage):
    output_dir: Path = isolated_storage["output"]
    saved = tos.save_transcription_text("hello world transcript", "Lecture: #1")
    assert saved is not None
    saved_path = Path(saved)
    assert saved_path.parent == output_dir
    assert saved_path.name == "Lecture #1.txt"
    assert saved_path.read_text(encoding="utf-8") == "hello world transcript"


def test_save_transcription_text_handles_oserror(monkeypatch, isolated_storage):
    def fail_write_text(self, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_text", fail_write_text)
    assert tos.save_transcription_text("abc", "Title") is None
