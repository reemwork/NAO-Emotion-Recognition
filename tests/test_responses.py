import pytest

from types import SimpleNamespace
from unittest.mock import Mock

from backend import responses
from backend.schemas import ChildResponse


# Create an isolated test session
@pytest.fixture
def mock_backend(monkeypatch):

    session = {
        "status": "active",
        "active_scenario_id": 1,
        "scenario_progress": {
            "1": {"status": "in_progress"}
        },
        "results": []
    }

    ctx = SimpleNamespace(
        sessions={"test-session": session},
        scenarios_db=[
            {
                "scenario_id": 1,
                "reference_label": "Happy"
            }
        ],
        classify_emotion=Mock(),
        save_sessions=Mock()
    )

    monkeypatch.setattr(
        responses,
        "_backend",
        lambda: ctx
    )

    return ctx


# UT-03, UT-04, UT-05
@pytest.mark.parametrize(
    "spoken_text, predicted, expected",
    [
        (
            "He looks happy.",
            "Happy",
            "Correct"
        ),
        (
            "He looks sad.",
            "Sad",
            "Incorrect"
        ),
        (
            "I don't know.",
            "Unclear",
            "Unclear"
        )
    ],
    ids=[
        "UT-03-correct",
        "UT-04-incorrect",
        "UT-05-unclear"
    ]
)
def test_verbal_evaluation(
    mock_backend,
    spoken_text,
    predicted,
    expected
):

    mock_backend.classify_emotion.return_value = predicted

    data = ChildResponse(
        session_id="test-session",
        scenario_id=1,
        spoken_text=spoken_text,
        attempt=1,
        response_time=2.5
    )

    result = responses.submit_response(data)

    assert result["status"] == "success"

    assert (
        result["saved_result"]["evaluation"]
        == expected
    )

    assert (
        result["saved_result"]["predicted_emotion"]
        == predicted
    )

    assert len(
        mock_backend.sessions["test-session"]["results"]
    ) == 1

    mock_backend.save_sessions.assert_called_once()