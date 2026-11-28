# motionMate - NAO Integration Guide

**Project:** NAO-Based Emotion Recognition System
**University:** University of Jeddah
**Last updated:** November 28, 2026
**Status:** Physical end-to-end validation pending.

## 1. Overview

motionMate integrates a physical NAO V6 robot with an
external Windows computer to support structured
emotion-recognition activities.

NAO handles human-robot interaction, audio recording,
and camera acquisition.

All AI inference runs locally on the external computer.

The current scope is technical prototype validation
using predefined scenarios, without testing with
children with ASD.

## 2. System Components

| Component | Responsibility |
|---|---|
| Choregraphe | Robot interaction and recording |
| Discovery Server | Automatic laptop discovery |
| Scenario Display | External monitor image display |
| Interaction Server | Session coordination |
| NAO Camera | Physical image capture and transfer |
| Integration Bridge | Communication with FastAPI |
| FastAPI | Session management and data processing |
| Whisper Small | Speech-to-text transcription |
| Qwen2.5-VL 3B | Verbal emotion classification |
| ResMaskingNet | Facial expression classification |
| Session Report | Presentation of recorded results |

## 3. Prerequisites

- Physical NAO V6 robot.
- Windows computer.
- Python 3.11 and project virtual environment.
- Installed Python dependencies.
- Ollama and qwen2.5vl:3b.
- Locally available model weights.
- Choregraphe interaction behavior.
- Configured SSH authentication.
- SSH and SCP executables.
- FFmpeg.
- External monitor.
- Required scenario images.

## 4. Installation

From the repository root:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Verify dependencies:

```powershell
pip check
```

Verify the local language model:

```powershell
ollama list
```

If the required model is missing:

```powershell
ollama pull qwen2.5vl:3b
```

## 5. Scenario Images

The following images must be available locally:

```text
data/scenario_images/
    Q1.jpg
    Q2.jpg
    Q3.jpg
    Q4.jpg
```

| Scenario | Reference Emotion |
|---|---|
| Q1 | Happy |
| Q2 | Sad |
| Q3 | Angry |
| Q4 | Neutral |

Scenario images are excluded from Git until
their usage rights are verified.

## 6. External Monitor Setup

1. Connect the external monitor.
2. Press Windows + P.
3. Select Extend.
4. Keep the laptop display as the primary monitor.

The display server automatically selects the first
non-primary monitor.

If no secondary monitor is available, it uses
the primary monitor.

Scenario images are displayed in fullscreen while
preserving their original aspect ratio.

## 7. Starting the System

1. Power on the physical NAO robot.
2. Connect NAO and the computer to a reachable network.
3. Verify the robot's current IPv4 address.
4. Connect the external monitor.
5. Close any previously running project servers.
6. Double-click START_NAO.bat.

Alternatively:

```powershell
.\START_NAO.ps1 -NaoIP YOUR_NAO_IP
```

The startup script:

- Checks SSH port availability.
- Checks or starts Ollama.
- Verifies the required Qwen model.
- Checks or starts FastAPI.
- Saves the selected robot IP locally.
- Starts the integrated interaction server.
- Starts the scenario display server.
- Starts the laptop discovery server.

After all services are ready, connect Choregraphe
to the physical robot and play the interaction behavior.

SSH port availability does not guarantee successful
SSH authentication or NAOqi communication.

## 8. Network Services

| Service | Protocol | Port |
|---|---|---|
| SSH/SCP | TCP | 22 |
| NAOqi | TCP | 9559 |
| Interaction Server | TCP | 5005 |
| Scenario Display | TCP | 5007 |
| Discovery Server | UDP | 5008 |
| FastAPI | HTTP | 8000 |
| Ollama | HTTP | 11434 |

FastAPI is bound to 127.0.0.1.
The integration uses the local Ollama endpoint.

Robot-facing services should be used only on
trusted networks.

## 9. Interaction Workflow

1. NAO discovers the laptop.
2. NAO requests the scenario image.
3. The image is displayed on the external monitor.
4. NAO asks an open-ended question.
5. NAO signals the beginning of answer recording.
6. The laptop starts physical NAO camera acquisition.
7. NAO records the spoken response.
8. NAO signals the end of answer recording.
9. Camera capture stops.
10. Audio is transferred for verbal evaluation.
11. Captured images are processed independently.
12. NAO proceeds according to the interaction behavior.
13. Session results are saved.

Retries and confirmation responses are coordinated
by the Choregraphe interaction behavior.

## 10. Verbal Evaluation

```text
NAO Microphone
    |
    v
WAV Audio
    |
    v
Whisper Small
    |
    v
Transcribed Text
    |
    v
Qwen2.5-VL 3B
    |
    v
Predicted Emotion
    |
    v
Reference Label Comparison
    |
    v
Correct / Incorrect / Unclear
```

