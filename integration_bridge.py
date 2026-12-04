
# Responsible: Reem & Shahad
# This file connects nao with our backend and sends requests
# to process the audio, images and manage the session.
import requests
from pathlib import Path
import os
import time
import subprocess
import threading
import webbrowser

# ---------- Configuration ----------

API_URL = "http://127.0.0.1:8000"

QUESTION_MAP = {
    "Q1": 1,
    "Q2": 2,
    "Q3": 3,
    "Q4": 4
}


# ---------- Backend Communication ----------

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

    return backend_request(
        "GET",
        "/"
    )


def scenario_data(session_id, question):

    return {
        "session_id": session_id,
        "scenario_id": QUESTION_MAP[question]
    }


# ---------- Session Management ----------

def start_session():

    return backend_request(
        "POST",
        "/api/session/start"
    )["session_id"]


def start_scenario(session_id, question):

    return backend_request(
        "POST",
        "/api/scenario/start",
        json=scenario_data(
            session_id,
            question
        )
    )


def complete_scenario(session_id, question):

    return backend_request(
        "POST",
        "/api/scenario/complete",
        json=scenario_data(
            session_id,
            question
        )
    )

def open_report_after_nao(session_id):

    nao_ip = os.environ["NAO_IP"]
    behavior = ".lastUploadedChoregrapheBehavior/behavior_1"

    # Wait until NAO finishes the goodbye
    deadline = time.monotonic() + 120

    while time.monotonic() < deadline:

        try:
            result = subprocess.run(
                [
                    "ssh",
                    "-o", "BatchMode=yes",
                    "-o", "ConnectTimeout=5",
                    f"nao@{nao_ip}",
                    f"qicli call ALBehaviorManager.isBehaviorRunning {behavior}"
                ],
                capture_output=True,
                text=True,
                timeout=10
            )

            if result.returncode == 0 and result.stdout.strip() == "false":

                report_url = f"{API_URL}/api/session/{session_id}/report/view"

                webbrowser.open(report_url)
                print("Session report:", report_url)
                return

        except (OSError, subprocess.TimeoutExpired) as error:
            print("NAO status check failed:", error)

        time.sleep(1)

    print("Could not confirm that NAO finished.")
    print(f"{API_URL}/api/session/{session_id}/report/view")
    
def end_session(session_id, reason=None):

    data = {
        "session_id": session_id
    }

    if reason is not None:
        data["reason"] = reason

    result = backend_request(
        "POST",
        "/api/session/end",
        json=data
    )

    # Open the report after NAO finishes
    threading.Thread(
        target=open_report_after_nao,
        args=(session_id,),
        daemon=True
    ).start()

    return result

def get_report(session_id):

    return backend_request(
        "GET",
        f"/api/session/{session_id}/report"
    )


# ---------- Audio Processing ----------

def evaluate_audio(
    session_id,
    question,
    audio_path,
    attempt=1,
    response_time=None
):

    audio_path = Path(audio_path)

    data = scenario_data(
        session_id,
        question
    )

    data["attempt"] = attempt

    if response_time is not None:

        data["response_time"] = response_time

    with audio_path.open("rb") as audio:

        return backend_request(
            "POST",
            "/api/audio/evaluate",
            data=data,
            files={
                "audio": (
                    audio_path.name,
                    audio,
                    "audio/wav"
                )
            },
            timeout=360
        )


def transcribe_confirmation(audio_path):

    audio_path = Path(audio_path)

    with audio_path.open("rb") as audio:

        result = backend_request(
            "POST",
            "/api/audio/upload",
            files={
                "audio": (
                    audio_path.name,
                    audio,
                    "audio/wav"
                )
            },
            timeout=360
        )

    return result["transcript"]


# ---------- No Response ----------

def log_no_response(
    session_id,
    question,
    attempt
):

    data = scenario_data(
        session_id,
        question
    )

    data.update(
        attempt=attempt,
        action="retry",
        reason="no_response"
    )

    return backend_request(
        "POST",
        "/api/scenario/recovery",
        json=data
    )


# ---------- Confirmation ----------

def log_confirmation(
    session_id,
    question,
    attempt,
    confirmation,
    transcript
):

    data = scenario_data(
        session_id,
        question
    )

    data.update(
        attempt=attempt,
        confirmation=confirmation,
        transcript=transcript
    )

    return backend_request(
        "POST",
        "/api/confirmation/log",
        json=data
    )


# ---------- Camera Error Logging ----------

def log_camera_issue(
    session_id,
    question,
    stage,
    reason
):

    data = scenario_data(
        session_id,
        question
    )

    data.update(
        stage=stage,
        reason=str(reason)
    )

    return backend_request(
        "POST",
        "/api/camera/issue",
        json=data
    )


def safe_log_camera_issue(
    session_id,
    question,
    stage,
    reason
):

    try:

        return log_camera_issue(
            session_id,
            question,
            stage,
            reason
        )

    except requests.RequestException as error:

        print(
            "[CAMERA] Issue logging failed:",
            error,
            flush=True
        )


# ---------- Camera Upload ----------

def upload_frame(
    session_id,
    question,
    image_path
):

    image_path = Path(image_path)

    with image_path.open("rb") as frame:

        return backend_request(
            "POST",
            "/api/camera/session-frame",
            data=scenario_data(
                session_id,
                question
            ),
            files={
                "frame": (
                    image_path.name,
                    frame,
                    "image/jpeg"
                )
            },
            timeout=120
        )


# ---------- Facial Expression Analysis ----------

def evaluate_face(
    session_id,
    question,
    image_file
):

    return backend_request(
        "POST",
        "/api/facial/evaluate",
        json=scenario_data(
            session_id,
            question
        ),
        params={
            "image_file": image_file
        },
        timeout=120
    )


# ---------- Camera Processing Pipeline ----------

def process_camera_frames(
    session_id,
    question,
    image_paths
):

    """Process each distinct local image independently."""

    results = []
    seen = set()

    for path in image_paths:

        path = Path(path).resolve()

        # Prevent duplicate processing within this batch.
        if path in seen:
            continue

        seen.add(path)

        result = {
            "local_file": path.name
        }

        # Upload image.

        try:

            uploaded = upload_frame(
                session_id,
                question,
                path
            )

            result["image_file"] = (
                uploaded["image_file"]
            )

        except (
            requests.RequestException,
            OSError,
            KeyError,
            ValueError
        ) as error:

            result.update(
                status="Upload failed",
                error=str(error)
            )

            safe_log_camera_issue(
                session_id,
                question,
                "upload",
                f"{path.name}: {error}"
            )

            results.append(result)

            continue

        # Analyze the specific uploaded image.

        try:

            evaluation = evaluate_face(
                session_id,
                question,
                result["image_file"]
            )

            result.update(
                status="Analyzed",
                facial_result=evaluation["facial_result"]
            )

        except (
            requests.RequestException,
            KeyError,
            ValueError
        ) as error:

            status = "Analysis failed"

            if (
                isinstance(error, requests.HTTPError)
                and error.response is not None
                and error.response.status_code == 422
            ):

                status = "Analysis unavailable"

            result.update(
                status=status,
                error=str(error)
            )

            safe_log_camera_issue(
                session_id,
                question,
                "analysis",
                f"{path.name}: {error}"
            )

        print(
            "[CAMERA]",
            path.name,
            result["status"],
            flush=True
        )

        results.append(result)

    return results


# ---------- Backend Connection Test ----------

if __name__ == "__main__":

    print(check_backend())
