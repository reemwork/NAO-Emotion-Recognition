
"""Display NAO scenarios on an available monitor."""

import socket
import cv2
import numpy as np

from pathlib import Path
from screeninfo import get_monitors


# ---------- Configuration ----------

HOST = "0.0.0.0"
PORT = 5007

ROOT = Path(__file__).resolve().parent

IMAGES = {
    f"SHOW_Q{i}": (
        ROOT
        / "data"
        / "scenario_images"
        / f"Q{i}.jpg"
    )
    for i in range(1, 5)
}

WINDOW_NAME = "motionMate Scenario"


# ---------- Monitor Selection ----------

def select_monitor():

    monitors = get_monitors()

    if not monitors:

        raise RuntimeError(
            "No display detected."
        )

    for monitor in monitors:

        if not monitor.is_primary:

            return monitor

    return monitors[0]


# ---------- Image Formatting ----------

def fit_image(image, monitor):

    height, width = image.shape[:2]

    scale = min(
        monitor.width / width,
        monitor.height / height
    )

    new_width = max(
        1,
        int(width * scale)
    )

    new_height = max(
        1,
        int(height * scale)
    )

    resized = cv2.resize(
        image,
        (new_width, new_height)
    )

    canvas = np.zeros(
        (
            monitor.height,
            monitor.width,
            3
        ),
        dtype=np.uint8
    )

    x = (
        monitor.width - new_width
    ) // 2

    y = (
        monitor.height - new_height
    ) // 2

    canvas[
        y:y + new_height,
        x:x + new_width
    ] = resized

    return canvas


# ---------- Window Management ----------

def create_window(monitor):

    cv2.namedWindow(
        WINDOW_NAME,
        cv2.WINDOW_NORMAL
    )

    cv2.moveWindow(
        WINDOW_NAME,
        monitor.x,
        monitor.y
    )

    cv2.resizeWindow(
        WINDOW_NAME,
        monitor.width,
        monitor.height
    )

    cv2.waitKey(100)

    cv2.setWindowProperty(
        WINDOW_NAME,
        cv2.WND_PROP_FULLSCREEN,
        cv2.WINDOW_FULLSCREEN
    )


def close_window():

    cv2.destroyAllWindows()
    cv2.waitKey(1)


# ---------- TCP Communication ----------

def receive_command(connection):

    data = bytearray()

    while not data.endswith(b"\n"):

        chunk = connection.recv(64)

        if not chunk:
            break

        data.extend(chunk)

        if len(data) > 128:

            raise ValueError(
                "Command too long."
            )

    return data.decode("utf-8").strip()


# ---------- Display Server ----------

def main():

    monitor = select_monitor()

    print(
        "Selected display:",
        monitor.name,
        flush=True
    )

    print(
        "Resolution:",
        monitor.width,
        "x",
        monitor.height
    )

    print(
        "Position:",
        monitor.x,
        monitor.y
    )

    window_created = False

    with socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    ) as server:

        server.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_REUSEADDR,
            1
        )

        server.bind((HOST, PORT))

        server.listen(5)

        server.settimeout(0.05)

        print("=" * 35)
        print("motionMate Scenario Display")
        print("Waiting for NAO...")
        print("Port:", PORT)
        print("=" * 35)

        try:

            while True:

                # ESC closes the image,
                # not the server.

                if window_created:

                    try:

                        key = cv2.waitKey(1) & 0xFF

                        if key == 27:

                            close_window()

                            window_created = False

                            print(
                                "Image closed. "
                                "Server still running.",
                                flush=True
                            )

                        elif cv2.getWindowProperty(
                            WINDOW_NAME,
                            cv2.WND_PROP_VISIBLE
                        ) < 1:

                            window_created = False

                    except cv2.error:

                        window_created = False

                try:

                    connection, address = (
                        server.accept()
                    )

                except socket.timeout:

                    continue

                with connection:

                    connection.settimeout(3)

                    try:

                        command = receive_command(
                            connection
                        )

                        print(
                            "Received:",
                            command,
                            flush=True
                        )

                        # Show scenario image.

                        if command in IMAGES:

                            image_path = IMAGES[command]

                            if not image_path.is_file():

                                connection.sendall(
                                    b"IMAGE_NOT_FOUND\n"
                                )

                                continue

                            image = cv2.imread(
                                str(image_path)
                            )

                            if image is None:

                                connection.sendall(
                                    b"IMAGE_ERROR\n"
                                )

                                continue

                            if not window_created:

                                create_window(monitor)

                                window_created = True

                            cv2.imshow(
                                WINDOW_NAME,
                                fit_image(
                                    image,
                                    monitor
                                )
                            )

                            cv2.waitKey(100)

                            connection.sendall(
                                b"IMAGE_READY\n"
                            )

                            print(
                                command,
                                "displayed successfully",
                                flush=True
                            )

                        # Close display without
                        # stopping the server.

                        elif command == "CLOSE_DISPLAY":

                            close_window()

                            window_created = False

                            connection.sendall(
                                b"DISPLAY_CLOSED\n"
                            )

                            print(
                                "Display closed. "
                                "Ready for next session.",
                                flush=True
                            )

                        else:

                            connection.sendall(
                                b"UNKNOWN_COMMAND\n"
                            )

                    except Exception as error:

                        print(
                            "ERROR:",
                            repr(error),
                            flush=True
                        )

                        try:

                            connection.sendall(
                                b"IMAGE_ERROR\n"
                            )

                        except OSError:
                            pass

        except KeyboardInterrupt:

            print(
                "\nStopping Scenario Display...",
                flush=True
            )

        finally:

            close_window()

    print("Scenario Display stopped.")


# ---------- Entry Point ----------

if __name__ == "__main__":

    main()