Qwen receives text-only input.

Supported verbal labels:

- Happy
- Sad
- Angry
- Neutral
- Unclear

Verbal correctness does not depend on facial
expression classification.

## 11. Facial Expression Processing

```text
NAO Top Camera
    |
    v
SSH Capture
    |
    v
SCP Image Transfer
    |
    v
Session Frame Upload
    |
    v
ResMaskingNet
    |
    v
Facial Expression and Confidence
```

Camera configuration:

| Parameter | Value |
|---|---|
| Camera | Top camera |
| Resolution | 640 x 480 |
| Format | JPEG |
| Target capture interval | 2 seconds |
| Maximum capture duration | 120 seconds |
| Readiness timeout | 8 seconds |
| Stop timeout | 10 seconds |

Facial processing runs through a background worker.

Previously started scenarios can receive delayed
camera processing while the session remains active.

Each image is evaluated using its specific file reference.

Facial observations are stored by scenario and remain
independent of verbal responses and attempt numbers.

The configured timing values require physical
performance validation.

## 12. Communication Events

| Command | Purpose |
|---|---|
| MOTIONMATE_DISCOVER | Discover laptop |
| SHOW_Q1 - SHOW_Q4 | Display scenario images |
| ANSWER_RECORDING_START | Start camera capture |
| ANSWER_RECORDING_END | Stop camera capture |
| EMOTION_AUDIO | Submit primary spoken response |
| NO_RESPONSE | Record unanswered attempt |
| CONFIRM_AUDIO | Submit confirmation audio |
| SESSION_END | Finalize session |

The laptop also supports CONFIRM_NO_RESPONSE.
Its transmission from the robot requires verification.

## 13. Session Reports

JSON report:

```text
http://127.0.0.1:8000/api/session/{session_id}/report
```

HTML report:

```text
http://127.0.0.1:8000/api/session/{session_id}/report/view
```

Raw session information:

```text
http://127.0.0.1:8000/api/session/{session_id}
```

The backend records:

- Transcribed responses.
- Reference labels.
- Predicted verbal emotions.
- Answer evaluations.
- Attempt numbers.
- Response times.
- No-response events.
- Confirmation results.
- Facial observations.
- Captured image references.
- Camera issues.
- Session ending reason.

The current report displays independent verbal
and facial results.

Report compatibility with the newly added session
fields requires further updates.

No automated engagement assessment is performed.

## 14. Local Data Storage

```text
data/
    camera_captures/
    session_audio/
    session_frames/
    scenario_images/
    startup_logs/
    sessions.json
```

The saved NAO IP is stored in:

```text
nao_connection.json
```

Recorded data and startup logs must remain local.

## 15. Stopping the System

Allow the session to finish and wait for all
camera processing to complete.

Verify that the session and report have been saved.

Double-click:

```text
STOP_NAO.bat
```

The shutdown script attempts to stop the project
Python services without deleting saved session data.

Ollama remains running.

Do not use the shutdown script during recording
or active AI processing.

Verify that all project service ports have closed.

## 16. Validation Status

Previously verified:

- Standalone physical NAO audio recording.
- Standalone physical NAO camera acquisition.
- SSH/SCP file transfer.
- Local Whisper inference.
- Local Qwen inference.
- Local ResMaskingNet inference.
- Local backend and report generation.

Verified on November 28, 2026:

- Virtual NAO laptop discovery.
- External monitor detection.
- Fullscreen scenario display.
- Q1-Q4 image switching.
- Python syntax checks.
- Python import checks.
- Installed dependency consistency.

Implemented but awaiting physical validation:

- Integrated startup and shutdown.
- Complete robot interaction workflow.
- Audio-camera synchronization.
- Background facial processing.
- Camera readiness and stop timing.
- Recovery behavior.
- Session finalization timing.

Virtual NAO does not provide the required
ALAudioDevice service in the current environment.

Full physical NAO end-to-end validation remains pending.

## 17. Known Limitations

- Camera acquisition frequency depends on SSH/SCP latency.
- AI models may compete for computing resources.
- Session finalization waits for pending facial processing.
- Robot communication timeouts require measurement.
- Startup may leave services running after partial failure.
- Shutdown process detection requires verification.
- Report updates for new session fields remain pending.
- Descriptive verbal-facial comparison from the approved
  abstract is not implemented in the current workflow.

## 18. Privacy

Audio, transcripts, facial images, and session reports
must be treated as potentially sensitive information.

Keep generated data outside version control.

Use authorized adult testers and predefined scenarios.

The current prototype does not establish clinical
effectiveness or actual internal emotional states.