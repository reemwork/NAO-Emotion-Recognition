"""Request schemas for NAO session management and evaluation."""

from typing import Literal
from pydantic import BaseModel, Field


class ChildResponse(BaseModel):
    session_id: str
    scenario_id: int
    spoken_text: str
    attempt: int = Field(default=1, ge=1)
    response_time: float | None = Field(default=None, ge=0)


class ScenarioEvent(BaseModel):
    session_id: str
    scenario_id: int


class SessionEnd(BaseModel):
    session_id: str
    reason: str | None = Field(default=None, max_length=200)


class ScenarioRecovery(BaseModel):
    session_id: str
    scenario_id: int

    attempt: int | None = Field(default=None, ge=1)

    action: Literal["retry", "skip"]

    reason: Literal[
        "no_response",
        "no_speech_recognized",
        "transcription_failed",
        "processing_failed"
    ]


class ConfirmationEvent(BaseModel):
    session_id: str
    scenario_id: int
    attempt: int = Field(ge=1)

    confirmation: Literal[
        "YES",
        "NO",
        "UNKNOWN",
        "NO_RESPONSE"
    ]

    transcript: str = ""


class CameraIssue(BaseModel):
    session_id: str
    scenario_id: int

    stage: Literal[
        "capture",
        "transfer",
        "upload",
        "analysis"
    ]

    reason: str


class FacialResult(BaseModel):
    session_id: str
    scenario_id: int

    dominant_emotion: Literal[
        "Happy",
        "Sad",
        "Angry",
        "Neutral",
        "Fear",
        "Surprise",
        "Disgust"
    ]

    confidence: float = Field(ge=0, le=1)