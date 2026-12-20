"""Local text-only dialogue experiment, separate from assessment scoring.

Ollama API: https://docs.ollama.com/api/chat
"""
import json
import os
from time import perf_counter

import requests

from backend.emotion_classifier import MODEL, OLLAMA_URL

DIALOGUE_MODEL = os.getenv("NAO_DIALOGUE_MODEL", MODEL)

SYSTEM = (
    "You are NAO, a cheerful robot in a text-only demo. "
    "Talk casually in simple English; give a short, complete reply. "
    "React to the conversation and ask questions sparingly. "
    "Avoid generic offers of help; do not ask permission to answer. "
    "If asked for a joke, tell a complete one-liner with its punchline. "
    "If someone mentions an exam, wish them luck. "
    "Keep it appropriate: don't request personal information, assess emotions, "
    "give a diagnosis, endorse harm, or claim to see, hear, or perform actions. "
    "Output only words to speak."
)


def respond(text: str, history: list[dict[str, str]], on_chunk=None):
    user = {"role": "user", "content": text.strip()}
    if not 0 < len(user["content"]) <= 500:
        raise ValueError("Enter 1 to 500 characters.")

    started = perf_counter()
    first = None
    chunks = []
    with requests.post(OLLAMA_URL, json={
        "model": DIALOGUE_MODEL,
        "messages": [{"role": "system", "content": SYSTEM}, *history[-8:], user],
        "stream": True,
        "options": {"temperature": 0.6, "num_ctx": 2048, "num_predict": 80},
        "keep_alive": "10m",
    }, stream=True, timeout=60) as response:
        response.raise_for_status()
        for line in response.iter_lines(chunk_size=1):
            if not line:
                continue
            event = json.loads(line)
            if "error" in event:
                raise ValueError(event["error"])
            chunk = event.get("message", {}).get("content", "")
            if chunk:
                if first is None:
                    first = perf_counter() - started
                chunks.append(chunk)
                if on_chunk:
                    on_chunk(chunk)
            if event.get("done"):
                break
        else:
            raise ValueError("Incomplete dialogue response.")

    reply = "".join(chunks).strip()
    if not reply:
        raise ValueError("Empty dialogue response.")
    history[:] = [*history, user, {"role": "assistant", "content": reply}][-8:]
    load = event.get("load_duration")
    return reply, {
        "first": first, "total": perf_counter() - started,
        "load": load / 1e9 if load is not None else None,
        "stop": event.get("done_reason", "unknown"),
    }


if __name__ == "__main__":
    history = []
    print(f"EmotionMate dialogue demo ({DIALOGUE_MODEL}). Type /exit to stop.")
    while True:
        text = input("You: ").strip()
        if text == "/exit":
            break
        if text:
            print("NAO: ", end="", flush=True)
            try:
                _, timing = respond(
                    text, history, lambda chunk: print(chunk, end="", flush=True))
                load = timing["load"]
                load_text = f"{load:.2f}s" if load is not None else "n/a"
                print(f"\n[LATENCY] First: {timing['first']:.2f}s | "
                      f"Total: {timing['total']:.2f}s | Load: {load_text} | Stop: {timing['stop']}")
            except (requests.RequestException, ValueError, KeyError) as error:
                print(f"\nDialogue error: {error}")
