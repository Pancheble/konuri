import wave
from pathlib import Path

import pytest


@pytest.fixture
def sample(tmp_path: Path) -> Path:
    """짧은 샘플 원고: 0.5초짜리 44.1kHz 스테레오 wav."""
    path = tmp_path / "원고 샘플.wav"
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(44100)
        f.writeframes(b"\0\0\0\0" * 22050)
    return path
