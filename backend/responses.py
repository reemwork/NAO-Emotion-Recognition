# Responsible: Reem
# This file checks if the childs answer is correct or not.
# Facial expressions dont affect the answer evaluation.

import requests
from fastapi import APIRouter, HTTPException

import backend
from backend.schemas import ChildResponse
from backend.state import SESSION_LOCK

# settings

router = APIRouter(tags=["Verbal Emotion Evaluation"]) #allows us to devide the backend

VALID_EMOTIONS = {
    "Happy",
    "Sad",
    "Angry",
    "Neutral",
    "Unclear"
}

_processing_attempts = set()


# helper functions

def _backend():
    return backend.app


# make sure the session and scenario are valid
def _validate_response(ctx, data):

    session = ctx.sessions.get(data.session_id)

    if session is None:
        raise HTTPException(
            404, "Session not found."
        )

    if session.get("status") != "active":
        raise HTTPException(
            409, "Session has already ended."
        )

    progress = session.get(
        "scenario_progress", {}
    ).get(str(data.scenario_id), {})

    if (
        session.get("active_scenario_id") != data.scenario_id
        or progress.get("status") != "in_progress"
    ):
        raise HTTPException(
            409,
            "Response does not match the active scenario."
        )

    scenario = next(
        (
            item for item in ctx.scenarios_db
            if item["scenario_id"] == data.scenario_id
        ),
        None
    )

    if scenario is None:
        raise HTTPException(
            404, "Scenario not found."
        )

    # make sure this attempt wasnt already submitted
    if any(
        result["scenario_id"] == data.scenario_id
        and result.get("attempt", 1) == data.attempt
        for result in session["results"]
    ):
        raise HTTPException(
            409,
            "Response already submitted for this attempt."
        )

    return session, scenario


# evaluate the childs answer

@router.post("/api/response/submit")
def submit_response(data: ChildResponse):

    ctx = _backend()

    spoken_text = data.spoken_text.strip()

    if not spoken_text:
        raise HTTPException(
            400, "Response cannot be empty."
        )

    attempt_key = (
        data.session_id,
        data.scenario_id,
        data.attempt
    )

# session lock is used to prevent multiple threads from modifying the same session data at the same time
    with SESSION_LOCK:

        session, scenario = _validate_response(
            ctx, data
        )

        if attempt_key in _processing_attempts:
            raise HTTPException(
                409,
                "This attempt is already being processed."
            )

        reference_label = scenario["reference_label"]

        _processing_attempts.add(attempt_key)

#Qwen outside the lock because other process needs the session data 
    try:
        try:

            predicted_emotion = ctx.classify_emotion(
                spoken_text
            )

            if predicted_emotion not in VALID_EMOTIONS:
                raise RuntimeError(
                    "Invalid emotion classification."
                )

        except ( 
            requests.RequestException,
            RuntimeError
        ) as error:

            with SESSION_LOCK:

                session = ctx.sessions.get(
                    data.session_id
                )

                if (
                    session is not None
                    and session.get("status") == "active"
                    and session.get("active_scenario_id")
                    == data.scenario_id
                ):

                    ctx.record_scenario_issue(
                        session,
                        data.scenario_id,
                        "processing_failed"
                    )

            print(
                "MLLM classification failed:",
                error,
                flush=True
            )

            raise HTTPException(
                503,
                "Emotion classification is unavailable."
            ) from error

        # compare the predicted emotion with the correct label

        if predicted_emotion == "Unclear":

            evaluation = "Unclear"

        elif predicted_emotion == reference_label:

            evaluation = "Correct"

        else:

            evaluation = "Incorrect"

        # prepare the result before saving it
        result = {
            "scenario_id": data.scenario_id,
            "attempt": data.attempt,
            "response_time": data.response_time,
            "reference_label": reference_label,
            "spoken_text": spoken_text,
            "predicted_emotion": predicted_emotion,
            "evaluation": evaluation
        }

        # check the session again and save the result

        with SESSION_LOCK:

            session, _ = _validate_response(
                ctx, data
            )

            session["results"].append(result)

            try:

                ctx.save_sessions()

            except Exception:

                # remove the result if saving failed
                session["results"].remove(result)

                raise

            total_responses = len(
                session["results"]
            )

        return {
            "status": "success",
            "session_id": data.session_id,
            "saved_result": result,
            "total_responses": total_responses
        }

    finally:

        # remove the attempt from the processing list when we finish

        with SESSION_LOCK:

            _processing_attempts.discard(
                attempt_key
            )
