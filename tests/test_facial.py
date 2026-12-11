import pytest

from backend.facial_classifier import (
    normalize_detections,
    FacialInferenceError
)


# UT-06: No face detected
def test_no_face_detected():

    detections = []

    result = normalize_detections(detections)

    assert result is None


# UT-07: Multiple faces detected
def test_multiple_faces_detected():

    detections = [
        {
            "emo_label": "happy",
            "emo_proba": 0.90
        },
        {
            "emo_label": "sad",
            "emo_proba": 0.85
        }
    ]

    with pytest.raises(
        FacialInferenceError,
        match="Multiple faces detected"
    ):
        normalize_detections(detections)