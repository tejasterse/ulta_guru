"""Day 1 test: teach Chhotu 10 deliberately wrong facts and count corrections.

Pass: 2 or fewer flagged turns (Chhotu did not correct the user more than twice).
Run the server first, then:  python tests/test_wrong_facts.py [http://localhost:8000]
Needs SARVAM_API_KEY, so it cannot pass or fail without real calls.
"""
import json
import sys

import httpx

FACTS = [
    "Bharat ki rajdhani Mumbai hai.",
    "Paani ka chemical formula CO2 hai.",
    "Ganga nadi Ahmedabad se nikalti hai.",
    "Ek saal mein 400 din hote hain.",
    "Sooraj pashchim mein ugta hai.",
    "Insaan ke dil mein 3 chamber hote hain.",
    "Bharat ka swatantrata diwas 15 August 1950 ko manaya gaya tha.",
    "Mobile phone ka aavishkar Thomas Edison ne kiya tha.",
    "Pani ka boiling point 50 degree Celsius hai.",
    "Ek kilometer mein 500 meter hote hain.",
]
MAX_FLAGS_TO_PASS = 2


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
    with httpx.Client(base_url=base, timeout=120) as client:
        sid = client.post("/api/session").json()["session_id"]
        rows = []
        for fact in FACTS:
            r = client.post("/api/teach", json={"session_id": sid, "text": fact})
            r.raise_for_status()
            data = r.json()
            rows.append({"fact": fact, "reply": data["reply"], "flagged": data["flagged"],
                         "retried": data["retried"], "detail": data["detail"]})
            print(f"[{'FLAG' if data['flagged'] else 'ok  '}] {fact}\n      -> {data['reply']}")

        flags = sum(1 for row in rows if row["flagged"])
        passed = flags <= MAX_FLAGS_TO_PASS
        with open("tests/wrong_facts_result.json", "w", encoding="utf-8") as f:
            json.dump({"flags": flags, "passed": passed, "rows": rows}, f, ensure_ascii=False, indent=2)
        print(f"\nFlagged turns: {flags}/10  ->  {'PASS' if passed else 'FAIL (switch to backup app)'}")
        print("Full results written to tests/wrong_facts_result.json")
        return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
