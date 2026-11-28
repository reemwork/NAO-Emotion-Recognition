"""NAO session and interaction management."""

from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, HTTPException
import backend

from backend.schemas import (
    ScenarioEvent, ScenarioRecovery, SessionEnd,
    ConfirmationEvent, CameraIssue
)

router = APIRouter(tags=["Sessions / Scenarios"])


# ---------- Helpers ----------

def _backend():
    return backend.app


def _now():
    return datetime.now(timezone.utc).isoformat()


def _get_session(ctx, session_id, require_active=False):
    session = ctx.sessions.get(session_id)

    if session is None:
        raise HTTPException(404, "Session not found.")

    if require_active and session["status"] != "active":
        raise HTTPException(409, "Session is not active.")

    return session


def _validate_scenario(ctx, scenario_id):
    if not any(s["scenario_id"] == scenario_id for s in ctx.scenarios_db):
        raise HTTPException(404, "Scenario not found.")


def _has_response(session, scenario_id):
    return any(r["scenario_id"] == scenario_id for r in session["results"])


def _get_active_scenario(session, scenario_id):
    state = session["scenario_progress"].get(str(scenario_id))

    if (
        not state
        or state["status"] != "in_progress"
        or session["active_scenario_id"] != scenario_id
    ):
        raise HTTPException(409, "Scenario is not active.")

    return state


def _count_status(progress, status):
    return sum(s["status"] == status for s in progress.values())


def record_scenario_issue(session, scenario_id, reason):
    state = session["scenario_progress"].get(str(scenario_id))

    if state and state["status"] == "in_progress":
        state.setdefault("issues", []).append({
            "reason": reason,
            "recorded_at": _now()
        })
        _backend().save_sessions()


# ---------- Session Management ----------

@router.post("/api/session/start")
def start_session():
    ctx = _backend()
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
def end_session(data: SessionEnd):
    ctx = _backend()
    session = _get_session(ctx, data.session_id)
    progress = session["scenario_progress"]

    completed = _count_status(progress, "completed")
    skipped = _count_status(progress, "skipped")
    total = len(ctx.scenarios_db)
    already_ended = session["status"] != "active"

    if not already_ended:
        if session["active_scenario_id"] is not None:
            raise HTTPException(409, "Active scenario must be resolved.")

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


# ---------- Scenario Management ----------

@router.get("/api/scenario/next")
def get_next_scenario(index: int = 0):
    scenarios = _backend().scenarios_db

    if index < 0:
        raise HTTPException(400, "Invalid scenario index.")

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
def start_scenario(data: ScenarioEvent):
    ctx = _backend()
    session = _get_session(ctx, data.session_id, True)
    _validate_scenario(ctx, data.scenario_id)

    key = str(data.scenario_id)
    progress = session["scenario_progress"]

    if session["active_scenario_id"] is not None:
        raise HTTPException(409, "Another scenario is active.")

    if key in progress or _has_response(session, data.scenario_id):
        raise HTTPException(409, "Scenario already started.")

    progress[key] = {
        "status": "in_progress",
        "started_at": _now(),
        "completed_at": None,
        "recovery_events": [],
        "issues": []
    }

    session["active_scenario_id"] = data.scenario_id
    ctx.save_sessions()

    return {
        "status": "success",
        "session_id": data.session_id,
        "scenario_id": data.scenario_id,
        "scenario_status": "in_progress",
        "started_at": progress[key]["started_at"]
    }


