
"""NAO camera API and independent facial emotion observations."""

import threading

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    Form,
    HTTPException,
    UploadFile
)

from PIL import Image

import backend

from backend.facial_classifier import (
    FacialInferenceError,
    classify_facial_frame

)
from backend.schemas import FacialResult, ScenarioEvent

from .camera_utils import read_image as _read_image
from .camera_utils import save_image

from .facial_service import (
    _facial_lock,
    _observations,
    _run_facial_analysis
)


# ---------- Configuration ----------

router = APIRouter(tags=["Camera / Computer Vision"])

MAX_FRAMES_PER_SCENARIO = 4

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
MAX_RAW_PIXELS = 3_000_000

_camera_target = None

_frame_lock = threading.RLock()


# ---------- Shared Helpers ----------

def _backend():
    return backend.app


def _now():
    return datetime.now(timezone.utc).isoformat()


def _get_session(session_id, require_active=True):

    session = _backend().sessions.get(session_id)

    if session is None:
        raise HTTPException(
            404, "Session not found."
        )

    if (
        require_active
        and session.get("status") != "active"
    ):
        raise HTTPException(
            409, "Session is not active."
        )

    return session


def _validate_scenario(scenario_id):

    if not any(
        item.get("scenario_id") == scenario_id
        for item in _backend().scenarios_db
    ):
        raise HTTPException(
            404, "Scenario not found."
        )


def _validate_camera_target(session_id, scenario_id):

    session = _get_session(session_id)

    _validate_scenario(scenario_id)

    progress = session.get(
        "scenario_progress", {}
    ).get(str(scenario_id), {})

    if (
        session.get("active_scenario_id") != scenario_id
        or progress.get("status") != "in_progress"
    ):
        raise HTTPException(
            409,
            "Camera target does not match the active scenario."
        )

    return session


def _validate_camera_processing(session_id, scenario_id):

    """Allow delayed processing of previously started scenarios."""

    session = _get_session(session_id)

    _validate_scenario(scenario_id)

    progress = session.get(
        "scenario_progress", {}
    ).get(str(scenario_id), {})

    if progress.get("status") not in {
        "in_progress",
        "completed",
        "skipped"
    }:
        raise HTTPException(
            409,
            "Scenario has not been started."
        )

    return session


def _save_image(image, folder, filename):

    return save_image(
        image,
        folder,
        filename,
        _backend().ROOT
    )


def _get_frames(session, scenario_id):

    return session.setdefault(
        "captured_frames", {}
    ).setdefault(
        str(scenario_id), []
    )


def _check_frame_limit(session, scenario_id):

    frames = _get_frames(
        session,
        scenario_id
    )

    if len(frames) >= MAX_FRAMES_PER_SCENARIO:

        raise HTTPException(
            409,
            f"Maximum of {MAX_FRAMES_PER_SCENARIO} "
            "frames per scenario reached."
        )

    return frames


def _set_analysis_status(session, image_file, status):

    with _frame_lock:

        session.setdefault(
            "camera_analysis_status", {}
        )[image_file] = status

        _backend().save_sessions()


def _save_session_frame(
    session_id,
    scenario_id,
    image,
    source,
    require_current=False
):

    """Validate, save and link one frame atomically for camera uploads."""

    ctx = _backend()

    with _frame_lock:

        if require_current:

            session = _validate_camera_target(
                session_id,
                scenario_id
            )

        else:

            session = _validate_camera_processing(
                session_id,
                scenario_id
            )

        frames = _check_frame_limit(
            session,
            scenario_id
        )

        folder = (
            ctx.ROOT
            / "data"
            / "session_frames"
            / session_id
        )

        filename = (
            f"scenario_{scenario_id}_"
            f"{uuid4().hex}.jpg"
        )

        image_file = _save_image(
            image,
            folder,
            filename
        )

        frames.append(image_file)

        sources = session.setdefault(
            "camera_capture_sources", {}
        )

        statuses = session.setdefault(
            "camera_analysis_status", {}
        )

        sources[image_file] = source
        statuses[image_file] = "Pending"

        try:

            ctx.save_sessions()

        except Exception:

            frames.remove(image_file)

            sources.pop(image_file, None)
            statuses.pop(image_file, None)

            try:

                saved_path = (
                    ctx.ROOT / image_file
                ).resolve()

                if saved_path.parent == folder.resolve():
                    saved_path.unlink(missing_ok=True)

            except OSError:
                pass

            raise

        total_frames = len(frames)

    return image_file, total_frames


