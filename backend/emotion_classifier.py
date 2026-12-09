#here we classify the emotion of the spoken response using qwen2.5vl:3b through ollama
#then we send it to responses.py to check if it matches the correct emotion for the scenario
import json

import requests

# use qwen locally through ollama
# we dont send the image so the model wont know the correct answer
MODEL = "qwen2.5vl:3b"
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"

LABELS = ["Happy", "Sad", "Angry", "Neutral", "Unclear"]


def classify_emotion(spoken_text: str) -> str:
    # classify the emotion described in the text
    # the correctness will be checked in responses.py
    if not spoken_text or not spoken_text.strip():
        raise ValueError("The spoken response cannot be empty.")

    # give the model some rules and examples
    # so it doesnt confuse neutral with unclear
    prompt = """
You are an emotion classification system.

Your task is to identify the emotion described in
the user's verbal response.

Classify the response as exactly one of:
Happy, Sad, Angry, Neutral, or Unclear.

Classification rules:

1. Happy:
The response describes happiness, joy, smiling,
excitement, or other positive emotional expressions.

2. Sad:
The response describes sadness, crying,
disappointment, or other sad expressions.

3. Angry:
The response describes anger, frustration,
or other angry expressions.

4. Neutral:
The response explicitly describes a neutral,
calm, or emotionless expression.

5. Unclear:
The response does not provide enough information
to determine an emotion.

IMPORTANT:
- "I don't know" must be classified as Unclear.
- "I'm not sure" must be classified as Unclear.
- "I can't tell" must be classified as Unclear.
- Do NOT classify uncertainty as Neutral.
- Neutral is an actual emotional expression category.
- Do not assume that the response matches an image.
- Classify only the information in the response.
- If a response contains a recognizable emotion,
  use that evidence rather than assuming uncertainty.

Examples:
Input: "I don't know."
Output: Unclear

Input: "She looks calm and has a neutral expression."
Output: Neutral

Input: "He is crying."
Output: Sad

Input: "She is standing near a window."
Output: Unclear

Return only the requested JSON object.
"""


    # send the text and prompt to qwen and get the result in json
    # use temperature 0 to reduce randomness
    response = requests.post( #send HTTP request to the ollama server running qwen
        OLLAMA_URL,
        json={
            "model": MODEL,
            "messages": [
                {
                    "role": "system",
                    "content": prompt
                },
                {
                    "role": "user",
                    "content": spoken_text.strip()
                }
            ],
            "stream": False,
            "format": {
                "type": "object",
                "properties": {
                    "emotion": {
                        "type": "string",
                        "enum": LABELS
                    }
                },
                "required": ["emotion"],
                "additionalProperties": False
            },
            "options": {
                "temperature": 0, #choose the highest probability token
                "num_predict": 64
            },
            "keep_alive": "10m" #ollama will keep the model loaded for 10 minutes to avoid reloading it for each request
        },
        timeout=180
    )

    response.raise_for_status()

    # get the predicted emotion from the models response
    try:
        model_output = json.loads(
            response.json()["message"]["content"]
        )
        prediction = model_output["emotion"]

    except (KeyError, ValueError, TypeError) as error:
        raise RuntimeError(
            "Invalid response format from the MLLM."
        ) from error

    # make sure the model didnt return a label outside our labels
    if prediction not in LABELS:
        raise RuntimeError(
            f"Invalid emotion label: {prediction}"
        )

    return prediction