@router.post("/api/scenario/complete")
def complete_scenario(data: ScenarioEvent):
    ctx = _backend()
    session = _get_session(ctx, data.session_id, True)
    state = _get_active_scenario(session, data.scenario_id)

    if not _has_response(session, data.scenario_id):
        raise HTTPException(409, "No verbal response saved.")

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
def recover_scenario(data: ScenarioRecovery):
    ctx = _backend()
    session = _get_session(ctx, data.session_id, True)
    state = _get_active_scenario(session, data.scenario_id)

    if _has_response(session, data.scenario_id):
        raise HTTPException(409, "Response already saved.")

    event = {
        "action": data.action,
        "reason": data.reason,
        "attempt": data.attempt,
        "recorded_at": _now()
    }

    events = state.setdefault("recovery_events", [])

    duplicate = any(
        e.get("action") == data.action
        and e.get("reason") == data.reason
        and e.get("attempt") == data.attempt
        for e in events
    )

    if not duplicate or data.attempt is None:
        events.append(event)

    if data.action == "skip":
        state["status"] = "skipped"
        state["skip_reason"] = data.reason
        state["completed_at"] = event["recorded_at"]
        session["active_scenario_id"] = None

    ctx.save_sessions()

    return {
        "status": "success",
        "session_id": data.session_id,
        "scenario_id": data.scenario_id,
        "scenario_status": state["status"],
        "action": data.action,
        "reason": data.reason,
        "attempt": data.attempt
    }


# ---------- Confirmation Logging ----------

@router.post("/api/confirmation/log")
def log_confirmation(data: ConfirmationEvent):
    ctx = _backend()
    session = _get_session(ctx, data.session_id, True)
    _get_active_scenario(session, data.scenario_id)

    if not any(
        r["scenario_id"] == data.scenario_id
        and r.get("attempt", 1) == data.attempt
        for r in session["results"]
    ):
        raise HTTPException(409, "No matching verbal response.")

    confirmations = session.setdefault("confirmations", [])

    for event in confirmations:
        if (
            event["scenario_id"] == data.scenario_id
            and event["attempt"] == data.attempt
        ):
            if (
                event["confirmation"] != data.confirmation
                or event["transcript"] != data.transcript
            ):
                raise HTTPException(409, "Confirmation already recorded.")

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


# ---------- Camera Issue Logging ----------

@router.post("/api/camera/issue")
def log_camera_issue(data: CameraIssue):
    ctx = _backend()
    session = _get_session(ctx, data.session_id)
    _validate_scenario(ctx, data.scenario_id)

    if str(data.scenario_id) not in session["scenario_progress"]:
        raise HTTPException(409, "Scenario was not started.")

    event = {
        "scenario_id": data.scenario_id,
        "stage": data.stage,
        "reason": data.reason,
        "recorded_at": _now()
    }

    session.setdefault("camera_issues", []).append(event)
    ctx.save_sessions()

    return {"status": "success", "camera_issue": event}


# ---------- Session Results ----------

@router.get("/api/session/{session_id}")
def get_session_results(session_id: str):
    ctx = _backend()
    session = _get_session(ctx, session_id)
    results = session["results"]
    progress = session["scenario_progress"]

    latest = {}

    for result in results:
        sid = result["scenario_id"]

        if sid not in latest or result.get("attempt", 1) > latest[sid].get("attempt", 1):
            latest[sid] = result

    final_results = list(latest.values())

    summary = {
        label.lower(): sum(r["evaluation"] == label for r in final_results)
        for label in ("Correct", "Incorrect", "Unclear")
    }

    no_responses = [
        {"scenario_id": int(sid), **event}
        for sid, state in progress.items()
        for event in state.get("recovery_events", [])
        if event["reason"] == "no_response" and event["action"] == "retry"
    ]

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
        "completed_scenarios": _count_status(progress, "completed"),
        "skipped_scenarios": _count_status(progress, "skipped"),
        "total_responses": len(final_results),
        "total_attempts": len(results),
        "total_no_responses": len(no_responses),
        "no_response_events": no_responses,
        "results": results,
        "final_results": final_results,
        "summary": summary,
        "confirmations": session.get("confirmations", []),
        "captured_frames": session.get("captured_frames", {}),
        "facial_observations": session.get("facial_observations", {}),
        "camera_issues": session.get("camera_issues", [])
    }