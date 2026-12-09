import logging

from yt_dlp import YoutubeDL

from services.youtube_url_service import is_valid_youtube_url

logger = logging.getLogger(__name__)


def get_yt_title(link: str) -> str | None:
    if not is_valid_youtube_url(link):
        logger.warning("Refusing title fetch for non-YouTube URL: %s", link)
        return None

    try:
        with YoutubeDL({"noplaylist": True, "quiet": True}) as ydl:
            info = ydl.extract_info(link, download=False)
            if not info:
                return None
            return info.get("title", "Unknown Title")
    except Exception as e:
        logger.error(f"Youtube title error: {e}")
        return None
