
# NAO-Based Emotion Recognition System for Children with Autism Spectrum Disorder

## Project Overview

This project presents a NAO-based emotion recognition assessment prototype designed to support structured emotional recognition activities and provide session reports for specialist review.

The system evaluates verbal descriptions of predefined emotional images and independently analyzes observable facial expressions.

The prototype is intended for assessment support and technical evaluation, not clinical diagnosis, treatment, or training.

## Main Features

- Interactive assessment using NAO V6.
- Four predefined emotional scenarios.
- Automated speech transcription.
- Semantic emotion classification.
- Verbal response evaluation.
- Independent facial expression recognition.
- Guided confirmation and response recovery.
- Local session data storage.
- Interactive HTML session reporting.
- Automated backend unit testing.

## System Architecture

NAO handles physical interaction, speech output, audio recording, and facial image acquisition.

The host laptop handles AI inference, backend services, session management, external scenario presentation, and report generation.

Communication is established through a local network using UDP, TCP, SSH/SCP, and REST APIs.

## Technologies

| Component | Technology |
|---|---|
| Robot | NAO V6 |
| Robot Behavior | Choregraphe and NAOqi |
| Backend | Python and FastAPI |
| Speech-to-Text | Whisper-small |
| Verbal Classification | Qwen2.5-VL-3B through Ollama |
| Facial Expression Recognition | ResMaskingNet |
| Scenario Display | Tkinter and Pillow |
| Reporting | HTML, CSS, JavaScript |
| Storage | JSON and local file system |
| Testing | pytest |

## Repository Structure

```text
NAO-Emotion-Recognition/
├── backend/
│   ├── report_ui/
│   ├── vision/
│   └── Backend processing modules
├── NAO_be/
├── NAO_test/
├── data/
│   └── scenarios.json
├── tests/
├── test_evidence/
├── discovery_server.py
├── integration_bridge.py
├── interaction_server_integrated.py
├── nao_camera.py
├── nao_capture.py
├── scenario_display.py
├── START.bat
├── START_NAO.ps1
├── STOP.bat
├── STOP_NAO.ps1
├── requirements.txt
└── HOW_TO_RUN.txt
```

## Prerequisites

- NAO V6 robot.
- Windows host laptop.
- Python 3.11 environment.
- External monitor.
- Local network connection.
- Ollama with the qwen2.5vl:3b model.
- Whisper-small and ResMaskingNet model resources.
- Configured SSH authentication.
- Installed NAO interaction behavior from NAO_test.

The repository does not include model weights, private session data, or local connection settings.

Scenario images must be prepared separately in the following directory:

```text
data/scenario_images/
├── Q1.jpg
├── Q2.jpg
├── Q3.jpg
└── Q4.jpg
```

The corresponding reference emotions are Happy, Sad, Angry, and Neutral, respectively.

Use appropriately licensed images and retain their source information.

## Running the System

Detailed setup, startup, assessment, and shutdown instructions are provided in [HOW_TO_RUN.txt](HOW_TO_RUN.txt).

After completing the required setup, start the laptop services using:

```powershell
.\START_NAO.ps1
```

The robot behavior must be installed and started separately.

To stop the laptop services:

```powershell
.\STOP_NAO.ps1
```

## Unit Testing

Run the automated backend tests using:

```powershell
python -m pytest tests -v
```

The recorded test execution produced the following results:

| Metric | Result |
|---|---|
| Total Tests | 9 |
| Passed | 9 |
| Failed | 0 |
| Pass Rate | 100% |
| Execution Time | 1.42 seconds |

The tests cover audio validation, verbal response evaluation, facial detection validation, and session report calculations.

These tests verify selected software functions rather than AI model prediction accuracy.

Execution evidence is available in [test_evidence](test_evidence/).

## Interactive Demonstration

A standalone session report demonstration was prepared for usability evaluation.

[Open Interactive Session Report](https://reemwork.github.io/nao-usability-demo/)

The demonstration uses synthetic session records and facial expression predictions from four predefined images reused as sixteen simulated camera observations.

It does not contain actual participant session records.

## Privacy and Limitations

- Session data are processed and stored locally.
- Private session records are excluded from version control.
- Facial observations do not contribute to verbal assessment scores.
- Facial expression predictions do not establish internal emotional states.
- The prototype has not been clinically validated.

## Academic Project

University of Jeddah

College of Computer Science and Engineering

Computer Science — Senior Project
