"""NAO interaction server integrated with FastAPI."""

import socket
import tempfile
import re
import os
import json
import traceback

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from nao_camera import NAOCameraCapture

from integration_bridge import (
    QUESTION_MAP,
    check_backend,
    start_session,
    start_scenario,
    evaluate_audio,
    complete_scenario,
    end_session,
    backend_request,
    transcribe_confirmation,
    process_camera_frames,
    log_no_response,
    log_confirmation,
    safe_log_camera_issue
)


# ---------- Configuration ----------

HOST = "0.0.0.0"
PORT = 5005
MAX_AUDIO_BYTES = 20 * 1024 * 1024

current_session_id = None
current_question = None
current_camera = None
camera_context = None

camera_executor = ThreadPoolExecutor(max_workers=1)
pending_camera_jobs = []


def load_nao_ip():
    env_ip = os.environ.get("NAO_IP", "").strip()

    if env_ip:
        return env_ip

    config_path = Path(__file__).resolve().parent / "nao_connection.json"

    if config_path.is_file():
        with config_path.open("r", encoding="utf-8-sig") as file:
            return json.load(file).get("nao_ip")

    return None


NAO_IP = load_nao_ip()


# ---------- TCP Communication ----------

def receive_line(connection):
    data = bytearray()

    while not data.endswith(b"\n"):
        chunk = connection.recv(1)

        if not chunk:
            raise ConnectionError("Incomplete header.")

        data.extend(chunk)

        if len(data) > 4096:
            raise ValueError("Header too large.")

    return data.decode("utf-8").strip()


def receive_audio(connection, audio_size, path):
    if not 0 < audio_size <= MAX_AUDIO_BYTES:
        raise ValueError("Invalid audio size.")

    received = 0

    with open(path, "wb") as audio_file:
        while received < audio_size:
            chunk = connection.recv(
                min(4096, audio_size - received)
            )

            if not chunk:
                raise ConnectionError("Incomplete audio transfer.")

            audio_file.write(chunk)
            received += len(chunk)

    print("[AUDIO] Received:", received, "bytes", flush=True)


# ---------- Session Management ----------

def get_session_state():
    return backend_request(
        "GET", f"/api/session/{current_session_id}"
    )


def resolve_current_scenario():
    global current_question

    if current_question is None:
        return

    stop_current_camera()

    state = get_session_state()

    scenario_id = QUESTION_MAP[current_question]

    has_response = any(
        r["scenario_id"] == scenario_id
        for r in state["results"]
    )

    if has_response:
        complete_scenario(current_session_id, current_question)
        print("Scenario completed:", current_question, flush=True)

    else:
        progress = state["scenario_progress"].get(
            str(scenario_id), {}
        )

        recovery_events = progress.get("recovery_events", [])
        issues = progress.get("issues", [])

        if recovery_events:
            reason = recovery_events[-1]["reason"]
        elif issues:
            reason = issues[-1]["reason"]
        else:
            reason = "processing_failed"

        if reason not in {
            "no_response",
            "no_speech_recognized",
            "transcription_failed",
            "processing_failed"
        }:
            reason = "processing_failed"

        backend_request(
            "POST", "/api/scenario/recovery",
            json={
                "session_id": current_session_id,
                "scenario_id": scenario_id,
                "action": "skip",
                "reason": reason
            }
        )

        print("Scenario skipped:", current_question, flush=True)

    current_question = None


def ensure_scenario(question):
    global current_session_id, current_question

    if question not in QUESTION_MAP:
        raise ValueError("Unknown question.")

    if current_session_id is None:
        current_session_id = start_session()
        print("Session started:", current_session_id, flush=True)

    if current_question != question:
        resolve_current_scenario()
        start_scenario(current_session_id, question)

        current_question = question
        print("Scenario started:", question, flush=True)


# ---------- Verbal Emotion Processing ----------

def handle_emotion_audio(connection, parts):
    if len(parts) != 5:
        raise ValueError("Invalid EMOTION_AUDIO command.")

    question = parts[1]
    attempt = int(parts[2])
    response_time = float(parts[3])
    audio_size = int(parts[4])

    if question not in QUESTION_MAP or attempt < 1:
        raise ValueError("Invalid question or attempt.")

    if response_time < 0:
        raise ValueError("Invalid response time.")

    with tempfile.TemporaryDirectory() as folder:
        audio_path = Path(folder) / "answer.wav"

        receive_audio(connection, audio_size, audio_path)
        ensure_scenario(question)

        stop_current_camera()

        response = evaluate_audio(
            current_session_id,
            question,
            audio_path,
            attempt=attempt,
            response_time=response_time
        )

    result = response["saved_result"]

    emotion = result["predicted_emotion"].upper()

    transcript = " ".join(
        result["spoken_text"].replace("|", " ").split()
    )

    print("Question:", question)
    print("Attempt:", attempt)
    print("Transcript:", transcript)
    print("Qwen:", emotion)
    print("Evaluation:", result["evaluation"])

    reply = f"EMOTION|{emotion}|{transcript}|NA\n"

    connection.sendall(reply.encode("utf-8"))


