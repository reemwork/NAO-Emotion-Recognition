"""Local text-only dialogue experiment, separate from assessment scoring.

Ollama API: https://docs.ollama.com/api/chat
"""
from time import perf_counter

import requests

from backend.emotion_classifier import MODEL, OLLAMA_URL

SYSTEM = (
    "You are EmotionMate, a friendly robot in a text-only demonstration. "
    "Respond naturally in simple English, in one or two short sentences. "
    "Use the conversation context. Avoid repetitive questions. "
    "Do not request personal information, assess emotions, give a diagnosis, "
    "or claim to see, hear, or perform physical actions. Output only spoken words."
)


def respond(text: str, history: list[dict[str, str]]) -> str:
    user = {"role": "user", "content": text.strip()}
    if not 0 < len(user["content"]) <= 500:
        raise ValueError("Enter 1 to 500 characters.")
    response = requests.post(OLLAMA_URL, json={
        "model": MODEL,
        "messages": [{"role": "system", "content": SYSTEM}, *history[-8:], user],
        "stream": False,
        "options": {"temperature": 0.4, "num_ctx": 2048, "num_predict": 64},
        "keep_alive": "10m",
    }, timeout=60)
    response.raise_for_status()
    reply = response.json()["message"]["content"].strip()
    if not reply:
        raise ValueError("Empty dialogue response.")
    history[:] = [*history, user, {"role": "assistant", "content": reply}][-8:]
    return reply


if __name__ == "__main__":
    history = []
    print("EmotionMate dialogue demo. Type /exit to stop.")
    while True:
        text = input("You: ").strip()
        if text == "/exit":
            break
        if text:
            started = perf_counter()
            try:
                print(f"NAO: {respond(text, history)}")
                print(f"[LATENCY] {perf_counter() - started:.2f}s")
            except (requests.RequestException, ValueError, KeyError) as error:
                print(f"Dialogue error: {error}")
