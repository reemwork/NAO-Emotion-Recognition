# Responsible: Reem
# This file captures images from nao camera and transfer them to our laptop.
# We capture up to 4 images for each scenario.

import re
import time
import subprocess
import threading

from pathlib import Path
from uuid import uuid4


# camera settings

MAX_FRAMES_PER_SCENARIO = 4

CAPTURE_INTERVAL = 2.0
MAX_CAPTURE_DURATION = 120.0

CAPTURE_TIMEOUT = 6
TRANSFER_TIMEOUT = 8
CLEANUP_TIMEOUT = 5

TRANSFER_RETRIES = 1
CLEANUP_RETRIES = 1

SSH_OPTIONS = [
    "-o", "BatchMode=yes", #no password prompt
    "-o", "ConnectTimeout=5" #timeout for the ssh connection
]


# code that runs inside nao

ROBOT_SCRIPT = r'''
from naoqi import ALProxy
import os

camera = ALProxy("ALPhotoCapture", "127.0.0.1", 9559)

camera.setCameraID(0)  # top camera
camera.setResolution(2)  # 640x480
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


# take a picture from nao using ssh

def capture_remote_frame(nao_ip, capture_id):

    robot = "nao@" + nao_ip

    script = ROBOT_SCRIPT.replace(
        "__LABEL__",
        capture_id
    )

    try:
        result = subprocess.run(
            [
                "ssh",
                *SSH_OPTIONS,
                robot,
                "env PYTHONPATH="
                "/opt/aldebaran/lib/python2.7/site-packages:"
                "/opt/aldebaran/lib python -"
            ],
            input=script,
            capture_output=True,
            text=True,
            timeout=CAPTURE_TIMEOUT,
            check=True
        )

    except (subprocess.SubprocessError, OSError) as error:
        raise RuntimeError(
            f"capture: {error}"
        ) from error

    remote_path = None

    # get the image path from nao

    for line in result.stdout.splitlines():

        if line.startswith("__IMAGE__="):

            remote_path = line.split(
                "=", 1
            )[1].strip()

            break

    expected_path = f"/home/nao/{capture_id}.jpg"

    if remote_path != expected_path:
        raise RuntimeError(
            "capture: Invalid remote image path."
        )

    return remote_path


# transfer the image to our laptop using scp

def transfer_remote_frame(
    nao_ip,
    remote_path,
    destination
):

    robot = "nao@" + nao_ip

    destination = Path(destination)

    last_error = None

    for attempt in range(TRANSFER_RETRIES + 1):

        try:
            subprocess.run(
                [
                    "scp",
                    *SSH_OPTIONS,
                    f"{robot}:{remote_path}",
                    str(destination)
                ],
                capture_output=True,
                check=True,
                timeout=TRANSFER_TIMEOUT
            )

            # make sure the image was transfered correctly

            if (
                not destination.is_file()
                or destination.stat().st_size == 0
            ):
                raise RuntimeError(
                    "Invalid transferred image."
                )

            return destination

        except (
            subprocess.SubprocessError,
            OSError,
            RuntimeError
        ) as error:

            last_error = error

            destination.unlink(missing_ok=True)

            print(
                "[CAMERA] Transfer attempt failed:",
                attempt + 1,
                error,
                flush=True
            )

    raise RuntimeError(
        f"transfer: {last_error}"
    ) from last_error


# delete the image from nao

def cleanup_remote_frame(nao_ip, remote_path):

    robot = "nao@" + nao_ip

    # make sure the path is valid before deleting the image

    if not re.fullmatch(
        r"/home/nao/[A-Za-z0-9_]+\.jpg",
        remote_path
    ):
        raise ValueError(
            "Invalid remote cleanup path."
        )

    for attempt in range(CLEANUP_RETRIES + 1):

        try:
            subprocess.run(
                [
                    "ssh",
                    *SSH_OPTIONS,
                    robot,
                    f"rm -f -- {remote_path}"
                ],
                capture_output=True,
                check=True,
                timeout=CLEANUP_TIMEOUT
            )

            return True

        except (
            subprocess.SubprocessError,
            OSError
        ) as error:

            print(
                "[CAMERA] Cleanup attempt failed:",
                attempt + 1,
                error,
                flush=True
            )

    return False


# capture and transfer one image

def capture_single_frame(
    nao_ip,
    capture_id,
    output_dir,
    on_transferred=None,
    on_error=None
):

    capture_id = re.sub(
        r"[^A-Za-z0-9_]",
        "_",
        str(capture_id)
    )

    output_dir = Path(output_dir)

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = output_dir / f"{capture_id}.jpg"

    # take the picture from nao

    remote_path = capture_remote_frame(
        nao_ip,
        capture_id
    )

    # transfer it to our laptop

    destination = transfer_remote_frame(
        nao_ip,
        remote_path,
        destination
    )

    # let the system know the image is ready

    if on_transferred is not None:
        on_transferred()

    # delete it from nao after the transfer is done

    cleaned = cleanup_remote_frame(
        nao_ip,
        remote_path
    )

    if not cleaned:

        message = (
            "cleanup: Failed to remove remote image: "
            + remote_path
        )

        print(
            "[CAMERA]",
            message,
            flush=True
        )

        if on_error is not None:
            on_error(message)

    return destination


# manage the camera

class NAOCameraCapture:
    """Manage the camera during the recording."""

    def __init__(
        self,
        nao_ip,
        output_dir,
        interval=CAPTURE_INTERVAL,
        max_frames=MAX_FRAMES_PER_SCENARIO
    ):

        if interval <= 0:
            raise ValueError(
                "Invalid capture interval."
            )

        if (
            not isinstance(max_frames, int)
            or not 1 <= max_frames <= MAX_FRAMES_PER_SCENARIO
        ):
            raise ValueError(
                "Invalid frame limit."
            )

        self.nao_ip = nao_ip
        self.output_dir = Path(output_dir)

        self.interval = interval
        self.max_frames = max_frames

        self.stop_event = threading.Event()
        self.ready_event = threading.Event()

        self.thread = None

        self.image_paths = []
        self.errors = []


    # keep taking pictures

    def _capture_loop(self):

        started_at = time.monotonic()

        try:

            # stop when we have enough images or the recording ends

            while (
                not self.stop_event.is_set()
                and len(self.image_paths) < self.max_frames
            ):

                # dont keep the camera running for too long

                if (
                    time.monotonic() - started_at
                    >= MAX_CAPTURE_DURATION
                ):

                    self.errors.append(
                        "capture: Maximum duration reached."
                    )

                    break

                frame_started = time.monotonic()

                try:

                    # give each image a unique name so they dont overwrite each other

                    image_path = capture_single_frame(
                        self.nao_ip,
                        "frame_" + uuid4().hex,
                        self.output_dir,
                        on_transferred=self.ready_event.set,
                        on_error=self.errors.append
                    )

                    self.image_paths.append(image_path)

                    print(
                        "[CAMERA] Captured:",
                        image_path,
                        flush=True
                    )

                    print(
                        "[CAMERA] Frame count:",
                        len(self.image_paths),
                        "/",
                        self.max_frames,
                        flush=True
                    )

                except Exception as error:

                    self.errors.append(str(error))

                    print(
                        "[CAMERA]",
                        error,
                        flush=True
                    )

                if (
                    self.stop_event.is_set()
                    or len(self.image_paths) >= self.max_frames
                ):
                    break

                # wait before taking the next picture

                elapsed = (
                    time.monotonic() - frame_started
                )

                self.stop_event.wait(
                    max(0, self.interval - elapsed)
                )

        finally:

            if len(self.image_paths) >= self.max_frames:

                print(
                    "[CAMERA] Frame limit reached.",
                    flush=True
                )


    # start the camera

    def start(self):

        if (
            self.thread is not None
            and self.thread.is_alive()
        ):
            raise RuntimeError(
                "Camera is already running."
            )

        self.stop_event.clear()
        self.ready_event.clear()

        self.image_paths = []
        self.errors = []

        # run the camera in background without blocking the interaction

        self.thread = threading.Thread(
            target=self._capture_loop,
            daemon=True
        )

        self.thread.start()

        print(
            "[CAMERA] Capture requested.",
            flush=True
        )

        print(
            "[CAMERA] Target frames:",
            self.max_frames,
            flush=True
        )


    # check if the first image is ready

    def wait_until_ready(self, timeout=8):

        return self.ready_event.wait(timeout)


    # stop the camera

    def stop(self):

        self.stop_event.set()

        if self.thread is not None:

            # give the camera enough time to finish the current image

            maximum_wait = (
                CAPTURE_TIMEOUT
                + TRANSFER_TIMEOUT * (TRANSFER_RETRIES + 1)
                + CLEANUP_TIMEOUT * (CLEANUP_RETRIES + 1)
                + 2
            )

            self.thread.join(timeout=maximum_wait)

            if self.thread.is_alive():

                raise RuntimeError(
                    "Camera did not stop in time."
                )

        print(
            "[CAMERA] Capture stopped.",
            flush=True
        )

        print(
            "[CAMERA] Total frames:",
            len(self.image_paths),
            "/",
            self.max_frames,
            flush=True
        )

        return self.image_paths.copy()