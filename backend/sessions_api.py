
# Responsible: Reem
# This file manages the sessions and scenarios in our backend.
# It also keeps track of the attempts, results and errors.

from copy import deepcopy
from functools import wraps
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, HTTPException

import backend

from backend.state import SESSION_LOCK

from backend.schemas import (
    ScenarioEvent,
    ScenarioRecovery,
    SessionEnd,
    ConfirmationEvent,
    CameraIssue
)


# settings

router = APIRouter(tags=["Sessions / Scenarios"])

# we only need 4 images for each scenario
MAX_FRAMES_PER_SCENARIO = 4


# protect the session data

# make sure requests dont change the session data at the same time
def synchronized(function):

    @wraps(function)
    def wrapper(*args, **kwargs):
        with SESSION_LOCK:
            result = function(*args, **kwargs)
            return deepcopy(result)
    return wrapper


# helper functions

def _backend():
    return backend.app


def _now():
    return datetime.now(timezone.utc).isoformat()


# check if the session exists and is active if needed
def _get_session(ctx, session_id, require_active=False):

    session = ctx.sessions.get(session_id)
    if session is None:
        raise HTTPException(
            404, "Session not found."
        )
    if (
        require_active
        and session["status"] != "active"
    ):
        raise HTTPException(
            409, "Session is not active."
        )
    return session


# make sure the scenario exists
def _validate_scenario(ctx, scenario_id):

    if not any(
        s["scenario_id"] == scenario_id
        for s in ctx.scenarios_db
    ):
        raise HTTPException(
            404, "Scenario not found."
        )


# check if the child already has a saved answer
def _has_response(session, scenario_id):

    return any(
        r["scenario_id"] == scenario_id
        for r in session["results"]
    )


# make sure we are working with the current scenario
def _get_active_scenario(session, scenario_id):

    state = session["scenario_progress"].get(
        str(scenario_id)
    )
    if (
        not state
        or state["status"] != "in_progress"
        or session["active_scenario_id"] != scenario_id
    ):
        raise HTTPException(
            409, "Scenario is not active."
        )
    return state


def _count_status(progress, status):

    return sum(
        state["status"] == status
        for state in progress.values()
    )


@synchronized
def record_scenario_issue(
    session,
    scenario_id,
    reason
):

    state = session["scenario_progress"].get(
        str(scenario_id)
    )
    if state and state["status"] == "in_progress":
        state.setdefault("issues", []).append({
            "reason": reason,
            "recorded_at": _now()
        })
        _backend().save_sessions()


# start and end the session

@router.post("/api/session/start")
@synchronized
def start_session():

    ctx = _backend()
    # give each session a unique id
    session_id = str(uuid4())
    ctx.sessions[session_id] = {
        "session_id": session_id,
        "status": "active",
        "started_at": _now(),
        "ended_at": None,
        "ending_reason": None,
        "active_scenario_id": None,
        "scenario_progress": {},
        "results": [],
        "confirmations": [],
        "captured_frames": {},
        "camera_capture_sources": {},
        "camera_analysis_status": {},
        "facial_observations": {},
        "camera_issues": []
    }
    ctx.save_sessions()
    return {
        "status": "success",
        "session_id": session_id,
        "total_scenarios": len(ctx.scenarios_db)
    }


@router.post("/api/session/end")
@synchronized
def end_session(data: SessionEnd):

    ctx = _backend()
    session = _get_session(
        ctx,
        data.session_id
    )
    progress = session["scenario_progress"]
    completed = _count_status(
        progress, "completed"
    )
    skipped = _count_status(
        progress, "skipped"
    )
    total = len(ctx.scenarios_db)
    already_ended = (
        session["status"] != "active"
    )
    # check how the session ended
    if not already_ended:
        if session["active_scenario_id"] is not None:
            raise HTTPException(
                409,
                "Active scenario must be resolved."
            )
        if completed + skipped < total:
            session["status"] = "ended_early"
        elif skipped:
            session["status"] = "completed_with_skips"
        else:
            session["status"] = "completed"
        session["ended_at"] = _now()
        session["ending_reason"] = data.reason
        ctx.save_sessions()
    return {
        "status": "success",
        "session_id": data.session_id,
        "session_status": session["status"],
        "ended_at": session.get("ended_at"),
        "ending_reason": session.get("ending_reason"),
        "completed_scenarios": completed,
        "skipped_scenarios": skipped,
        "total_scenarios": total,
        "already_ended": already_ended
    }


# manage the scenarios

