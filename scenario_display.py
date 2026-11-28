"""Display NAO emotion scenarios on an external monitor."""

import socket
import cv2
import numpy as np

from pathlib import Path
from screeninfo import get_monitors


HOST = "0.0.0.0"
PORT = 5007

ROOT = Path(__file__).resolve().parent

IMAGES = {
    f"SHOW_Q{i}": ROOT / "data" / "scenario_images" / f"Q{i}.jpg"
    for i in range(1, 5)
}

WINDOW_NAME = "motionMate Scenario"


# ---------- Monitor Selection ----------

def select_monitor():
    monitors = get_monitors()

    if not monitors:
        raise RuntimeError("No display detected.")

    for monitor in monitors:
        if not monitor.is_primary:
            return monitor

    return monitors[0]


monitor = select_monitor()

print("Selected display:", monitor.name)
print("Resolution:", monitor.width, "x", monitor.height)
print("Position:", monitor.x, monitor.y)


# ---------- Image Formatting ----------

def fit_image(image):
    height, width = image.shape[:2]

    scale = min(
        monitor.width / width,
        monitor.height / height
    )

    new_width = max(1, int(width * scale))
    new_height = max(1, int(height * scale))

    resized = cv2.resize(
        image,
        (new_width, new_height)
    )

    canvas = np.zeros(
        (monitor.height, monitor.width, 3),
        dtype=np.uint8
    )

    x = (monitor.width - new_width) // 2
    y = (monitor.height - new_height) // 2

    canvas[
        y:y + new_height,
        x:x + new_width
    ] = resized

    return canvas


def create_window():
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


# ---------- Display Server ----------

def main():
    window_created = False
    running = True

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:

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
            while running:

                if window_created:
                    key = cv2.waitKey(1) & 0xFF

                    if key == 27:
                        break

                try:
                    connection, address = server.accept()

                except socket.timeout:
                    continue

                with connection:
                    connection.settimeout(3)

                    try:
                        command = connection.recv(1024).decode(
                            "utf-8"
                        ).strip()

                        print("Received:", command)

                        if command in IMAGES:

                            image_path = IMAGES[command]

                            if not image_path.is_file():
                                connection.sendall(b"IMAGE_NOT_FOUND\n")
                                continue

                            image = cv2.imread(str(image_path))

                            if image is None:
                                connection.sendall(b"IMAGE_ERROR\n")
                                continue

                            if not window_created:
                                create_window()
                                window_created = True

                            cv2.imshow(
                                WINDOW_NAME,
                                fit_image(image)
                            )

                            cv2.waitKey(100)

                            connection.sendall(b"IMAGE_READY\n")

                            print(
                                command,
                                "displayed successfully",
                                flush=True
                            )

                        elif command == "CLOSE_DISPLAY":

                            connection.sendall(b"DISPLAY_CLOSED\n")
                            running = False

                        else:
                            connection.sendall(b"UNKNOWN_COMMAND\n")

                    except Exception as error:
                        print("ERROR:", error, flush=True)

                        try:
                            connection.sendall(b"IMAGE_ERROR\n")
                        except OSError:
                            pass

        finally:
            cv2.destroyAllWindows()

    print("Scenario Display stopped.")


if __name__ == "__main__":
    main()