
"""NAO audio API and verbal response integration."""

import os
import json
import wave
import math
import subprocess

from io import BytesIO
from pathlib import Path
from threading import Lock
from uuid import uuid4

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    UploadFile
)

import backend

from backend.state import SESSION_LOCK

from backend.transcribe_audio import (
    model as whisper_model,
    transcribe_audio
)


# ---------- Configuration ----------

router = APIRouter(tags=["Audio / Speech-to-Text"])

MAX_AUDIO_BYTES = 20 * 1024 * 1024

SCP_TIMEOUT = 60

_whisper_lock = Lock()

_processing_audio = set()


# ---------- Shared Helpers ----------

def _backend():
    return backend.app


def load_nao_ip():

    env_ip = os.environ.get(
        "NAO_IP", ""
    ).strip()

    if env_ip:
        return env_ip

    config_path = (
        _backend().ROOT
        / "nao_connection.json"
    )

    if config_path.is_file():

        try:

            with config_path.open(
                "r",
                encoding="utf-8-sig"
            ) as file:

                return json.load(file).get(
                    "nao_ip"
                )

        except (OSError, ValueError):
            return None

    return None


# ---------- WAV Validation ----------

def _validate_wav(data):

    if (
        not data
        or len(data) > MAX_AUDIO_BYTES
    ):

        raise HTTPException(
            400,
            "Audio must be non-empty and at most 20 MB."
        )

    if (
        len(data) < 12
        or data[:4] != b"RIFF"
        or data[8:12] != b"WAVE"
    ):

        raise HTTPException(
            400,
            "Invalid WAV file."
        )

    try:

        with wave.open(
            BytesIO(data), "rb"
        ) as recording:

            channels = recording.getnchannels()

            sample_rate = recording.getframerate()

            sample_width = recording.getsampwidth()

            frame_count = recording.getnframes()

            if (
                channels <= 0
                or sample_rate <= 0
                or sample_width <= 0
                or frame_count <= 0
            ):

                raise ValueError(
                    "Invalid WAV parameters."
                )

            frames = recording.readframes(
                frame_count
            )

            expected_bytes = (
                frame_count
                * channels
                * sample_width
            )

            if len(frames) != expected_bytes:

                raise ValueError(
                    "Incomplete WAV recording."
                )

    except (
        wave.Error,
        EOFError,
        ValueError
    ) as error:

        raise HTTPException(
            400,
            "Invalid or incomplete WAV recording."
        ) from error

    return {
        "channels": channels,
        "sample_rate": sample_rate,
        "sample_width": sample_width,
        "duration": frame_count / sample_rate
    }


def _read_wav(audio):

    filename = audio.filename or ""

    if not filename.lower().endswith(".wav"):

        raise HTTPException(
            400,
            "Only WAV audio files are supported."
        )

    data = audio.file.read(
        MAX_AUDIO_BYTES + 1
    )

    metadata = _validate_wav(data)

    return data, metadata


# ---------- Session Validation ----------

def _validate_audio_target(
    ctx,
    session_id,
    scenario_id,
    attempt
):

    session = ctx.sessions.get(
        session_id
    )

    if session is None:

        raise HTTPException(
            404,
            "Session not found."
        )

    if session.get("status") != "active":

        raise HTTPException(
            409,
            "Session has already ended."
        )

    if not any(
        item["scenario_id"] == scenario_id
        for item in ctx.scenarios_db
    ):

        raise HTTPException(
            404,
            "Scenario not found."
        )

    progress = session.get(
        "scenario_progress", {}
    ).get(str(scenario_id), {})

    if (
        session.get("active_scenario_id") != scenario_id
        or progress.get("status") != "in_progress"
    ):

        raise HTTPException(
            409,
            "Audio does not match the active scenario."
        )

    if any(
        result["scenario_id"] == scenario_id
        and result.get("attempt", 1) == attempt
        for result in session["results"]
    ):

        raise HTTPException(
            409,
            "Response already submitted for this attempt."
        )

    return session


def _record_audio_issue(
    ctx,
    session_id,
    scenario_id,
    reason
):

    with SESSION_LOCK:

        session = ctx.sessions.get(
            session_id
        )

        if (
            session is not None
            and session.get("status") == "active"
            and session.get("active_scenario_id")
            == scenario_id
        ):

            ctx.record_scenario_issue(
                session,
                scenario_id,
                reason
            )


# ---------- Standalone Audio Upload ----------

@router.post("/api/audio/upload")
def upload_nao_audio(
    audio: UploadFile = File(...)
):

    ctx = _backend()

    audio_data, metadata = _read_wav(audio)

    folder = (
        ctx.ROOT
        / "data"
        / "nao_audio"
    )

    folder.mkdir(
        parents=True,
        exist_ok=True
    )

    recording_id = uuid4().hex

    audio_path = (
        folder
        / f"response_{recording_id}.wav"
    )

    text_path = (
        folder
        / f"response_{recording_id}.txt"
    )

    audio_path.write_bytes(audio_data)

    try:

        with _whisper_lock:

            transcript = ctx.transcribe_audio(
                str(audio_path)
            )

        if not isinstance(transcript, str):

            raise RuntimeError(
                "Invalid transcription output."
            )

        transcript = transcript.strip()

        text_path.write_text(
            transcript,
            encoding="utf-8"
        )

    except Exception as error:

        audio_path.unlink(missing_ok=True)

        text_path.unlink(missing_ok=True)

        raise HTTPException(
            500,
            "Audio transcription failed."
        ) from error

    return {
        "status": "success",
        "message": "NAO audio saved and transcribed successfully",
        "audio_file": str(audio_path),
        "text_file": str(text_path),
        "transcript": transcript,
        "audio_metadata": metadata
    }


