
"""Load and persist NAO training session data."""

import json
import os

from pathlib import Path
from threading import RLock


# ---------- File Paths ----------

ROOT = Path(__file__).resolve().parent.parent

SCENARIOS_FILE = ROOT / "data" / "scenarios.json"
SESSIONS_FILE = ROOT / "data" / "sessions.json"


# ---------- Shared State Lock ----------

# Protect session updates and file writes.
SESSION_LOCK = RLock()

# Preserve compatibility with the previous implementation.
_save_lock = SESSION_LOCK


# ---------- Scenario Loading ----------

def load_scenarios():

    with SCENARIOS_FILE.open(
        "r",
        encoding="utf-8"
    ) as file:

        data = json.load(file)

    if not isinstance(data, list):

        raise ValueError(
            "Invalid scenarios.json structure."
        )

    return data


scenarios_db = load_scenarios()


# ---------- Session Loading ----------

def load_sessions():

    with SESSION_LOCK:

        if not SESSIONS_FILE.exists():
            return {}

        with SESSIONS_FILE.open(
            "r",
            encoding="utf-8"
        ) as file:

            data = json.load(file)

        if not isinstance(data, dict):

            raise ValueError(
                "Invalid sessions.json structure."
            )

        return data


sessions = load_sessions()


# ---------- Session Saving ----------

def save_sessions():

    """Persist session data using atomic file replacement."""

    with SESSION_LOCK:

        SESSIONS_FILE.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        temp_file = SESSIONS_FILE.with_suffix(
            ".json.tmp"
        )

        try:

            with temp_file.open(
                "w",
                encoding="utf-8"
            ) as file:

                json.dump(
                    sessions,
                    file,
                    indent=4,
                    ensure_ascii=False
                )

                file.flush()
                os.fsync(file.fileno())

            temp_file.replace(SESSIONS_FILE)

        except Exception:

            try:

                temp_file.unlink(
                    missing_ok=True
                )

            except OSError:
                pass

            raise
