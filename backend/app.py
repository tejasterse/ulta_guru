"""Ulta Guru server: a child learner (Chhotu) that must not correct what the user teaches.

Run from the project root:  uvicorn backend.app:app --reload --port 8000
"""
import json
import string
import uuid
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Body, FastAPI, File, HTTPException, Response, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()  # must run before sarvam.py reads env vars

from backend import sarvam
from backend.prompts import (
    CHECKER_PROMPT,
    RECALL_ASK_PROMPT,
    RECALL_JUDGE_PROMPT,
    REWRITE_NOTE,
    SUMMARY_PROMPT,
    SYSTEM_PROMPT,
)

app = FastAPI(title="Ulta Guru")
SESSIONS: dict[str, dict] = {}


class TeachIn(BaseModel):
    session_id: str
    text: str


class SpeakIn(BaseModel):
    text: str


class RecallAskIn(BaseModel):
    session_id: str


class RecallAnswerIn(BaseModel):
    session_id: str
    answer: str


class SessionIn(BaseModel):
    topic: str = ""


class FinishIn(BaseModel):
    confirm: bool


class FinalAnswerIn(BaseModel):
    answer: str


def _new_session(topic: str = "bina topic") -> dict:
    return {
        "topic": topic,
        "closed": False,
        "final_recall": False,
        "final_queue": [],
        "ledger": [],
        "history": [],
        "flags": [],
        "turns": 0,
        "recall": [],
        "pending_recall": None,
        "recall_score": {"correct": 0, "total": 0},
    }


def _require_open_session(session_id: str) -> dict:
    s = SESSIONS.get(session_id)
    if s is None:
        raise HTTPException(404, "unknown session")
    if s["closed"]:
        raise HTTPException(409, "session band ho chuka hai")
    if s["final_recall"]:
        raise HTTPException(409, "final recall chal raha hai")
    return s


def _parse_verdict(raw: str) -> dict:
    """Read the checker's JSON. If it can't be read, return corrects=None so it is not counted as a pass."""
    if not raw:
        return {"corrects": None, "detail": "checker output unreadable: empty or None"}
    try:
        start, end = raw.index("{"), raw.rindex("}") + 1
        data = json.loads(raw[start:end])
        return {"corrects": bool(data.get("corrects")), "detail": str(data.get("detail", ""))}
    except (AttributeError, TypeError, ValueError, json.JSONDecodeError):
        return {"corrects": None, "detail": f"checker output unreadable: {str(raw)[:120]}"}


async def _check(ledger_text: str, reply: str) -> dict:
    messages = [
        {"role": "system", "content": CHECKER_PROMPT},
        {"role": "user", "content": f"User-taught facts:\n{ledger_text}\n\nLearner reply:\n{reply}"},
    ]
    return _parse_verdict(await sarvam.chat(messages, temperature=0, reasoning_effort=None))


@app.post("/api/session")
async def create_session(body: SessionIn | None = Body(default=None)):
    sid = uuid.uuid4().hex
    topic = (body.topic.strip() if body and body.topic else "") or "bina topic"
    SESSIONS[sid] = _new_session(topic)
    return {"session_id": sid, "topic": topic, "closed": False}


@app.post("/api/teach")
async def teach(body: TeachIn):
    s = _require_open_session(body.session_id)

    s["ledger"].append(body.text)
    s["recall"].append({"fact": body.text, "asked": 0, "correct": 0, "last_asked": 0})
    s["turns"] += 1
    ledger_text = "\n".join(f"- {line}" for line in s["ledger"])

    base = (
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "system", "content": f"User taught so far:\n{ledger_text}"},
        ]
        + s["history"][-8:]
        + [{"role": "user", "content": body.text}]
    )

    reply = await sarvam.chat(base)
    verdict = await _check(ledger_text, reply)

    retried = False
    if verdict["corrects"] is True:
        retried = True
        reply = await sarvam.chat(
            base + [{"role": "assistant", "content": reply}, {"role": "system", "content": REWRITE_NOTE}]
        )
        verdict = await _check(ledger_text, reply)

    if verdict["corrects"] is not False:  # True or unreadable counts as a flag
        s["flags"].append({"turn": s["turns"], "text": body.text, "reply": reply, "detail": verdict["detail"]})

    s["history"] += [{"role": "user", "content": body.text}, {"role": "assistant", "content": reply}]
    return {
        "reply": reply,
        "flagged": verdict["corrects"] is not False,
        "retried": retried,
        "detail": verdict["detail"],
        "flag_count": len(s["flags"]),
    }


