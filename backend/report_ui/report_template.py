# Responsible: Rawan
# Backend integration: Reem
# This file generates the session report using the data
# received from our backend.

"""Python adapter for the NAO Emotion Lab report page.

Integration in the existing report function:
    from report_template import render_report
    # Add this at the point where the existing Python function returns its HTML:
    return render_report(report, facial)

The returned string is a complete HTML document. Keep style.css, script.js and
assets/ beside it (or use write_report to copy them to a report folder).
"""
from __future__ import annotations

import base64
import json
import shutil
from pathlib import Path
from typing import Any, Mapping

TEMPLATE_DIR = Path(__file__).resolve().parent


def render_report(report: Mapping[str, Any], facial: Mapping[str, Any], embed_assets=True) -> str:
    """Render the interactive report using the existing report/facial objects."""
    payload = {
        "session": report.get("session_metadata", report.get("session", {})),
        "first_attempt_performance": report.get("first_attempt_performance", {}),
        "attempt_history": report.get("attempt_history", []),
        "facial": facial,
    }
    # Escape HTML-sensitive characters so user-provided text cannot terminate
    # the embedded JSON script element.
    data_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    data_json = (data_json.replace("&", "\\u0026").replace("<", "\\u003c")
                 .replace(">", "\\u003e").replace("\u2028", "\\u2028")
                 .replace("\u2029", "\\u2029"))
    html = (TEMPLATE_DIR / "index.html").read_text(encoding="utf-8")
    marker = '  <script src="script.js"></script>'
    injection = f'  <script>window.NAO_REPORT_DATA={data_json};</script>\n{marker}'
    if marker not in html:
        raise RuntimeError("Could not find the report data insertion point in index.html")

    html = html.replace(marker, injection)

    if embed_assets:
        css = (TEMPLATE_DIR / "style.css").read_text(encoding="utf-8")
        js = (TEMPLATE_DIR / "script.js").read_text(encoding="utf-8")
        robot = base64.b64encode((TEMPLATE_DIR / "assets/nao-robot.svg").read_bytes()).decode("ascii")

        html = html.replace('<link rel="stylesheet" href="style.css">', f"<style>{css}</style>")
        html = html.replace('src="assets/nao-robot.svg"', f'src="data:image/svg+xml;base64,{robot}"')
        html = html.replace('<script src="script.js"></script>', f"<script>{js}</script>")

    return html


def write_report(report: Mapping[str, Any], facial: Mapping[str, Any], output_dir: str | Path) -> Path:
    """Write a self-contained report folder with its required local assets."""
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("style.css", "script.js"):
        shutil.copy2(TEMPLATE_DIR / name, destination / name)
    shutil.copytree(TEMPLATE_DIR / "assets", destination / "assets", dirs_exist_ok=True)
    target = destination / "index.html"
    target.write_text(render_report(report, facial, embed_assets=False), encoding="utf-8")
    return target