@router.get("/api/scenario/next")
@synchronized
def get_next_scenario(index: int = 0):

    scenarios = _backend().scenarios_db
    if index < 0:
        raise HTTPException(
            400, "Invalid scenario index."
        )
    if index >= len(scenarios):
        return {
            "status": "success",
            "has_more": False,
            "message": "All scenarios completed."
        }
    return {
        "status": "success",
        "has_more": True,
        "scenario": scenarios[index]
    }


@router.post("/api/scenario/start")
@synchronized
def start_scenario(data: ScenarioEvent):

    ctx = _backend()
    session = _get_session(ctx, data.session_id, require_active=True)
    _validate_scenario(ctx, data.scenario_id)
    key = str(data.scenario_id)
    progress = session["scenario_progress"]
    if session["active_scenario_id"] is not None:
        raise HTTPException(
            409, "Another scenario is active."
        )
    if (
        key in progress
        or _has_response(
            session, data.scenario_id
        )
    ):
        raise HTTPException(
            409, "Scenario already started."
        )
    progress[key] = {
        "status": "in_progress",
        "started_at": _now(),
        "completed_at": None,
        "recovery_events": [],
        "issues": []
    }
    session["active_scenario_id"] = (
        data.scenario_id
    )
    ctx.save_sessions()
    return {
        "status": "success",
        "session_id": data.session_id,
        "scenario_id": data.scenario_id,
        "scenario_status": "in_progress",
        "started_at": progress[key]["started_at"]
    }


@router.post("/api/scenario/complete")
@synchronized
def complete_scenario(data: ScenarioEvent):

    ctx = _backend()
    session = _get_session(ctx, data.session_id, require_active=True)
    state = _get_active_scenario(session, data.scenario_id)
    if not _has_response(
        session, data.scenario_id
    ):
        raise HTTPException(
            409, "No verbal response saved."
        )
    state["status"] = "completed"
    state["completed_at"] = _now()
    session["active_scenario_id"] = None
    ctx.save_sessions()
    return {
        "status": "success",
        "session_id": data.session_id,
        "scenario_id": data.scenario_id,
        "scenario_status": "completed",
        "started_at": state["started_at"],
        "completed_at": state["completed_at"]
    }


@router.post("/api/scenario/recovery")
@synchronized
def recover_scenario(data: ScenarioRecovery):

    ctx = _backend()
    session = _get_session(ctx, data.session_id, require_active=True)
    state = _get_active_scenario(session, data.scenario_id)
    if _has_response(
        session, data.scenario_id
    ):
        raise HTTPException(
            409, "Response already saved."
        )
    event = {
        "action": data.action,
        "reason": data.reason,
        "attempt": data.attempt,
        "recorded_at": _now()
    }
    events = state.setdefault(
        "recovery_events", []
    )
    duplicate = any(
        e.get("action") == data.action
        and e.get("reason") == data.reason
        and e.get("attempt") == data.attempt
        for e in events
    )
    # dont save the same recovery event twice
    if not duplicate:
        events.append(event)
    if data.action == "skip":
        state["status"] = "skipped"
        state["skip_reason"] = data.reason
        state["completed_at"] = (
            event["recorded_at"]
        )
        session["active_scenario_id"] = None
    ctx.save_sessions()
    return {
        "status": "success",
        "session_id": data.session_id,
        "scenario_id": data.scenario_id,
        "scenario_status": state["status"],
        "action": data.action,
        "reason": data.reason,
        "attempt": data.attempt,
        "already_logged": duplicate
    }


# save the confirmation answers

@router.post("/api/confirmation/log")
@synchronized
def log_confirmation(data: ConfirmationEvent):

    ctx = _backend()
    session = _get_session(ctx, data.session_id, require_active=True)
    _get_active_scenario(session, data.scenario_id)
    if not any(
        r["scenario_id"] == data.scenario_id
        and r.get("attempt", 1) == data.attempt
        for r in session["results"]
    ):
        raise HTTPException(
            409, "No matching verbal response."
        )
    confirmations = session.setdefault(
        "confirmations", []
    )
    for event in confirmations:
        if (
            event["scenario_id"] == data.scenario_id
            and event["attempt"] == data.attempt
        ):
            if (
                event["confirmation"] != data.confirmation
                or event["transcript"] != data.transcript
            ):
                raise HTTPException(
                    409,
                    "Confirmation already recorded."
                )
            return {
                "status": "success",
                "already_logged": True,
                "confirmation": event
            }
    event = {
        "scenario_id": data.scenario_id,
        "attempt": data.attempt,
        "confirmation": data.confirmation,
        "transcript": data.transcript,
        "recorded_at": _now()
    }
    confirmations.append(event)
    ctx.save_sessions()
    return {
        "status": "success",
        "already_logged": False,
        "confirmation": event
    }


# save camera errors

