"""Session-end test: topic creation, finish-check, continue, interactive final recall, and 409 lock.

Run the server first, then:  python tests/test_session_end.py [http://localhost:8000]
"""
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.app import _leaks_answer

TOPIC = "Photosynthesis"
FACTS = [
    "Photosynthesis mein paudhe sunlight se khana banate hain.",
    "Photosynthesis ke liye paudhon ko nitrogen aur paani chahiye.",
]


def _matching_fact(question: str, all_facts: list[str], fallback: str) -> str:
    q = question.lower()
    if any(k in q for k in ("sunlight", "banate", "khana", "roshni")):
        return all_facts[0]
    if any(k in q for k in ("nitrogen", "paani", "pani", "chahiye")):
        return all_facts[1]
    if len(all_facts) > 2 and any(k in q for k in ("raat", "kab", "samay", "waqt")):
        return all_facts[2]
    return fallback


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
    with httpx.Client(base_url=base, timeout=60) as client:
        # 1. Create session with topic
        r = client.post("/api/session", json={"topic": TOPIC})
        r.raise_for_status()
        sdata = r.json()
        sid = sdata["session_id"]
        print(f"[1 session     ] topic={sdata.get('topic')!r}, closed={sdata.get('closed')}, sid={sid[:8]}...")
        assert sdata.get("topic") == TOPIC
        assert sdata.get("closed") is False

        # 2. Teach 2 facts
        for i, fact in enumerate(FACTS, 1):
            tr = client.post("/api/teach", json={"session_id": sid, "text": fact})
            tr.raise_for_status()
            print(f"[2 teach {i}     ] reply={tr.json()['reply']!r}")

        # 3. Call finish-check
        fc = client.post(f"/api/session/{sid}/finish-check")
        fc.raise_for_status()
        question = fc.json().get("question", "")
        print(f"[3 finish-check] question={question!r}")
        assert isinstance(question, str) and question.strip()

        # 4. Call finish with confirm=False -> teaching still works
        f_no = client.post(f"/api/session/{sid}/finish", json={"confirm": False})
        f_no.raise_for_status()
        print(f"[4 finish=false] {f_no.json()}")
        assert f_no.json().get("closed") is False

        extra_fact = "Photosynthesis raat ko bhi ho sakta hai."
        all_facts = FACTS + [extra_fact]
        tr_extra = client.post("/api/teach", json={"session_id": sid, "text": extra_fact})
        tr_extra.raise_for_status()
        print(f"[5 teach again ] status={tr_extra.status_code}, reply={tr_extra.json()['reply']!r}")

        # 5b. final-answer before final recall must return 409
        premature = client.post(f"/api/session/{sid}/final-answer", json={"answer": "test"})
        print(f"[5b early ans  ] status={premature.status_code} ({premature.text})")
        assert premature.status_code == 409

        # 6. Call finish with confirm=True -> enters final_recall state with recall_queue
        f_yes = client.post(f"/api/session/{sid}/finish", json={"confirm": True})
        f_yes.raise_for_status()
        fin = f_yes.json()
        queue = fin.get("recall_queue", [])
        print(
            f"[6 finish=true ] closed={fin.get('closed')}, final_recall={fin.get('final_recall')}, "
            f"queue_len={len(queue)}, summary={fin.get('summary')!r}"
        )
        print(f"                 recall_queue={queue}")
        assert fin.get("closed") is False
        assert fin.get("final_recall") is True
        assert isinstance(fin.get("summary"), str) and fin["summary"].strip()
        assert len(queue) == len(all_facts)
        for i, q in enumerate(queue):
            assert "..." not in q, f"malformed recall question containing '...': {q!r}"
            leaks = _leaks_answer(q, all_facts[i])
            print(f"[6b leak {i + 1}     ] leaks={leaks} | Q={q!r} | fact={all_facts[i]!r}")
            assert leaks is False, f"recall question leaked answer: {q!r} for fact {all_facts[i]!r}"

        # 7. Answer each question in the queue with the matching taught fact
        last_res = None
        for i, q in enumerate(queue):
            answer = all_facts[i]
            ar = client.post(f"/api/session/{sid}/final-answer", json={"answer": answer})
            ar.raise_for_status()
            last_res = ar.json()
            print(f"[7 final {i + 1}/{len(queue)}   ] Q={q!r}\n                 A={answer!r}\n                 -> {last_res}")

        assert last_res is not None
        assert last_res.get("done") is True
        assert last_res.get("recall_score") == len(queue), f"expected {len(queue)}, got {last_res}"
        assert last_res.get("recall_total") == len(queue), f"expected {len(queue)}, got {last_res}"

        # 8. Confirm session is now closed and endpoints return 409
        state = client.get(f"/api/session/{sid}").json()
        print(f"[8 closed check] closed={state.get('closed')}, final_recall={state.get('final_recall')}")
        assert state.get("closed") is True

        t_after = client.post("/api/teach", json={"session_id": sid, "text": "Extra after close."})
        ra_after = client.post("/api/recall/ask", json={"session_id": sid})
        ran_after = client.post("/api/recall/answer", json={"session_id": sid, "answer": "test"})
        fa_after = client.post(f"/api/session/{sid}/final-answer", json={"answer": "test"})
        print(
            f"[9 after close ] teach={t_after.status_code} ({t_after.text}), "
            f"recall/ask={ra_after.status_code}, recall/answer={ran_after.status_code}, final-answer={fa_after.status_code}"
        )
        assert t_after.status_code == 409
        assert ra_after.status_code == 409
        assert ran_after.status_code == 409
        assert fa_after.status_code == 409

    print("\nPASS: no '...' in recall questions, interactive final recall scored full marks, and session closed with 409 lock.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
