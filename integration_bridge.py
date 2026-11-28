"""Connect NAO interaction server to FastAPI."""

import requests
from pathlib import Path

API_URL = "http://127.0.0.1:8000"

QUESTION_MAP = {
    "Q1": 1,
    "Q2": 2,
    "Q3": 3,
    "Q4": 4
}


# ---------- API Communication ----------

def backend_request(method, endpoint, **kwargs):
    response = requests.request(
        method,
        API_URL + endpoint,
        timeout=kwargs.pop("timeout", 30),
        **kwargs
    )
    response.raise_for_status()
    return response.json()


def check_backend():
    return backend_request("GET", "/")


def scenario_data(session_id, question):
    return {
        "session_id": session_id,
        "scenario_id": QUESTION_MAP[question]
    }


# ---------- Session Management ----------

def start_session():
    return backend_request(
        "POST", "/api/session/start"
    )["session_id"]


def start_scenario(session_id, question):
    return backend_request(
        "POST", "/api/scenario/start",
        json=scenario_data(session_id, question)
    )


def complete_scenario(session_id, question):
    return backend_request(
        "POST", "/api/scenario/complete",
        json=scenario_data(session_id, question)
    )


def end_session(session_id, reason=None):
    return backend_request(
        "POST", "/api/session/end",
        json={
            "session_id": session_id,
            "reason": reason
        }
    )


def get_report(session_id):
    return backend_request(
        "GET", f"/api/session/{session_id}/report"
    )


# ---------- Audio Evaluation ----------

def evaluate_audio(
    session_id, question, audio_path,
    attempt=1, response_time=None
):
    audio_path = Path(audio_path)

    data = scenario_data(session_id, question)
    data["attempt"] = attempt

    if response_time is not None:
        data["response_time"] = response_time

    with audio_path.open("rb") as audio:
        return backend_request(
            "POST", "/api/audio/evaluate",
            data=data,
            files={"audio": (audio_path.name, audio, "audio/wav")},
            timeout=360
        )


def transcribe_confirmation(audio_path):
    audio_path = Path(audio_path)

    with audio_path.open("rb") as audio:
        response = backend_request(
            "POST", "/api/audio/upload",
            files={"audio": (audio_path.name, audio, "audio/wav")},
            timeout=360
        )

    return response["transcript"]


# ---------- Interaction Logging ----------

def log_no_response(session_id, question, attempt):
    return backend_request(
        "POST", "/api/scenario/recovery",
        json={
            **scenario_data(session_id, question),
            "attempt": attempt,
            "action": "retry",
            "reason": "no_response"
        }
    )


def log_confirmation(
    session_id, question, attempt,
    confirmation, transcript=""
):
    return backend_request(
        "POST", "/api/confirmation/log",
        json={
            **scenario_data(session_id, question),
            "attempt": attempt,
            "confirmation": confirmation,
            "transcript": transcript
        }
    )


def log_camera_issue(session_id, question, stage, reason):
    return backend_request(
        "POST", "/api/camera/issue",
        json={
            **scenario_data(session_id, question),
            "stage": stage,
            "reason": str(reason)
        }
    )


def safe_log_camera_issue(session_id, question, stage, reason):
    try:
        log_camera_issue(session_id, question, stage, reason)
    except requests.RequestException as error:
        print("[CAMERA] Could not save issue:", error, flush=True)


# ---------- Facial Expression Processing ----------

def upload_frame(session_id, question, image_path):
    image_path = Path(image_path)

    with image_path.open("rb") as frame:
        return backend_request(
            "POST", "/api/camera/session-frame",
            data=scenario_data(session_id, question),
            files={"frame": (image_path.name, frame, "image/jpeg")}
        )


def evaluate_face(session_id, question, image_file):
    return backend_request(
        "POST", "/api/facial/evaluate",
        json=scenario_data(session_id, question),
        params={"image_file": image_file},
        timeout=120
    )


def process_camera_frames(session_id, question, image_paths):
    results = []

    for image_path in image_paths:
        image_path = Path(image_path)
        result = {"local_file": str(image_path)}

        try:
            uploaded = upload_frame(
                session_id, question, image_path
            )
            result["image_file"] = uploaded["image_file"]

        except (requests.RequestException, OSError) as error:
            result["status"] = "Upload failed"

            safe_log_camera_issue(
                session_id, question, "upload", error
            )

            results.append(result)
            continue

        try:
            evaluation = evaluate_face(
                session_id,
                  question,
                result["image_file"]
                )
            result["status"] = "Analyzed"
            result["facial_result"] = evaluation["facial_result"]

        except requests.RequestException as error:
            response = getattr(error, "response", None)

            if response is not None and response.status_code == 422:
                result["status"] = "Analysis unavailable"
            else:
                result["status"] = "Analysis failed"

            safe_log_camera_issue(
                session_id, question, "analysis", error
            )

        results.append(result)

        print(
            "[CAMERA]", image_path.name,
            result["status"], flush=True
        )

    return results


if __name__ == "__main__":
    print(check_backend())