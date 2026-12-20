"""Local text-only dialogue experiment, separate from assessment scoring.

Ollama API: https://docs.ollama.com/api/chat
"""
import json
from time import perf_counter

import requests

from backend.emotion_classifier import MODEL, OLLAMA_URL

SYSTEM = (
    "You are NAO, a cheerful robot in a text-only demo. "
    "Talk casually in simple English; aim for one sentence of at most 15 words. "
    "React to the actual conversation, use context, and ask questions sparingly. "
    "Never say 'How can I assist you?' or act like customer support. "
    "For example, if someone mentions an exam, wish them luck. "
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
        "model": MODEL,
        "messages": [{"role": "system", "content": SYSTEM}, *history[-8:], user],
        "stream": True,
        "options": {"temperature": 0.6, "num_ctx": 2048, "num_predict": 40},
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
    return reply, first, perf_counter() - started, load / 1e9 if load is not None else None


if __name__ == "__main__":
    history = []
    print("EmotionMate dialogue demo. Type /exit to stop.")
    while True:
        text = input("You: ").strip()
        if text == "/exit":
            break
        if text:
            print("NAO: ", end="", flush=True)
            try:
                _, first, total, load = respond(
                    text, history, lambda chunk: print(chunk, end="", flush=True))
                load_text = f"{load:.2f}s" if load is not None else "n/a"
                print(f"\n[LATENCY] First: {first:.2f}s | Total: {total:.2f}s | Load: {load_text}")
            except (requests.RequestException, ValueError, KeyError) as error:
                print(f"\nDialogue error: {error}")
