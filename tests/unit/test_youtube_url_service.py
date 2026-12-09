import pytest

from services.youtube_url_service import extract_video_id, normalize_youtube_url


@pytest.mark.parametrize(
    ("url", "expected_id"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtube.com/watch?v=dQw4w9WgXcQ&t=42s&list=PL123", "dQw4w9WgXcQ"),
        ("https://m.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ?t=15", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/v/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/e/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("  https://youtu.be/aB_12-XYz90  ", "aB_12-XYz90"),
    ],
)
def test_extract_video_id_valid_urls(url: str, expected_id: str):
    assert extract_video_id(url) == expected_id


@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        "not-a-url",
        "https://example.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/watch?v=short",
        "https://www.youtube.com/watch?v=toolong123456",
        "https://www.youtube.com/playlist?list=PL123456",
        "https://youtu.be/",
        "https://youtu.be/bad",
        "https://youtu.be/dQw4w9WgXcQtoolong",
        "https://www.youtube.com/shorts/dQw4w9WgXcQtoolong",
        "https://user:pass@www.youtube.com/watch?v=dQw4w9WgXcQ",
        "javascript:alert(1)",
    ],
)
def test_extract_video_id_invalid_urls(url: str):
    assert extract_video_id(url) is None


def test_normalize_youtube_url_canonicalizes_variants():
    canonical = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert normalize_youtube_url("https://youtu.be/dQw4w9WgXcQ?si=abc") == canonical
    assert (
        normalize_youtube_url("https://m.youtube.com/watch?v=dQw4w9WgXcQ&t=10")
        == canonical
    )
    assert (
        normalize_youtube_url("https://www.youtube.com/shorts/dQw4w9WgXcQ") == canonical
    )
    assert (
        normalize_youtube_url("https://www.youtube.com/embed/dQw4w9WgXcQ") == canonical
    )