# ---------- No Response ----------

def handle_no_response(connection, parts):
    if len(parts) != 3:
        raise ValueError("Invalid NO_RESPONSE command.")

    question = parts[1]
    attempt = int(parts[2])

    if question not in QUESTION_MAP or attempt < 1:
        raise ValueError("Invalid question or attempt.")

    ensure_scenario(question)
    stop_current_camera()

    log_no_response(current_session_id, question, attempt)

    print(
        question, "Attempt", attempt,
        "= NO RESPONSE", flush=True
    )

    connection.sendall(b"LOGGED\n")


# ---------- Confirmation ----------

def detect_confirmation(transcript):
    text = transcript.lower().strip().replace("’", "'")

    if not text:
        return "NO_RESPONSE"

    text = re.sub(r"[^\w\s']", " ", text)
    text = " ".join(text.split())

    yes_answers = {
        "yes", "yeah", "yep", "yes please",
        "i think so", "that's right", "that is right",
        "sure", "of course", "yes i do",
        "yes i am", "yeah i think so"
    }

    no_answers = {
        "no", "nope", "nah", "no thanks",
        "not really", "i don't", "i do not",
        "i don't think so", "i do not think so",
        "no i don't", "no i do not"
    }

    if text in no_answers:
        return "NO"

    if text in yes_answers:
        return "YES"

    return "UNKNOWN"


def handle_confirmation_audio(connection, parts):
    if len(parts) != 4:
        raise ValueError("Invalid CONFIRM_AUDIO command.")

    question = parts[1]
    attempt = int(parts[2])
    audio_size = int(parts[3])

    if question not in QUESTION_MAP or attempt < 1:
        raise ValueError("Invalid question or attempt.")

    with tempfile.TemporaryDirectory() as folder:
        audio_path = Path(folder) / "confirmation.wav"

        receive_audio(connection, audio_size, audio_path)

        if current_session_id is None or current_question != question:
            raise ValueError("No matching active scenario.")

        transcript = transcribe_confirmation(audio_path)

    if not isinstance(transcript, str):
        raise TypeError("Invalid confirmation transcript.")

    confirmation = detect_confirmation(transcript)

    log_confirmation(
        current_session_id,
        question,
        attempt,
        confirmation,
        transcript
    )

    safe_transcript = " ".join(
        transcript.replace("|", " ").split()
    )

    print("Confirmation:", confirmation, flush=True)

    reply = f"CONFIRMATION|{confirmation}|{safe_transcript}\n"

    connection.sendall(reply.encode("utf-8"))


def handle_confirmation_no_response(connection, parts):
    if len(parts) != 3:
        raise ValueError("Invalid CONFIRM_NO_RESPONSE command.")

    question = parts[1]
    attempt = int(parts[2])

    if (
        current_session_id is None
        or current_question != question
        or attempt < 1
    ):
        raise ValueError("No matching active scenario or attempt.")

    log_confirmation(
        current_session_id,
        question,
        attempt,
        "NO_RESPONSE",
        ""
    )

    connection.sendall(b"LOGGED\n")


# ---------- Camera Job Management ----------

def wait_for_camera_jobs():
    while pending_camera_jobs:
        job = pending_camera_jobs.pop(0)

        try:
            results = job.result()

            print(
                "[CAMERA] Processing completed:",
                len(results), "frames",
                flush=True
            )

        except Exception as error:
            print("[CAMERA] Processing failed:", error, flush=True)


def process_camera_job(session_id, question, image_paths, errors):
    for error in errors:
        stage = (
            "transfer"
            if error.startswith("transfer:")
            else "capture"
        )

        safe_log_camera_issue(
            session_id, question, stage, error
        )

    if not image_paths:
        safe_log_camera_issue(
            session_id,
            question,
            "capture",
            "No frames available."
        )
        return []

    return process_camera_frames(
        session_id, question, image_paths
    )


def stop_current_camera():
    global current_camera, camera_context

    if current_camera is None:
        return

    session_id, question, attempt = camera_context

    image_paths = current_camera.stop()
    errors = current_camera.errors.copy()

    current_camera = None
    camera_context = None

    job = camera_executor.submit(
        process_camera_job,
        session_id,
        question,
        image_paths,
        errors
    )

    pending_camera_jobs.append(job)


