# NAO_SESSION_REPORT_INTEGRATION_V1
"""Independent verbal-performance and facial-observation session reports.

Facial expressions are descriptive observations for specialist review.
They are never compared against verbal predictions or used to judge engagement.
"""

from collections import Counter, defaultdict
from html import escape
from math import isfinite
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

import backend

router = APIRouter(tags=["Session Reports"])


def _backend():
    """Use the same loaded application state as the other API routes."""
    return backend.app


def _session(session_id):
    session = _backend().sessions.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    return session


def _scenario_frames(session, results):
    """Collect captured image paths, including frames awaiting analysis."""
    by_scenario = defaultdict(list)

    def add(scenario_id, path):
        if not path:
            return
        try:
            scenario_id = int(scenario_id)
        except (ValueError, TypeError):
            return
        path = str(path)
        if path not in by_scenario[scenario_id]:
            by_scenario[scenario_id].append(path)

    for scenario_id, paths in (session.get("captured_frames") or {}).items():
        for path in (paths or []):
            add(scenario_id, path)

    for result in results:
        scenario_id = result.get("scenario_id")
        for path in (result.get("face_image_files") or []):
            add(scenario_id, path)
        add(scenario_id, result.get("face_image_file"))
        for observation in (result.get("facial_observations") or []):
            if observation.get("source") == "resmaskingnet":
                add(scenario_id, observation.get("image_file"))

    return by_scenario


def _confidence_percent(confidence):
    """Convert a model probability to a percentage, or return None."""
    try:
        value = float(confidence)
        return round(100 * value, 2) if isfinite(value) and 0 <= value <= 1 else None
    except (TypeError, ValueError):
        return None


@router.get("/api/session/{session_id}/report")
def generate_session_report(session_id: str):
    """Return independent verbal results and camera observations."""
    ctx = _backend()
    session = _session(session_id)
    results = session.get("results") or []

    correct = sum(r.get("evaluation") == "Correct" for r in results)
    incorrect = sum(r.get("evaluation") == "Incorrect" for r in results)
    unclear = sum(r.get("evaluation") == "Unclear" for r in results)
    evaluated = correct + incorrect
    accuracy = round(100 * correct / evaluated, 2) if evaluated else None

    # A submitted response is not necessarily a *completed* scenario.
    progress = session.get("scenario_progress") or {}
    completed = sum(
        1 for item in progress.values()
        if isinstance(item, dict) and item.get("status") == "completed"
    )

    verbal_details = [{
        "scenario_id": r.get("scenario_id"),
        "reference_label": r.get("reference_label"),
        "spoken_text": r.get("spoken_text"),
        "verbal_emotion": r.get("predicted_emotion"),
        "answer_evaluation": r.get("evaluation"),
    } for r in results]

    emotions = []
    mock_count = 0
    observations = []
    by_image = defaultdict(list)

    def add_observation(scenario_id, observation):
        nonlocal mock_count
        source = observation.get("source")
        if source == "mock":
            mock_count += 1
            return
        if source != "resmaskingnet":
            return
        emotion = observation.get("dominant_emotion")
        if emotion:
            emotions.append(str(emotion))
        record = {
            "scenario_id": scenario_id,
            "observation_id": observation.get("observation_id"),
            "image_file": observation.get("image_file"),
            "dominant_expression": emotion,
            "confidence": observation.get("confidence"),
            "confidence_percent": _confidence_percent(observation.get("confidence")),
            "recorded_at": observation.get("recorded_at"),
            "source": "resmaskingnet",
        }
        observations.append(record)
        if record["image_file"]:
            by_image[(str(scenario_id), str(record["image_file"]))].append(record)

    # Legacy/manual evaluations, previously stored alongside verbal responses.
    for result in results:
        for observation in (result.get("facial_observations") or []):
            add_observation(result.get("scenario_id"), observation)

    # Live NAO observations: independent of whether a verbal answer exists.
    for scenario_id, records in (session.get("facial_observations") or {}).items():
        for observation in (records or []):
            add_observation(scenario_id, observation)

    frames = []
    for scenario_id, paths in sorted(_scenario_frames(session, results).items()):
        for index, path in enumerate(paths):
            # If the same frame was evaluated more than once, show the latest result.
            matching = by_image.get((str(scenario_id), path), [])
            last = matching[-1] if matching else None
            frames.append({
                "scenario_id": scenario_id,
                "frame_index": index,
                "image_file": path,
                "image_url": (
                    f"/api/session/{quote(session_id, safe='')}/report/frame/"
                    f"{scenario_id}/{index}"
                ),
                "analysis_status": "Analyzed" if last else (session.get("camera_analysis_status") or {}).get(path, "Not analyzed"),
                "capture_source": (session.get("camera_capture_sources") or {}).get(
                    path, "Source not verified"
                ),
                "dominant_expression": last["dominant_expression"] if last else None,
                "confidence_percent": last["confidence_percent"] if last else None,
                "recorded_at": last["recorded_at"] if last else None,
            })

    most_frequent = Counter(emotions).most_common(1)[0][0] if emotions else None

    return {
        "session_id": session_id,
        "report_type": "Technical Prototype Report",
        "session_status": session.get("status") or session.get("session_status") or "Unknown",
        "session_started_at": session.get("started_at"),
        "session_ended_at": session.get("ended_at"),
        "total_scenarios": len(ctx.scenarios_db),
        "completed_scenarios": completed,
        "answered_scenarios": len(results),
        "verbal_performance": {
            "correct": correct,
            "incorrect": incorrect,
            "unclear": unclear,
            "accuracy_excluding_unclear": accuracy,
        },
        "scenario_details": verbal_details,
        "facial_analysis": {
            "captured_frames": len(frames),
            "model_observations": len(observations),
            "mock_observations_excluded": mock_count,
            "most_frequent_expression": most_frequent,
            "observations": observations,
            "frames": frames,
        },
    }


