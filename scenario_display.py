"""Display NAO scenarios on an available monitor."""

import ctypes
import socket

ctypes.windll.user32.SetProcessDpiAwarenessContext(
    ctypes.c_void_p(-4)
)

import tkinter as tk

from PIL import Image, ImageTk
from pathlib import Path
from screeninfo import get_monitors


# ---------- Configuration ----------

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


# ---------- Image Display ----------

def show_image(root, label, image_path, monitor):

    with Image.open(image_path) as image:
        image = image.convert("RGB")

        scale = min(
            monitor.width / image.width,
            monitor.height / image.height
        )

        image = image.resize(
            (
                max(1, int(image.width * scale)),
                max(1, int(image.height * scale))
            ),
            Image.Resampling.LANCZOS
        )

        photo = ImageTk.PhotoImage(image)

    label.configure(image=photo)
    label.image = photo

    root.geometry(
        f"{monitor.width}x{monitor.height}"
        f"{monitor.x:+d}{monitor.y:+d}"
    )

    root.deiconify()
    root.lift()
    root.update()


def close_window(root):
    root.withdraw()


# ---------- TCP Communication ----------

def receive_command(connection):

    data = bytearray()

    while not data.endswith(b"\n"):

        chunk = connection.recv(64)

        if not chunk:
            break

        data.extend(chunk)

        if len(data) > 128:
            raise ValueError("Command too long.")

    return data.decode("utf-8").strip()


# ---------- Display Server ----------

def main():

    monitor = select_monitor()

    print("Selected display:", monitor.name)
    print("Resolution:", monitor.width, "x", monitor.height)
    print("Position:", monitor.x, monitor.y)

    root = tk.Tk()
    root.title(WINDOW_NAME)
    root.overrideredirect(True)
    root.configure(bg="black")
    root.withdraw()

    label = tk.Label(root, bg="black", bd=0)
    label.pack(expand=True)

    root.bind("<Escape>", lambda event: close_window(root))

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:

        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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

                root.update()

                try:
                    connection, address = server.accept()

                except socket.timeout:
                    continue

                with connection:

                    connection.settimeout(3)

                    try:

                        command = receive_command(connection)

                        print("Received:", command, flush=True)

                        if command in IMAGES:

                            image_path = IMAGES[command]

                            if not image_path.is_file():
                                connection.sendall(b"IMAGE_NOT_FOUND\n")
                                continue

                            show_image(
                                root,
                                label,
                                image_path,
                                monitor
                            )

                            connection.sendall(b"IMAGE_READY\n")

                            print(
                                command,
                                "displayed successfully",
                                flush=True
                            )

                        elif command == "CLOSE_DISPLAY":

                            close_window(root)

                            connection.sendall(b"DISPLAY_CLOSED\n")

                            print("Display closed. Ready for next session.")

                        else:

                            connection.sendall(b"UNKNOWN_COMMAND\n")

                    except Exception as error:

                        print("ERROR:", repr(error), flush=True)

                        try:
                            connection.sendall(b"IMAGE_ERROR\n")

                        except OSError:
                            pass

        except KeyboardInterrupt:

            print("\nStopping Scenario Display...")

        finally:

            root.destroy()

    print("Scenario Display stopped.")


if __name__ == "__main__":
    main()