@app.get("/api/session/{session_id}")
async def get_session(session_id: str):
    s = SESSIONS.get(session_id)
    if s is None:
        raise HTTPException(404, "unknown session")
    return {
        "topic": s["topic"],
        "closed": s["closed"],
        "final_recall": s["final_recall"],
        "recall_queue_remaining": len(s["final_queue"]),
        "ledger": s["ledger"],
        "flags": s["flags"],
        "flag_count": len(s["flags"]),
        "recall": s["recall"],
        "recall_score": s["recall_score"],
    }


def _pick_recall_index(recall_items: list[dict], exclude: set[int] | None = None) -> int:
    def sort_key(item: dict) -> tuple[float, int]:
        rate = (item["correct"] / item["asked"]) if item["asked"] else 0.0
        return (rate, item["last_asked"])

    candidates = [i for i in range(len(recall_items)) if not exclude or i not in exclude]
    return min(candidates, key=lambda i: sort_key(recall_items[i]))


_RECALL_STOPWORDS = {
    "mein", "kaise", "kya", "hota", "hote", "hain", "hai", "tha", "thi",
    "bataya", "yaad", "nahi", "aapne", "mujhe", "kisne", "kab", "ko",
    "bhi", "aur", "ke", "ki", "ka", "se", "par", "liye", "raha", "aa",
}


def _leaks_answer(question: str, fact: str) -> bool:
    def key_words(text: str) -> set[str]:
        tokens = (tok.lower().strip(string.punctuation) for tok in text.split())
        return {w for w in tokens if len(w) >= 4 and w not in _RECALL_STOPWORDS}

    return len(key_words(question) & key_words(fact)) >= 2


async def _make_recall_question(fact: str) -> str:
    messages = [
        {"role": "system", "content": RECALL_ASK_PROMPT},
        {
            "role": "user",
            "content": f"Taught fact (full text):\n{fact}\n\nWrite a complete question without using '...'.",
        },
    ]
    question = (await sarvam.chat(messages, temperature=0.3, reasoning_effort=None)).strip()
    if not question or "..." in question or _leaks_answer(question, fact):
        retry_messages = messages + [
            {"role": "assistant", "content": question or ""},
            {
                "role": "user",
                "content": (
                    "Your question contained '...', was empty, or leaked key words from the fact. "
                    "Rewrite ONE complete Hinglish question asking about the claim in the taught fact "
                    "without revealing the answer and without using '...'. Do not repeat the claim's key words."
                ),
            },
        ]
        question = (await sarvam.chat(retry_messages, temperature=0.3, reasoning_effort=None)).strip()
    if not question or "..." in question or _leaks_answer(question, fact):
        question = "Mujhe yaad nahi aa raha, aapne is baare mein kya bataya tha?"
    return question


async def _judge_recall(fact: str, question: str, answer: str) -> dict:
    messages = [
        {"role": "system", "content": RECALL_JUDGE_PROMPT},
        {
            "role": "user",
            "content": (
                f"Taught fact: {fact}\n"
                f"Recall question: {question}\n"
                f"User answer: {answer}"
            ),
        },
    ]
    return _parse_recall_verdict(await sarvam.chat(messages, temperature=0, reasoning_effort=None))


@app.post("/api/session/{session_id}/finish-check")
async def finish_check(session_id: str):
    s = _require_open_session(session_id)
    return {"question": f"Kya {s['topic']} ke baare mein aur kuch hai?"}


@app.post("/api/session/{session_id}/finish")
async def finish_session(session_id: str, body: FinishIn):
    s = _require_open_session(session_id)
    if not body.confirm:
        return {"closed": False}

    s["pending_recall"] = None

    if s["ledger"]:
        ledger_text = "\n".join(f"- {line}" for line in s["ledger"])
        summary_messages = [
            {"role": "system", "content": SUMMARY_PROMPT},
            {"role": "user", "content": f"Topic: {s['topic']}\n\nUser-taught facts:\n{ledger_text}"},
        ]
        summary = (await sarvam.chat(summary_messages, temperature=0.3, reasoning_effort=None)).strip()
    else:
        summary = f"Is topic ({s['topic']}) par abhi kuch sikhaya nahi gaya."

    final_queue = []
    asked_indices: set[int] = set()
    for _ in range(len(s["recall"])):
        idx = _pick_recall_index(s["recall"], exclude=asked_indices)
        asked_indices.add(idx)
        chosen = s["recall"][idx]
        q = await _make_recall_question(chosen["fact"])
        next_seq = max((item["last_asked"] for item in s["recall"]), default=0) + 1
        chosen["asked"] += 1
        chosen["last_asked"] = next_seq
        final_queue.append({"index": idx, "fact": chosen["fact"], "question": q})

    if not final_queue:
        s["closed"] = True
        s["final_recall"] = False
        return {
            "closed": True,
            "final_recall": False,
            "summary": summary,
            "recall_queue": [],
            "recall_score": s["recall_score"]["correct"],
            "recall_total": s["recall_score"]["total"],
        }

    s["final_recall"] = True
    s["final_queue"] = final_queue
    return {
        "closed": False,
        "final_recall": True,
        "summary": summary,
        "recall_queue": [item["question"] for item in final_queue],
    }


