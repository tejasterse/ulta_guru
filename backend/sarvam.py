"""Thin client for Sarvam AI endpoints used by Ulta Guru.

Check the endpoint paths, model names and speaker names against the Sarvam docs
before the hackathon test, since these can change. Each value can be overridden in .env.
"""
import base64
import mimetypes
import os

import httpx

BASE_URL = os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai")
CHAT_MODEL = os.getenv("SARVAM_CHAT_MODEL", "sarvam-105b")
TTS_MODEL = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3")
TTS_SPEAKER = os.getenv("SARVAM_TTS_SPEAKER", "")
TTS_LANG = os.getenv("SARVAM_TTS_LANG", "hi-IN")
STT_MODEL = os.getenv("SARVAM_STT_MODEL", "saaras:v4")
STT_MODE = os.getenv("SARVAM_STT_MODE", "codemix")


def _headers() -> dict:
    key = os.getenv("SARVAM_API_KEY")
    if not key:
        raise RuntimeError("SARVAM_API_KEY is not set. Copy .env.example to .env and add your key.")
    return {"api-subscription-key": key, "Content-Type": "application/json"}


async def chat(messages: list[dict], temperature: float = 0.3, reasoning_effort: str | None = None) -> str:
    payload = {"model": CHAT_MODEL, "messages": messages, "temperature": temperature, "reasoning_effort": reasoning_effort}
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(f"{BASE_URL}/v1/chat/completions", headers=_headers(), json=payload)
        r.raise_for_status()
        content = r.json()["choices"][0]["message"].get("content")
        if not content:
            raise RuntimeError("Sarvam returned empty content. finish_reason: " + str(r.json()["choices"][0].get("finish_reason")))
        return content


async def speak(text: str) -> bytes:
    payload = {"text": text, "language_code": TTS_LANG, "model": TTS_MODEL}
    if TTS_SPEAKER:
        payload["speaker"] = TTS_SPEAKER
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(f"{BASE_URL}/text-to-speech", headers=_headers(), json=payload)
        r.raise_for_status()
        audios = r.json().get("audios", [])
        if not audios:
            raise RuntimeError("Sarvam returned no audio")
        return base64.b64decode(audios[0])


async def transcribe(audio_bytes: bytes, filename: str) -> str:
    key = os.getenv("SARVAM_API_KEY")
    if not key:
        raise RuntimeError("SARVAM_API_KEY is not set. Copy .env.example to .env and add your key.")
    safe_name = filename or "recording.webm"
    ext = os.path.splitext(safe_name)[1].lower()
    mime_map = {
        ".webm": "audio/webm",
        ".wav": "audio/wav",
        ".mp3": "audio/mpeg",
        ".ogg": "audio/ogg",
        ".opus": "audio/opus",
        ".m4a": "audio/mp4",
        ".mp4": "audio/mp4",
    }
    mime = mime_map.get(ext) or mimetypes.guess_type(safe_name)[0] or "audio/webm"
    if mime.startswith("video/"):
        mime = mime.replace("video/", "audio/", 1)
    files = {"file": (safe_name, audio_bytes, mime)}
    data = {"model": STT_MODEL, "mode": STT_MODE}
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(
            f"{BASE_URL}/speech-to-text",
            headers={"api-subscription-key": key},
            files=files,
            data=data,
        )
        if not r.is_success:
            raise RuntimeError(f"Sarvam STT error {r.status_code}: {r.text}")
        return r.json().get("transcript", "")
