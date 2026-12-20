from unittest.mock import Mock

import pytest

from backend import dialogue


def test_dialogue_uses_context_and_limits_history(monkeypatch):
    response = Mock()
    response.json.return_value = {"message": {"content": "That sounds fun!"}}
    post = Mock(return_value=response)
    monkeypatch.setattr(dialogue.requests, "post", post)
    history = []
    for i in range(5):
        assert dialogue.respond(f"Topic {i}", history) == "That sounds fun!"
    messages = post.call_args.kwargs["json"]["messages"]
    assert messages[0]["role"] == "system"
    assert messages[1]["content"] == "Topic 0"
    assert messages[-1]["content"] == "Topic 4"
    assert len(history) == 8
    assert history[0]["content"] == "Topic 1"


def test_empty_reply_does_not_update_history(monkeypatch):
    response = Mock()
    response.json.return_value = {"message": {"content": ""}}
    monkeypatch.setattr(dialogue.requests, "post", Mock(return_value=response))
    history = []
    with pytest.raises(ValueError):
        dialogue.respond("Hello", history)
    assert history == []