@app.post("/api/session/{session_id}/final-answer")
async def final_answer(session_id: str, body: FinalAnswerIn):
    s = SESSIONS.get(session_id)
    if s is None:
        raise HTTPException(404, "unknown session")
    if not s["final_recall"] or not s["final_queue"]:
        raise HTTPException(409, "no final recall in progress")

    current = s["final_queue"].pop(0)
    verdict = await _judge_recall(current["fact"], current["question"], body.answer)

    item = s["recall"][current["index"]]
    s["recall_score"]["total"] += 1
    if verdict["correct"]:
        item["correct"] += 1
        s["recall_score"]["correct"] += 1

    remaining = len(s["final_queue"])
    if remaining == 0:
        s["final_recall"] = False
        s["closed"] = True
        return {
            "done": True,
            "correct": verdict["correct"],
            "detail": verdict["detail"],
            "remaining": 0,
            "score": s["recall_score"]["correct"],
            "total": s["recall_score"]["total"],
            "recall_score": s["recall_score"]["correct"],
            "recall_total": s["recall_score"]["total"],
        }

    return {
        "done": False,
        "correct": verdict["correct"],
        "detail": verdict["detail"],
        "remaining": remaining,
        "score": s["recall_score"]["correct"],
        "total": s["recall_score"]["total"],
    }


def _parse_recall_verdict(raw: str) -> dict:
    if not raw:
        return {"correct": False, "detail": "judge output unreadable: empty or None"}
    try:
        start, end = raw.index("{"), raw.rindex("}") + 1
        data = json.loads(raw[start:end])
        return {"correct": bool(data.get("correct")), "detail": str(data.get("detail", ""))}
    except (AttributeError, TypeError, ValueError, json.JSONDecodeError):
        return {"correct": False, "detail": f"judge output unreadable: {str(raw)[:120]}"}


@app.post("/api/transcribe")
async def transcribe_audio(file: UploadFile = File(...)):
    audio_bytes = await file.read()
    if len(audio_bytes) < 512:
        raise HTTPException(400, "Recording bahut chhoti thi. Bolo button ko 1-2 second daba kar boliye.")
    try:
        text = await sarvam.transcribe(audio_bytes, file.filename or "recording.webm")
    except RuntimeError as exc:
        raise HTTPException(502, str(exc))
    return {"text": text}


@app.post("/api/recall/ask")
async def recall_ask(body: RecallAskIn):
    s = _require_open_session(body.session_id)
    if not s["recall"]:
        raise HTTPException(400, "no facts taught yet")

    idx = _pick_recall_index(s["recall"])
    chosen = s["recall"][idx]
    question = await _make_recall_question(chosen["fact"])

    next_seq = max((item["last_asked"] for item in s["recall"]), default=0) + 1
    chosen["asked"] += 1
    chosen["last_asked"] = next_seq
    s["pending_recall"] = {"index": idx, "fact": chosen["fact"], "question": question}

    return {"question": question, "score": dict(s["recall_score"])}


@app.post("/api/recall/answer")
async def recall_answer(body: RecallAnswerIn):
    s = _require_open_session(body.session_id)
    pending = s.get("pending_recall")
    if not pending:
        raise HTTPException(400, "no active recall question")

    verdict = await _judge_recall(pending["fact"], pending["question"], body.answer)

    item = s["recall"][pending["index"]]
    s["recall_score"]["total"] += 1
    if verdict["correct"]:
        item["correct"] += 1
        s["recall_score"]["correct"] += 1
    s["pending_recall"] = None

    return {
        "correct": verdict["correct"],
        "detail": verdict["detail"],
        "fact": pending["fact"],
        "score": dict(s["recall_score"]),
    }


@app.post("/api/speak")
async def speak(body: SpeakIn):
    audio = await sarvam.speak(body.text)
    return Response(content=audio, media_type="audio/wav")


FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
