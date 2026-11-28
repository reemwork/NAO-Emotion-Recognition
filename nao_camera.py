"""Physical NAO camera capture and image transfer."""

import re
import time
import subprocess
import threading

from pathlib import Path
from uuid import uuid4


CAPTURE_INTERVAL = 2.0
MAX_CAPTURE_DURATION = 120.0

SSH_OPTIONS = [
    "-o", "BatchMode=yes",
    "-o", "ConnectTimeout=3"
]


ROBOT_SCRIPT = r'''
from naoqi import ALProxy
import os

camera = ALProxy("ALPhotoCapture", "127.0.0.1", 9559)

camera.setCameraID(0)
camera.setResolution(2)
camera.setPictureFormat("jpg")

name = "__LABEL__"
path = "/home/nao/" + name + ".jpg"

returned = camera.takePicture("/home/nao", name)

if not os.path.isfile(path):
    candidates = (
        returned if isinstance(returned, (list, tuple))
        else [returned]
    )

    for candidate in candidates:
        if isinstance(candidate, basestring) and os.path.isfile(candidate):
            path = candidate
            break

if not os.path.isfile(path) or os.path.getsize(path) == 0:
    raise RuntimeError("Invalid camera image.")

print("__IMAGE__=" + path)
'''


def capture_single_frame(
    nao_ip, capture_id, output_dir, on_transferred=None
):
    """Capture, transfer and remove the remote image."""

    capture_id = re.sub(r"[^A-Za-z0-9_]", "_", str(capture_id))

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    robot = "nao@" + nao_ip
    script = ROBOT_SCRIPT.replace("__LABEL__", capture_id)

    # Capture image on physical NAO.
    try:
        result = subprocess.run(
            [
                "ssh", *SSH_OPTIONS, robot,
                "env PYTHONPATH="
                "/opt/aldebaran/lib/python2.7/site-packages:"
                "/opt/aldebaran/lib python -"
            ],
            input=script,
            capture_output=True,
            text=True,
            timeout=4,
            check=True
        )

    except subprocess.SubprocessError as error:
        raise RuntimeError(f"capture: {error}") from error

    remote_path = None

    for line in result.stdout.splitlines():
        if line.startswith("__IMAGE__="):
            remote_path = line.split("=", 1)[1].strip()
            break

    if remote_path != f"/home/nao/{capture_id}.jpg":
        raise RuntimeError("capture: Invalid remote image path.")

    destination = output_dir / f"{capture_id}.jpg"

    # Transfer image to the laptop.
    try:
        subprocess.run(
            [
                "scp", *SSH_OPTIONS,
                f"{robot}:{remote_path}",
                str(destination)
            ],
            capture_output=True,
            check=True,
            timeout=3
        )

        if not destination.is_file() or destination.stat().st_size == 0:
            raise RuntimeError("Invalid transferred image.")

    except (subprocess.SubprocessError, OSError, RuntimeError) as error:
        destination.unlink(missing_ok=True)
        raise RuntimeError(f"transfer: {error}") from error

    # Signal readiness immediately after successful transfer.
    if on_transferred is not None:
        on_transferred()

    # Remove only this image after successful transfer.
    try:
        subprocess.run(
            [
                "ssh", *SSH_OPTIONS,
                robot, f"rm -- {remote_path}"
            ],
            capture_output=True,
            check=True,
            timeout=2
        )

    except (subprocess.SubprocessError, OSError):
        print(
            "[CAMERA] Remote image cleanup failed.",
            flush=True
        )

    return destination


class NAOCameraCapture:
    """Manage a variable-duration physical camera window."""

    def __init__(self, nao_ip, output_dir, interval=CAPTURE_INTERVAL):

        if interval <= 0:
            raise ValueError("Invalid capture interval.")

        self.nao_ip = nao_ip
        self.output_dir = Path(output_dir)
        self.interval = interval

        self.stop_event = threading.Event()
        self.ready_event = threading.Event()

        self.thread = None
        self.image_paths = []
        self.errors = []

    def _capture_loop(self):

        started_at = time.monotonic()

        try:
            while not self.stop_event.is_set():

                if time.monotonic() - started_at >= MAX_CAPTURE_DURATION:
                    self.errors.append(
                        "capture: Maximum duration reached."
                    )
                    break

                frame_started = time.monotonic()

                try:
                    image_path = capture_single_frame(
                        self.nao_ip,
                        "frame_" + uuid4().hex,
                        self.output_dir,
                        on_transferred=self.ready_event.set
                    )

                    self.image_paths.append(image_path)

                    print(
                        "[CAMERA] Captured:",
                        image_path,
                        flush=True
                    )

                except Exception as error:
                    self.errors.append(str(error))

                    print(
                        "[CAMERA]",
                        error,
                        flush=True
                    )

                    break

                if self.stop_event.is_set():
                    break

                elapsed = time.monotonic() - frame_started

                self.stop_event.wait(
                    max(0, self.interval - elapsed)
                )

        finally:
            self.stop_event.set()
            self.ready_event.set()

    def start(self):

        if self.thread is not None and self.thread.is_alive():
            raise RuntimeError("Camera is already running.")

        self.stop_event.clear()
        self.ready_event.clear()

        self.image_paths = []
        self.errors = []

        self.thread = threading.Thread(
            target=self._capture_loop,
            daemon=True
        )

        self.thread.start()

        print("[CAMERA] Capture requested.", flush=True)

    def wait_until_ready(self, timeout=8):

        self.ready_event.wait(timeout)

        return (
            self.ready_event.is_set()
            and not self.stop_event.is_set()
        )

    def stop(self):

        self.stop_event.set()

        if self.thread is not None:
            self.thread.join(timeout=10)

            if self.thread.is_alive():
                raise RuntimeError("Camera did not stop in time.")

        print("[CAMERA] Capture stopped.", flush=True)

        print(
            "[CAMERA] Total frames:",
            len(self.image_paths),
            flush=True
        )

        return self.image_paths.copy()