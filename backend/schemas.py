# Responsible: Reem
# This file defines the data our backend receives
# and makes sure the values are valid.

from typing import Literal
from pydantic import BaseModel, Field


# data we need from the childs answer
class ChildResponse(BaseModel):
    session_id: str
    scenario_id: int
    spoken_text: str
    attempt: int = Field(default=1, ge=1)
    response_time: float | None = Field(default=None, ge=0)


# identify the session and scenario
class ScenarioEvent(BaseModel):
    session_id: str
    scenario_id: int


# data needed to end the session
class SessionEnd(BaseModel):
    session_id: str
    reason: str | None = Field(default=None, max_length=200)


# retry or skip the scenario if something went wrong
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


# save the childs confirmation answer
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


# save camera errors and where they happend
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


# facial expression label and model confidence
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