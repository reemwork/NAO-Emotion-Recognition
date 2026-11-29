
"""Independent facial analysis and observation storage for NAO sessions."""

import math

from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4

from fastapi import HTTPException

import backend

from backend.state import SESSION_LOCK
from backend.facial_classifier import FacialInferenceError


# ---------- Configuration ----------

_facial_lock = RLock()

VALID_FACIAL_EMOTIONS = {
    "angry",
    "disgust",
    "fear",
    "happy",
    "sad",
    "surprise",
    "neutral"
}


# ---------- Shared Helpers ----------

def _backend():
    return backend.app


def _observations(session, scenario_id):

    with SESSION_LOCK:

        return session.setdefault(
            "facial_observations", {}
        ).setdefault(
            str(scenario_id), []
        )


def _existing_observation(
    session,
    scenario_id,
    image_file
):

    with SESSION_LOCK:

        return next(
            (
                item
                for item in _observations(
                    session, scenario_id
                )
                if (
                    item.get("source") == "resmaskingnet"
                    and item.get("image_file") == image_file
                )
            ),
            None
        )


# ---------- Frame Validation ----------

def _validate_frame(
    session,
    scenario_id,
    image_file
):

    if session.get("status") != "active":

        raise HTTPException(
            409,
            "Session is not active."
        )

    progress = session.get(
        "scenario_progress", {}
    ).get(
        str(scenario_id), {}
    )

    if progress.get("status") not in {
        "in_progress",
        "completed",
        "skipped"
    }:

        raise HTTPException(
            409,
            "Scenario has not been started."
        )

    frames = session.get(
        "captured_frames", {}
    ).get(
        str(scenario_id), []
    )

    if image_file not in frames:

        raise HTTPException(
            404,
            "Image does not belong to this scenario."
        )


def _frame_path(image_file):

    root = _backend().ROOT.resolve()

    path = (root / image_file).resolve()

    if not path.is_relative_to(root):

        raise HTTPException(
            400,
            "Invalid stored frame path."
        )

    if not path.is_file():

        raise HTTPException(
            404,
            "Stored frame not found."
        )

    return path


# ---------- Prediction Validation ----------

def _validate_prediction(prediction):

    try:

        emotion = prediction[
            "dominant_emotion"
        ]

        confidence = float(
            prediction["confidence"]
        )

    except (
        KeyError,
        TypeError,
        ValueError
    ) as error:

        raise FacialInferenceError(
            "Invalid facial prediction."
        ) from error

    if (
        not isinstance(emotion, str)
        or emotion.lower() not in VALID_FACIAL_EMOTIONS
    ):

        raise FacialInferenceError(
            "Invalid facial emotion label."
        )

    if (
        not math.isfinite(confidence)
        or not 0.0 <= confidence <= 1.0
    ):

        raise FacialInferenceError(
            "Invalid facial confidence score."
        )

    return emotion, confidence


# ---------- Observation Storage ----------

def _store_observation(
    session,
    scenario_id,
    image_file,
    prediction
):

    emotion, confidence = _validate_prediction(
        prediction
    )

    observation = {
        "observation_id": str(uuid4()),
        "dominant_emotion": emotion,
        "confidence": confidence,
        "image_file": image_file,
        "source": "resmaskingnet",
        "recorded_at": datetime.now(
            timezone.utc
        ).isoformat()
    }

    with SESSION_LOCK:

        _validate_frame(
            session,
            scenario_id,
            image_file
        )

        observations = _observations(
            session,
            scenario_id
        )

        statuses = session.setdefault(
            "camera_analysis_status", {}
        )

        previous_status = statuses.get(
            image_file
        )

        observations.append(observation)

        statuses[image_file] = "Analyzed"

        try:

            _backend().save_sessions()

        except Exception:

            observations.remove(observation)

            if previous_status is None:

                statuses.pop(image_file, None)

            else:

                statuses[image_file] = (
                    previous_status
                )

            raise

    return observation


# ---------- Facial Analysis ----------

def _run_facial_analysis(
    session,
    scenario_id,
    image_file
):

    # Serialize facial inference and prevent
    # duplicate observations for the same frame.

    with _facial_lock:

        with SESSION_LOCK:

            _validate_frame(
                session,
                scenario_id,
                image_file
            )

            existing = _existing_observation(
                session,
                scenario_id,
                image_file
            )

            if existing is not None:

                return existing.copy(), True

        # Run ResMaskingNet outside SESSION_LOCK
        # so audio and session operations can continue.

        prediction = _backend().classify_facial_frame(
            _frame_path(image_file)
        )

        if prediction is None:

            return None, False

        # Revalidate and save after inference.

        with SESSION_LOCK:

            _validate_frame(
                session,
                scenario_id,
                image_file
            )

            existing = _existing_observation(
                session,
                scenario_id,
                image_file
            )

            if existing is not None:

                return existing.copy(), True

            observation = _store_observation(
                session,
                scenario_id,
                image_file,
                prediction
            )

            return observation.copy(), False
