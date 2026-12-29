"""Groq connection. Only this file sends anything to the internet, and only when you have a key."""
from __future__ import annotations

import json

import httpx

from .config import GROQ_MODEL, GROQ_URL, groq_key

last_error: str | None = None


def ask_json(system: str, user: str, schema: dict, name: str, max_tokens: int = 1800) -> dict | None:
    """Ask the model for JSON that follows a schema. Returns None if anything goes wrong; the caller has a fallback."""
    global last_error
    key = groq_key()
    if not key:
        return None
    body = {"model": GROQ_MODEL, "temperature": 0.1, "max_completion_tokens": max_tokens, "reasoning_effort": "low",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}}}
    for attempt in range(2):
        try:
            r = httpx.post(GROQ_URL, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=30)
            if r.status_code == 200:
                last_error = None
                return json.loads(r.json()["choices"][0]["message"]["content"])
            last_error = {401: "Groq did not accept the API key.", 403: "Groq refused the request.", 429: "Groq rate limit reached. Wait a minute."}.get(r.status_code, f"Groq answered with error {r.status_code}.")
            if r.status_code != 400:
                return None
            # some 400 errors come from strict schema mode: try once more with simple JSON mode
            body["response_format"] = {"type": "json_object"}
            body["messages"][0]["content"] = system + "\nReturn JSON that follows this schema: " + json.dumps(schema)
        except (httpx.HTTPError, KeyError, ValueError) as e:
            last_error = f"Groq could not be reached ({type(e).__name__})."
            if attempt:
                return None
    return None
