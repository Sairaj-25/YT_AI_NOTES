import time

import pytest

from api.v1.endpoints.auth import make_state, verify_state
from core.config import Settings
from core.oauth import normalize_callback_url


def test_make_and_verify_state_roundtrip():
    secret = "super-secret-key"
    state = make_state(secret)
    assert verify_state(state, secret) is True
    assert verify_state(state, "wrong-secret") is False


def test_verify_state_rejects_tampered_and_expired(monkeypatch):
    secret = "super-secret-key"
    state = make_state(secret)
    nonce, ts, sig = state.split(".")

    assert verify_state(f"{nonce}.{ts}.{'0' * 64}", secret) is False
    assert verify_state("invalid", secret) is False
    assert verify_state("", secret) is False

    # Simulate expiry
    monkeypatch.setattr(time, "time", lambda: int(ts) + 601)
    assert verify_state(state, secret, max_age=600) is False


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        ("  http://localhost:8000/cb  ", "http://localhost:8000/cb"),
        ('"http://localhost:8000/cb"', "http://localhost:8000/cb"),
        ("'http://localhost:8000/cb'", "http://localhost:8000/cb"),
    ],
)
def test_normalize_callback_url(raw: str, expected: str):
    assert normalize_callback_url(raw) == expected


@pytest.mark.parametrize(
    ("raw_debug", "expected"),
    [
        ("release", False),
        ("PROD", False),
        ("production", False),
        ("debug", True),
        ("dev", True),
        ("DEVELOPMENT", True),
        (True, True),
        (False, False),
    ],
)
def test_settings_parse_debug(raw_debug, expected):
    assert Settings.parse_debug(raw_debug) is expected