# ---------- Camera Binding ----------

@router.post("/api/camera/target")
def set_camera_target(data: ScenarioEvent):

    global _camera_target

    with _frame_lock:

        _validate_camera_target(
            data.session_id,
            data.scenario_id
        )

        _camera_target = (
            data.session_id,
            data.scenario_id
        )

    return {
        "status": "success",
        "message": "Camera bound to active session/scenario.",
        "session_id": data.session_id,
        "scenario_id": data.scenario_id
    }


@router.delete("/api/camera/target")
def clear_camera_target():

    global _camera_target

    with _frame_lock:

        _camera_target = None

    return {
        "status": "success",
        "message": "Camera target cleared."
    }


# ---------- Standalone Camera Upload ----------

@router.post("/api/camera/frame")
async def upload_camera_frame(
    frame: UploadFile = File(...)
):

    ctx = _backend()

    image = await _read_image(frame)

    filename = f"frame_{uuid4().hex}.jpg"

    folder = (
        ctx.ROOT
        / "data"
        / "nao_frames"
    )

    image_file = _save_image(
        image,
        folder,
        filename
    )

    return {
        "status": "success",
        "message": "Camera frame saved successfully",
        "file_path": image_file
    }


# ---------- Background Facial Analysis ----------

def _analyze_nao_camera_frame(
    session_id,
    scenario_id,
    image_file
):

    ctx = _backend()

    session = ctx.sessions.get(session_id)

    if session is None:
        return

    try:

        _set_analysis_status(
            session,
            image_file,
            "Analyzing"
        )

        observation, _ = _run_facial_analysis(
            session,
            scenario_id,
            image_file
        )

        status = (
            "Analyzed"
            if observation is not None
            else "No face detected"
        )

    except Exception as error:

        status = "Analysis failed"

        print(
            "NAO camera facial analysis failed:",
            repr(error),
            flush=True
        )

    _set_analysis_status(
        session,
        image_file,
        status
    )


# ---------- Live NAO RGB Camera ----------

@router.post("/api/camera/raw-frame")
async def upload_raw_camera_frame(
    background_tasks: BackgroundTasks,
    width: int = Form(...),
    height: int = Form(...),
    frame: UploadFile = File(...)
):

    if (
        width <= 0
        or height <= 0
        or width * height > MAX_RAW_PIXELS
    ):
        raise HTTPException(
            400,
            "Invalid camera dimensions."
        )

    expected_size = width * height * 3

    raw_data = await frame.read(
        expected_size + 1
    )

    if len(raw_data) != expected_size:

        raise HTTPException(
            400,
            f"Invalid RGB frame size. "
            f"Expected {expected_size} bytes, "
            f"received {len(raw_data)}."
        )

    try:

        image = Image.frombytes(
            "RGB",
            (width, height),
            raw_data
        )

    except (ValueError, OSError):

        raise HTTPException(
            400,
            "Invalid RGB image data."
        )

    ctx = _backend()

    with _frame_lock:

        target = _camera_target

        # Standalone frame.
        if target is None:

            folder = (
                ctx.ROOT
                / "data"
                / "nao_frames"
            )

            filename = (
                f"nao_frame_{uuid4().hex}.jpg"
            )

            image_file = _save_image(
                image,
                folder,
                filename
            )

            return {
                "status": "success",
                "message": "Unlinked NAO frame saved.",
                "width": width,
                "height": height,
                "file_path": image_file,
                "linked_to_session": False
            }

        session_id, scenario_id = target

        image_file, total_frames = _save_session_frame(
            session_id,
            scenario_id,
            image,
            source="NAO camera (live)",
            require_current=True
        )

    background_tasks.add_task(
        _analyze_nao_camera_frame,
        session_id,
        scenario_id,
        image_file
    )

    return {
        "status": "success",
        "message": "NAO frame linked; analysis queued.",
        "session_id": session_id,
        "scenario_id": scenario_id,
        "image_file": image_file,
        "width": width,
        "height": height,
        "linked_to_session": True,
        "analysis_status": "Pending",
        "total_frames": total_frames
    }


