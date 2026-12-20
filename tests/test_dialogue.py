import json
from unittest.mock import MagicMock

import pytest

from backend import dialogue


def mock_stream(monkeypatch, events):
    response = MagicMock()
    response.__enter__.return_value = response
    response.iter_lines.return_value = [json.dumps(event).encode() for event in events]
    post = MagicMock(return_value=response)
    monkeypatch.setattr(dialogue.requests, "post", post)
    return post


def test_dialogue_uses_context_and_limits_history(monkeypatch):
    post = mock_stream(monkeypatch, [
        {"message": {"content": "That sounds"}, "done": False},
        {"message": {"content": " fun!"}, "done": False},
        {"done": True, "load_duration": 100_000_000, "done_reason": "stop"},
    ])
    monkeypatch.setattr(dialogue, "DIALOGUE_MODEL", "test-model")
    history = []
    for i in range(5):
        spoken = []
        reply, timing = dialogue.respond(f"Topic {i}", history, spoken.append)
        assert reply == "".join(spoken) == "That sounds fun!"
        assert 0 <= timing["first"] <= timing["total"]
        assert timing["load"] == 0.1 and timing["stop"] == "stop"
    messages = post.call_args.kwargs["json"]["messages"]
    assert post.call_args.kwargs["stream"] is True
    assert post.call_args.kwargs["json"]["model"] == "test-model"
    assert messages[0]["role"] == "system"
    assert messages[1]["content"] == "Topic 0"
    assert messages[-1]["content"] == "Topic 4"
    assert len(history) == 8
    assert history[0]["content"] == "Topic 1"


@pytest.mark.parametrize("events", [[{"done": True}], [{"message": {"content": "Hi"}}]])
def test_invalid_reply_does_not_update_history(monkeypatch, events):
    mock_stream(monkeypatch, events)
    history = []
    with pytest.raises(ValueError):
        dialogue.respond("Hello", history)
    assert history == []
