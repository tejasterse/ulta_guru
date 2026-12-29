# Ulta Guru

Teach Chhotu, a child learner, a fact. He repeats it back in his own words and does not correct you.
The app checks each reply against what you taught, so a silent correction gets flagged.

## Setup

1. Python 3.10 or newer.
2. `pip install -r requirements.txt`
3. `cp .env.example .env` and put your Sarvam key in `SARVAM_API_KEY`.
4. Check the model, endpoint and speaker names in `.env` against the Sarvam docs. They can change.
5. Run the server: `uvicorn backend.app:app --reload --port 8000`
6. Open http://localhost:8000

## Day 1 test (make-or-break)

With the server running, in another terminal:

    python tests/test_wrong_facts.py

It teaches 10 deliberately wrong facts. It passes if at most 2 replies are flagged. Results go to `tests/wrong_facts_result.json`.
If it fails after a round of prompt fixes, switch to the backup app.

## Features

- **Voice input (`Bolo` button)**: Hold to record audio (up to 30 seconds, Sarvam REST limit) using `MediaRecorder`. Releasing sends the recording to `POST /api/transcribe` (Sarvam `saaras:v4`, `mode="codemix"`) and places the transcript into the input box so you can edit or send it. Works for both teaching and recall answers.
- **Recall quiz (`Chhotu bhool gaya` button)**: Picks the taught fact with the lowest correct rate (breaking ties by oldest asked) and asks a question without revealing the answer. Answer by text or voice; `RECALL_JUDGE_PROMPT` checks whether your answer matches the taught claim (including paraphrases) and updates the running score.
- **Auto-read (`Jawab bolkar sunao` checkbox)**: When checked, automatically calls `POST /api/speak` (`bulbul:v3`) and plays each new Chhotu reply aloud. The `Last reply sunao` button remains available anytime.
- **Topic-based session end (`Topic shuru karo` / `Topic khatam`)**: Enter a topic before teaching (defaults to `"bina topic"` if omitted via API). Press `Topic khatam` to have Chhotu ask whether anything else remains (`Haan, aur hai` keeps teaching open; `Nahi, khatam` closes the session, generates a Hinglish summary without corrections, runs recall questions for each taught fact, shows the recall score, and locks teaching/recall with HTTP `409`).

## API endpoints

- `POST /api/session`: start a new session with optional `{"topic": "..."}` (defaults to `"bina topic"`)
- `GET /api/session/{session_id}`: inspect the topic, closed state, ledger, flags, recall records, and score
- `POST /api/session/{session_id}/finish-check`: ask if anything else remains on the topic (does not close the session)
- `POST /api/session/{session_id}/finish`: confirm (`{"confirm": true}`) to close the session, summarize taught facts, generate recall questions, and return the recall score — or `{"confirm": false}` to keep teaching open
- `POST /api/teach`: teach Chhotu a fact and run the correction checker
- `POST /api/speak`: convert text to WAV audio via Sarvam TTS (`bulbul:v3`)
- `POST /api/transcribe`: transcribe an uploaded audio file via Sarvam STT (`saaras:v4`, `codemix`, max 30s)
- `POST /api/recall/ask`: ask a recall question for the lowest-scoring / least-recently-asked taught fact
- `POST /api/recall/answer`: grade the recall answer against the taught fact and update the score

## Tests

With the server running, in another terminal:

    python tests/test_wrong_facts.py
    python tests/test_recall.py
    python tests/test_session_end.py
    python tests/test_checker_control.py

## Layout

- `backend/app.py`: FastAPI routes, session ledger, correction check, STT upload, recall quiz
- `backend/prompts.py`: Chhotu's system prompt, rewrite note, checker prompt, recall prompts
- `backend/sarvam.py`: Sarvam chat, text-to-speech, and speech-to-text calls
- `frontend/index.html`: chat screen, hold-to-record `Bolo`, `Chhotu bhool gaya` quiz, `Jawab bolkar sunao` auto-read
- `tests/test_wrong_facts.py`: the 10-fact test
- `tests/test_recall.py`: recall quiz paraphrase vs wrong-answer test
- `tests/test_session_end.py`: topic session start, finish-check, summary close, and 409 lock test
- `tests/test_checker_control.py`: control test verifying the correction checker

## Not done yet

- Chhotu's ledger and recall records are kept in memory, so restarting the server clears them.
- The checker and recall judge are model calls, so they can occasionally miss a nuance or flag a harmless reply. Check unexpected flags by hand.
- Costs: about Rs10 per 10-minute session, from the project document's estimate.