# ---------- Session Camera Upload ----------

@router.post("/api/camera/session-frame")
async def upload_session_frame(
    session_id: str = Form(...),
    scenario_id: int = Form(...),
    frame: UploadFile = File(...)
):

    """Upload a physical NAO image transferred through SSH/SCP."""

    _validate_camera_processing(
        session_id,
        scenario_id
    )

    image = await _read_image(frame)

    image_file, total_frames = _save_session_frame(
        session_id,
        scenario_id,
        image,
        source="NAO camera (SSH/SCP)"
    )

    print(
        "[CAMERA]",
        "Scenario:", scenario_id,
        "Frames:",
        total_frames,
        "/",
        MAX_FRAMES_PER_SCENARIO,
        flush=True
    )

    return {
        "status": "success",
        "session_id": session_id,
        "scenario_id": scenario_id,
        "image_file": image_file,
        "total_frames": total_frames,
        "linked_to_response": False,
        "analysis_status": "Pending",
        "message": "Face image saved successfully."
    }


# ---------- Real Facial Evaluation ----------

@router.post("/api/facial/evaluate")
def evaluate_facial_frame(
    data: ScenarioEvent,
    image_file: str = None
):

    """Analyze a specific frame independently of verbal evaluation."""

    session = _validate_camera_processing(
        data.session_id,
        data.scenario_id
    )

    frames = session.get(
        "captured_frames", {}
    ).get(
        str(data.scenario_id), []
    )

    if not frames:

        raise HTTPException(
            404,
            "No captured facial frame for this scenario."
        )

    if image_file is None:

        image_file = frames[-1]

    if image_file not in frames:

        raise HTTPException(
            404,
            "Image does not belong to this scenario."
        )

    # Facial inference and duplicate observation protection
    # remain managed by facial_service.
    with _facial_lock:

        _set_analysis_status(
            session,
            image_file,
            "Analyzing"
        )

        try:

            observation, already_evaluated = (
                _run_facial_analysis(
                    session,
                    data.scenario_id,
                    image_file
                )
            )

        except FacialInferenceError as error:

            _set_analysis_status(
                session,
                image_file,
                "Analysis failed"
            )

            raise HTTPException(
                503,
                str(error)
            ) from error

        except Exception:

            _set_analysis_status(
                session,
                image_file,
                "Analysis failed"
            )

            raise

        if observation is None:

            _set_analysis_status(
                session,
                image_file,
                "No face detected"
            )

            raise HTTPException(
                422,
                "No face was detected in the captured frame."
            )

        _set_analysis_status(
            session,
            image_file,
            "Analyzed"
        )

        result = {
            "status": "success",
            "already_evaluated": already_evaluated,
            "session_id": data.session_id,
            "scenario_id": data.scenario_id,
            "facial_result": observation
        }

        if not already_evaluated:

            result["total_observations"] = len(
                _observations(
                    session,
                    data.scenario_id
                )
            )

    return result


# ---------- Mock Facial Results ----------

@router.post("/api/facial/result")
def save_facial_result(data: FacialResult):

    """Legacy testing endpoint; not used in physical NAO sessions."""

    session = _validate_camera_target(
        data.session_id,
        data.scenario_id
    )

    frames = session.get(
        "captured_frames", {}
    ).get(
        str(data.scenario_id), []
    )

    observation = {
        "observation_id": str(uuid4()),
        "dominant_emotion": data.dominant_emotion,
        "confidence": data.confidence,
        "image_file": frames[-1] if frames else None,
        "source": "mock",
        "recorded_at": _now()
    }

    with _facial_lock:

        observations = _observations(
            session,
            data.scenario_id
        )

        observations.append(observation)

        _backend().save_sessions()

        total = len(observations)

    return {
        "status": "success",
        "session_id": data.session_id,
        "scenario_id": data.scenario_id,
        "facial_result": observation,
        "total_observations": total
    }
