
# Responsible: Reem
# This file loads and saves our session data in json files.

import json
import os

from pathlib import Path
from threading import RLock


# file locations

ROOT = Path(__file__).resolve().parent.parent

SCENARIOS_FILE = ROOT / "data" / "scenarios.json"
SESSIONS_FILE = ROOT / "data" / "sessions.json"


# protect the session data

# make sure we dont change or save the data at the same time
SESSION_LOCK = RLock()

# keep the old name so the other code still works
_save_lock = SESSION_LOCK


# load the scenarios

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


# load the saved sessions

def load_sessions():

    with SESSION_LOCK:

        # start with empty sessions if the file doesnt exist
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


# save the sessions

def save_sessions():

    # save the data in a temp file first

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

            # replace the old file after saving is done
            temp_file.replace(SESSIONS_FILE)

        except Exception:

            try:

                # delete the temp file if saving failed
                temp_file.unlink(
                    missing_ok=True
                )

            except OSError:
                pass

            raise