@router.post("/api/camera/issue")
@synchronized
def log_camera_issue(data: CameraIssue):

    ctx = _backend()
    session = _get_session(
        ctx, data.session_id
    )
    _validate_scenario(ctx, data.scenario_id)
    if str(data.scenario_id) not in session["scenario_progress"]:
        raise HTTPException(
            409, "Scenario was not started."
        )
    event = {
        "scenario_id": data.scenario_id,
        "stage": data.stage,
        "reason": data.reason,
        "recorded_at": _now()
    }
    session.setdefault(
        "camera_issues", []
    ).append(event)
    ctx.save_sessions()
    return {
        "status": "success",
        "camera_issue": event
    }


# get the session results

@router.get("/api/session/{session_id}")
@synchronized
def get_session_results(session_id: str):

    ctx = _backend()
    session = _get_session(
        ctx, session_id
    )
    results = session["results"]
    progress = session["scenario_progress"]
    captured_frames = session.get(
        "captured_frames", {}
    )
    facial_observations = session.get(
        "facial_observations", {}
    )
    analysis_status = session.get(
        "camera_analysis_status", {}
    )
    # keep the last evaluated answer
    # for each scenario
    latest = {}
    for result in results:
        sid = result["scenario_id"]
        if (
            sid not in latest
            or result.get("attempt", 1)
            > latest[sid].get("attempt", 1)
        ):
            latest[sid] = result
    final_results = list(latest.values())
    summary = {
        label.lower(): sum(
            r["evaluation"] == label
            for r in final_results
        )
        for label in (
            "Correct",
            "Incorrect",
            "Unclear"
        )
    }
    # get the attempts where the child didnt respond and we retried
    no_responses = [
        {
            "scenario_id": int(sid),
            **event
        }
        for sid, state in progress.items()
        for event in state.get(
            "recovery_events", []
        )
        if (
            event["reason"] == "no_response"
            and event["action"] == "retry"
        )
    ]
    # count the captured and analyzed images
    frame_summary = {}
    for scenario in ctx.scenarios_db:
        sid = str(
            scenario["scenario_id"]
        )
        frames = captured_frames.get(
            sid, []
        )
        observations = facial_observations.get(
            sid, []
        )
        analyzed_files = {
            observation.get("image_file")
            for observation in observations
            if observation.get("source") != "mock"
            and observation.get("image_file") in frames
        }
        analyzed = sum(
            analysis_status.get(frame) == "Analyzed"
            or frame in analyzed_files
            for frame in frames
        )
        frame_summary[sid] = {
            "target_frames": MAX_FRAMES_PER_SCENARIO,
            "captured_frames": len(frames),
            "analyzed_frames": analyzed,
            "remaining_frames": max(
                0,
                MAX_FRAMES_PER_SCENARIO - len(frames)
            ),
            "capture_complete": (
                len(frames) == MAX_FRAMES_PER_SCENARIO
            )
        }
    total_frames = sum(
        len(frames)
        for frames in captured_frames.values()
    )
    total_analyzed_frames = sum(
        item["analyzed_frames"]
        for item in frame_summary.values()
    )
    # count the known recording attempts without duplicates
    known_attempts = {
        (
            result["scenario_id"],
            result.get("attempt", 1)
        )
        for result in results
    }
    known_attempts.update(
        (
            event["scenario_id"],
            event["attempt"]
        )
        for event in no_responses
        if event.get("attempt") is not None
    )
    return {
        "status": "success",
        "session_id": session_id,
        "total_scenarios": len(ctx.scenarios_db),
        "session_status": session["status"],
        "session_started_at": session.get("started_at"),
        "session_ended_at": session.get("ended_at"),
        "ending_reason": session.get("ending_reason"),
        "active_scenario_id": session["active_scenario_id"],
        "scenario_progress": progress,
        "completed_scenarios": _count_status(
            progress, "completed"
        ),
        "skipped_scenarios": _count_status(
            progress, "skipped"
        ),
        "total_responses": len(final_results),
        # keep the old field so other parts of the system still work
        "total_attempts": len(results),
        "total_evaluated_attempts": len(results),
        "total_recording_attempts": len(known_attempts),
        "total_no_responses": len(no_responses),
        "no_response_events": no_responses,
        "results": results,
        "final_results": final_results,
        "summary": summary,
        "confirmations": session.get(
            "confirmations", []
        ),
        "captured_frames": captured_frames,
        "camera_capture_sources": session.get(
            "camera_capture_sources", {}
        ),
        "camera_analysis_status": analysis_status,
        "facial_observations": facial_observations,
        "camera_issues": session.get(
            "camera_issues", []
        ),
        "frame_summary": frame_summary,
        "total_captured_frames": total_frames,
        "total_analyzed_frames": total_analyzed_frames
    }
