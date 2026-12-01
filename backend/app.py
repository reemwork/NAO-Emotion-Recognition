# Responsible: Reem
# This is the main backend file.
# It connects all parts of our system using FastAPI.

from fastapi import FastAPI

from backend.emotion_classifier import classify_emotion
from backend import audio, reports, responses, sessions_api, state, vision
from backend.schemas import (
    ChildResponse,
    FacialResult,
    ScenarioEvent,
    ScenarioRecovery,
    SessionEnd,
)

app = FastAPI(title="NAO Emotion Training Backend", version="1.0")


# share the same session data between all files

ROOT = state.ROOT
SCENARIOS_FILE = state.SCENARIOS_FILE
SESSIONS_FILE = state.SESSIONS_FILE
scenarios_db = state.scenarios_db
sessions = state.sessions
load_sessions = state.load_sessions
save_sessions = state.save_sessions


# check if the backend is running

@app.get("/")
def read_root():
    return {"status": "online"}


# connect all the api routes to our backend

for feature in (sessions_api, responses, reports, audio, vision):
    app.include_router(feature.router)


# keep the old function names so our previous code still works

# session and scenario functions

record_scenario_issue = sessions_api.record_scenario_issue
start_session = sessions_api.start_session
end_session = sessions_api.end_session
get_next_scenario = sessions_api.get_next_scenario
start_scenario = sessions_api.start_scenario
complete_scenario = sessions_api.complete_scenario
recover_scenario = sessions_api.recover_scenario
get_session_results = sessions_api.get_session_results


# childs response

submit_response = responses.submit_response


# report functions

generate_session_report = reports.generate_session_report
view_session_report = reports.view_session_report


# audio and transcription

whisper_model = audio.whisper_model
transcribe_audio = audio.transcribe_audio
upload_nao_audio = audio.upload_nao_audio
capture_nao_audio = audio.capture_nao_audio
evaluate_audio = audio.evaluate_audio


# camera and facial emotion

classify_facial_frame = vision.classify_facial_frame
upload_camera_frame = vision.upload_camera_frame
upload_raw_camera_frame = vision.upload_raw_camera_frame
upload_session_frame = vision.upload_session_frame
evaluate_facial_frame = vision.evaluate_facial_frame
save_facial_result = vision.save_facial_result