# ---------- Legacy NAO Audio Transfer ----------

@router.post("/api/audio/capture")
def capture_nao_audio():

    ctx = _backend()

    nao_ip = load_nao_ip()

    if not nao_ip:

        raise HTTPException(
            503,
            "NAO IP is not configured."
        )

    remote_audio = (
        "/home/nao/recordings/"
        "microphones/response.wav"
    )

    folder = (
        ctx.ROOT
        / "data"
        / "nao_audio"
    )

    folder.mkdir(
        parents=True,
        exist_ok=True
    )

    audio_path = (
        folder
        / f"response_{uuid4().hex}.wav"
    )

    try:

        subprocess.run(
            [
                "scp",
                "-o", "BatchMode=yes",
                "-o", "ConnectTimeout=10",
                f"nao@{nao_ip}:{remote_audio}",
                str(audio_path)
            ],
            check=True,
            timeout=SCP_TIMEOUT
        )

    except (
        subprocess.SubprocessError,
        OSError
    ) as error:

        audio_path.unlink(missing_ok=True)

        raise HTTPException(
            502,
            "Failed to download audio from NAO."
        ) from error

    try:

        with audio_path.open("rb") as file:

            data = file.read(
                MAX_AUDIO_BYTES + 1
            )

        metadata = _validate_wav(data)

    except (HTTPException, OSError) as error:

        audio_path.unlink(missing_ok=True)

        raise HTTPException(
            502,
            "NAO returned an invalid audio recording."
        ) from error

    return {
        "status": "success",
        "message": "NAO audio downloaded successfully",
        "audio_file": str(audio_path),
        "audio_metadata": metadata
    }


# ---------- Session Audio Evaluation ----------

@router.post("/api/audio/evaluate")
def evaluate_audio(
    session_id: str = Form(...),
    scenario_id: int = Form(...),
    audio: UploadFile = File(...),
    attempt: int = Form(1, ge=1),
    response_time: float | None = Form(None, ge=0)
):

    ctx = _backend()

    if response_time is not None:

        if (
            not math.isfinite(response_time)
            or response_time < 0
        ):

            raise HTTPException(
                400,
                "Invalid response time."
            )

    attempt_key = (
        session_id,
        scenario_id,
        attempt
    )

    # Validate and reserve the audio attempt.

    with SESSION_LOCK:

        _validate_audio_target(
            ctx,
            session_id,
            scenario_id,
            attempt
        )

        if attempt_key in _processing_audio:

            raise HTTPException(
                409,
                "Audio attempt is already being processed."
            )

        _processing_audio.add(
            attempt_key
        )

    audio_path = None

    response_saved = False

    try:

        # Step 1: Validate the WAV file.

        audio_data, metadata = _read_wav(
            audio
        )

        audio_folder = (
            ctx.ROOT
            / "data"
            / "session_audio"
            / session_id
        )

        audio_folder.mkdir(
            parents=True,
            exist_ok=True
        )

        audio_path = (
            audio_folder
            / (
                f"scenario_{scenario_id}_"
                f"attempt_{attempt}_"
                f"{uuid4().hex}.wav"
            )
        )

        audio_path.write_bytes(
            audio_data
        )

        print(
            "[AUDIO]",
            f"Scenario: {scenario_id}",
            f"Attempt: {attempt}",
            f"Duration: {metadata['duration']:.2f}s",
            flush=True
        )

        # Step 2: Whisper speech-to-text.
        # Keep inference outside SESSION_LOCK.

        try:

            with _whisper_lock:

                whisper_result = (
                    ctx.whisper_model.transcribe(
                        str(audio_path),
                        language="en",
                        fp16=False
                    )
                )

            transcript = whisper_result[
                "text"
            ].strip()

        except Exception as error:

            _record_audio_issue(
                ctx,
                session_id,
                scenario_id,
                "transcription_failed"
            )

            raise HTTPException(
                500,
                "Audio transcription failed."
            ) from error

        if not transcript:

            _record_audio_issue(
                ctx,
                session_id,
                scenario_id,
                "no_speech_recognized"
            )

            raise HTTPException(
                422,
                "No speech was recognized."
            )

        # Step 3: Evaluate the verbal response
        # through the existing Qwen integration.

        response = ctx.submit_response(
            ctx.ChildResponse(
                session_id=session_id,
                scenario_id=scenario_id,
                spoken_text=transcript,
                attempt=attempt,
                response_time=response_time
            )
        )

        response_saved = True

        # Step 4: Attach the audio source.

        relative_audio_path = (
            audio_path
            .relative_to(ctx.ROOT)
            .as_posix()
        )

        with SESSION_LOCK:

            session = ctx.sessions.get(
                session_id
            )

            if session is None:

                raise HTTPException(
                    409,
                    "Session is no longer available."
                )

            saved_result = next(
                (
                    result
                    for result in session["results"]
                    if (
                        result["scenario_id"]
                        == scenario_id

                        and result.get("attempt", 1)
                        == attempt
                    )
                ),
                None
            )

            if saved_result is None:

                raise HTTPException(
                    500,
                    "Saved verbal result was not found."
                )

            saved_result["audio_file"] = (
                relative_audio_path
            )

            saved_result["audio_metadata"] = (
                metadata
            )

            ctx.save_sessions()

            response["saved_result"] = (
                saved_result.copy()
            )

        return response

    finally:

        # Remove unsuccessful recordings only.
        # Preserve audio if a verbal result was saved.

        if (
            audio_path is not None
            and not response_saved
        ):

            audio_path.unlink(
                missing_ok=True
            )

        with SESSION_LOCK:

            _processing_audio.discard(
                attempt_key
            )
