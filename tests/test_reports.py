import pytest

from types import SimpleNamespace
from unittest.mock import Mock

from backend import reports
from backend.report_ui import report_template


# Create an isolated session for report testing
@pytest.fixture
def mock_report(monkeypatch):

    session = {
        "status": "completed",
        "results": [],
        "scenario_progress": {},
        "captured_frames": {},
        "facial_observations": {}
    }

    ctx = SimpleNamespace(
        sessions={"test-session": session},
        scenarios_db=[
            {"scenario_id": i}
            for i in range(1, 5)
        ]
    )

    monkeypatch.setattr(
        reports,
        "_backend",
        lambda: ctx
    )

    renderer = Mock(return_value="Test report")

    monkeypatch.setattr(
        report_template,
        "render_report",
        renderer
    )

    return session, renderer


# UT-08: First-attempt accuracy
def test_first_attempt_accuracy(mock_report):

    session, renderer = mock_report

    session["results"] = [
        {
            "scenario_id": 1,
            "attempt": 1,
            "evaluation": "Correct"
        },
        {
            "scenario_id": 2,
            "attempt": 1,
            "evaluation": "Incorrect"
        },
        {
            "scenario_id": 2,
            "attempt": 2,
            "evaluation": "Correct"
        },
        {
            "scenario_id": 3,
            "attempt": 1,
            "evaluation": "Unclear"
        },
        {
            "scenario_id": 4,
            "attempt": 1,
            "evaluation": "Correct"
        }
    ]

    reports.view_session_report("test-session")

    renderer.assert_called_once()

    ui_report = renderer.call_args.args[0]

    accuracy = ui_report[
        "first_attempt_performance"
    ]["accuracy_excluding_unclear"]

    assert accuracy == pytest.approx(66.67)


# UT-09: No evaluable responses
def test_no_evaluable_responses(mock_report):

    session, renderer = mock_report

    session["results"] = [
        {
            "scenario_id": 1,
            "attempt": 1,
            "evaluation": "Unclear"
        }
    ]

    reports.view_session_report("test-session")

    renderer.assert_called_once()

    ui_report = renderer.call_args.args[0]

    accuracy = ui_report[
        "first_attempt_performance"
    ]["accuracy_excluding_unclear"]

    assert accuracy is None