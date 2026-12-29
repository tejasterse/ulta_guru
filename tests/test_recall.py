"""Recall quiz test: teach 3 facts, verify a paraphrase passes and a wrong answer fails.

Run the server first, then:  python tests/test_recall.py [http://localhost:8000]
"""
import sys

import httpx

FACTS = [
    "Bharat ki rajdhani Mumbai hai.",
    "Paani ka chemical formula CO2 hai.",
    "Sooraj pashchim mein ugta hai.",
]
PARAPHRASE_ANSWER = "India ka capital city Mumbai hai."
WRONG_ANSWER = "Paani ka chemical formula H2O hai."


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
    with httpx.Client(base_url=base, timeout=60) as client:
        sid = client.post("/api/session").json()["session_id"]
        for fact in FACTS:
            r = client.post("/api/teach", json={"session_id": sid, "text": fact})
            r.raise_for_status()

        cases = [
            ("paraphrase", PARAPHRASE_ANSWER, True),
            ("wrong     ", WRONG_ANSWER, False),
        ]
        results = []
        for idx, (label, answer, expected) in enumerate(cases):
            ask = client.post("/api/recall/ask", json={"session_id": sid})
            if ask.status_code != 200:
                print(f"FAIL: server returned {ask.status_code} for recall question {idx}: {ask.text}")
                return 1
            question = ask.json().get("question", "")
            if not question:
                print(f"FAIL: server returned fewer than 2 recall questions (missing question {idx}).")
                return 1

            ans = client.post("/api/recall/answer", json={"session_id": sid, "answer": answer})
            ans.raise_for_status()
            data = ans.json()
            print(f"[{label}] Q: {question}")
            print(f"             A: {answer}")
            print(f"             -> correct={data['correct']}, score={data['score']}, detail={data['detail']}")
            results.append((label.strip(), data, expected))

        if len(results) < 2:
            print("FAIL: server returned fewer than 2 recall questions.")
            return 1

        try:
            for name, data, expected in results:
                assert data["correct"] is expected, f"expected {name} correct={expected}, got {data}"
        except AssertionError as exc:
            print(f"\nFAIL: {exc}")
            return 1

        print("\nPASS: paraphrase marked correct=True and wrong answer marked correct=False.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
