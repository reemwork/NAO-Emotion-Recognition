import importlib
import sys
import wave

from io import BytesIO
from types import ModuleType
from unittest.mock import Mock

import pytest
from fastapi import HTTPException


# Isolate Whisper from audio validation tests
@pytest.fixture
def audio_module(monkeypatch):

    fake_whisper = ModuleType(
        "backend.transcribe_audio"
    )

    fake_whisper.model = Mock()
    fake_whisper.transcribe_audio = Mock()

    monkeypatch.setitem(
        sys.modules,
        "backend.transcribe_audio",
        fake_whisper
    )

    return importlib.import_module("backend.audio")


# Generate a valid WAV recording in memory
def create_valid_wav():

    buffer = BytesIO()

    with wave.open(buffer, "wb") as recording:

        recording.setnchannels(1)
        recording.setsampwidth(2)
        recording.setframerate(16000)

        recording.writeframes(
            b"\x00\x00" * 16000
        )

    return buffer.getvalue()


# UT-01: Valid WAV file
def test_valid_wav(audio_module):

    audio_data = create_valid_wav()

    result = audio_module._validate_wav(
        audio_data
    )

    assert result["channels"] == 1
    assert result["sample_rate"] == 16000
    assert result["sample_width"] == 2
    assert result["duration"] == pytest.approx(1.0)


# UT-02: Invalid WAV file
def test_invalid_wav(audio_module):

    audio_data = b"This is not a WAV file."

    with pytest.raises(HTTPException) as error:

        audio_module._validate_wav(audio_data)

    assert error.value.status_code == 400

    assert error.value.detail == "Invalid WAV file."