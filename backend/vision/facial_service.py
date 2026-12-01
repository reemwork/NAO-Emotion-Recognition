
# Responsible: Reem
# This file connects the facial emotion model with our backend.
# It checks and saves the facial results seperately from the verbal answers.

import math

from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4

from fastapi import HTTPException

import backend

from backend.state import SESSION_LOCK
from backend.facial_classifier import FacialInferenceError


# settings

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


# helper functions

def _backend():
    return backend.app


# get the facial results for this scenario
def _observations(session, scenario_id):

    with SESSION_LOCK:

        return session.setdefault(
            "facial_observations", {}
        ).setdefault(
            str(scenario_id), []
        )


# check if we already analyzed this image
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


# check the captured images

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


# make sure the image exists and its inside our project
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


# check the model output

# make sure the emotion and confidence are valid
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


# save the facial results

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

        # add the facial result to the session
        observations.append(observation)

        statuses[image_file] = "Analyzed"

        try:

            _backend().save_sessions()

        except Exception:

            # undo the changes if saving failed
            observations.remove(observation)

            if previous_status is None:

                statuses.pop(image_file, None)

            else:

                statuses[image_file] = (
                    previous_status
                )

            raise

    return observation


# run facial analysis

def _run_facial_analysis(
    session,
    scenario_id,
    image_file
):

    # run one facial analysis at a time
    # so we dont analyze the same image twice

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

        # dont lock the session while the model is running
        # so the audio and other parts can keep working

        prediction = _backend().classify_facial_frame(
            _frame_path(image_file)
        )

        # no face detected in the image
        if prediction is None:

            return None, False

        # check the session again before saving the result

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
