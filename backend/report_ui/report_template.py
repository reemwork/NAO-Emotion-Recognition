"""Render the NAO session report with embedded local assets."""

import base64
import json
from pathlib import Path

TEMPLATE_DIR = Path(__file__).resolve().parent


def render_report(report, facial):
    payload = {
        "session": report.get("session_metadata", {}),
        "first_attempt_performance": report.get(
            "first_attempt_performance", {}
        ),
        "attempt_history": report.get("attempt_history", []),
        "facial": facial,
    }

    data_json = json.dumps(payload, ensure_ascii=False)
    data_json = (
        data_json.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )

    html = (TEMPLATE_DIR / "index.html").read_text(encoding="utf-8")
    css = (TEMPLATE_DIR / "style.css").read_text(encoding="utf-8")
    js = (TEMPLATE_DIR / "script.js").read_text(encoding="utf-8")

    robot = (TEMPLATE_DIR / "assets" / "nao-robot.svg").read_bytes()
    robot_data = base64.b64encode(robot).decode("ascii")

    html = html.replace(
        '<link rel="stylesheet" href="style.css">',
        f"<style>{css}</style>",
    )

    html = html.replace(
        'src="assets/nao-robot.svg"',
        f'src="data:image/svg+xml;base64,{robot_data}"',
    )

    html = html.replace(
        '<script src="script.js"></script>',
        f"<script>window.NAO_REPORT_DATA={data_json};</script>"
        f"<script>{js}</script>",
    )

    return html