@router.get("/api/session/{session_id}/report/frame/{scenario_id}/{frame_index}")
def view_session_frame(session_id: str, scenario_id: int, frame_index: int):
    """Serve a frame belonging to this session, never an arbitrary disk path."""
    session = _session(session_id)
    frames_by_scenario = _scenario_frames(session, session.get("results") or [])
    paths = frames_by_scenario.get(scenario_id, [])
    if not 0 <= frame_index < len(paths):
        raise HTTPException(status_code=404, detail="Frame not found.")

    root = Path(_backend().ROOT).resolve()
    allowed_root = (root / "data" / "session_frames").resolve()
    allowed_session_dir = (allowed_root / session_id).resolve()
    relative_path = Path(paths[frame_index])

    # Never expose files outside this session's captured-frame directory.
    if (
        relative_path.is_absolute()
        or not allowed_session_dir.is_relative_to(allowed_root)
    ):
        raise HTTPException(status_code=404, detail="Frame not found.")

    full_path = (root / relative_path).resolve()
    if not full_path.is_relative_to(allowed_session_dir) or not full_path.is_file():
        raise HTTPException(status_code=404, detail="Frame not found.")

    return FileResponse(full_path, headers={"Cache-Control": "no-store"})

@router.get("/api/session/{session_id}/report/view", response_class=HTMLResponse)
def view_session_report(session_id: str):
    from backend.report_ui.report_template import render_report

    report = generate_session_report(session_id)
    session = _session(session_id)

    results = session.get("results") or []

    attempts = [
        {
            "scenario_id": r.get("scenario_id"),
            "attempt": r.get("attempt"),
            "response_time": r.get("response_time"),
            "reference_label": r.get("reference_label"),
            "spoken_text": r.get("spoken_text"),
            "verbal_emotion": r.get("predicted_emotion"),
            "answer_evaluation": r.get("evaluation"),
        }
        for r in results
    ]

    first_attempts = [
        r for r in results if r.get("attempt") == 1
    ]

    correct = sum(
        r.get("evaluation") == "Correct"
        for r in first_attempts
    )

    incorrect = sum(
        r.get("evaluation") == "Incorrect"
        for r in first_attempts
    )

    evaluated = correct + incorrect

    accuracy = (
        round(100 * correct / evaluated, 2)
        if evaluated else None
    )

    ui_report = {
        "session_metadata": {
            "session_id": session_id,
            "started_at": report["session_started_at"],
            "ended_at": report["session_ended_at"],
            "status": report["session_status"],
            "completed_scenarios": report["completed_scenarios"],
            "total_scenarios": report["total_scenarios"],
            "ending_reason": session.get("ending_reason"),
        },
        "first_attempt_performance": {
            "accuracy_excluding_unclear": accuracy,
        },
        "attempt_history": attempts,
    }

    return render_report(
        ui_report,
        report["facial_analysis"]
    )