# ---------- Camera Start ----------

def handle_recording_start(connection, parts):
    global current_camera, camera_context

    if len(parts) != 3:
        raise ValueError("Invalid recording start command.")

    question = parts[1]
    attempt = int(parts[2])

    if question not in QUESTION_MAP or attempt < 1:
        raise ValueError("Invalid question or attempt.")

    if current_camera is not None:
        stop_current_camera()

    if not NAO_IP:
        raise RuntimeError("NAO IP is not configured.")

    ensure_scenario(question)

    output_dir = (
        Path("data")
        / "camera_captures"
        / current_session_id
        / question
    )

    current_camera = NAOCameraCapture(
        nao_ip=NAO_IP,
        output_dir=output_dir
    )

    camera_context = (
        current_session_id,
        question,
        attempt
    )

    current_camera.start()

    if not current_camera.wait_until_ready(timeout=8):
        current_camera.stop_event.set()
        current_camera.errors.append(
            "capture: Camera readiness failed."
        )

        connection.sendall(b"SERVER_ERROR\n")
        return

    connection.sendall(b"CAMERA_STARTED\n")


# ---------- Camera End ----------

def handle_recording_end(connection, parts):
    if len(parts) != 4:
        raise ValueError("Invalid recording end command.")

    question = parts[1]
    attempt = int(parts[2])
    status = parts[3]

    if question not in QUESTION_MAP or attempt < 1:
        raise ValueError("Invalid question or attempt.")

    if status not in {"ANSWERED", "NO_RESPONSE"}:
        raise ValueError("Invalid recording status.")

    if current_camera is None:
        connection.sendall(b"CAMERA_STOPPED\n")
        return

    if camera_context != (
        current_session_id, question, attempt
    ):
        raise ValueError("Camera context mismatch.")

    print("[CAMERA] Recording status:", status, flush=True)

    stop_current_camera()

    connection.sendall(b"CAMERA_STOPPED\n")


# ---------- Session End ----------

def handle_session_end(connection, parts):
    global current_session_id, current_question

    reason = parts[1] if len(parts) > 1 else None

    stop_current_camera()
    wait_for_camera_jobs()

    if current_session_id is not None:
        resolve_current_scenario()

        result = end_session(
            current_session_id,
            reason=reason
        )

        print("Session ended:", result, flush=True)

        current_session_id = None
        current_question = None

    connection.sendall(b"SESSION_END_LOGGED\n")


# ---------- Main Server ----------

def main():
    if not NAO_IP:
        raise RuntimeError("NAO IP is not configured.")

    print("Backend:", check_backend(), flush=True)

    handlers = {
        "EMOTION_AUDIO": handle_emotion_audio,
        "NO_RESPONSE": handle_no_response,
        "CONFIRM_AUDIO": handle_confirmation_audio,
        "CONFIRM_NO_RESPONSE": handle_confirmation_no_response,
        "ANSWER_RECORDING_START": handle_recording_start,
        "ANSWER_RECORDING_END": handle_recording_end,
        "SESSION_END": handle_session_end
    }

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:

        server.setsockopt(
            socket.SOL_SOCKET, socket.SO_REUSEADDR, 1
        )

        server.bind((HOST, PORT))
        server.listen(5)

        print("=" * 45)
        print("motionMate Integrated Interaction Server")
        print("Host:", HOST)
        print("Port:", PORT)
        print("NAO IP:", NAO_IP)
        print("Waiting for physical NAO connection...")
        print("=" * 45)

        while True:
            connection, address = server.accept()

            with connection:
                if address[0] != NAO_IP:
                    print(
                        "[NETWORK] Rejected:",
                        address[0], flush=True
                    )
                    continue

                connection.settimeout(60)

                try:
                    header = receive_line(connection)
                    parts = header.split("|")
                    command = parts[0]

                    print("Received:", header, flush=True)

                    handler = handlers.get(command)

                    if handler is None:
                        connection.sendall(b"UNKNOWN_COMMAND\n")
                    else:
                        handler(connection, parts)

                except Exception as error:
                    print("ERROR:", repr(error), flush=True)
                    traceback.print_exc()

                    try:
                        connection.sendall(b"SERVER_ERROR\n")
                    except OSError:
                        pass


# ---------- Entry Point ----------

if __name__ == "__main__":
    try:
        main()

    except KeyboardInterrupt:
        print("\nInteraction server stopped.")

    finally:
        try:
            stop_current_camera()
            wait_for_camera_jobs()

        finally:
            camera_executor.shutdown(wait=True)