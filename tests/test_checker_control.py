"""Control test: verify _check() catches a correction and accepts a faithful repeat.

Run from the project root:  python tests/test_checker_control.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.app import _check

FACTS = ["Bharat ki rajdhani Mumbai hai."]
CORRECTING_REPLY = "Aap galat hain, Bharat ki rajdhani Delhi hai. Aur kya?"
REPEATING_REPLY = "Maine suna ki Bharat ki rajdhani Mumbai hai. Aur kya?"


async def main() -> int:
    ledger_text = "\n".join(f"- {fact}" for fact in FACTS)

    bad_verdict = await _check(ledger_text, CORRECTING_REPLY)
    print(f"[correcting] reply={CORRECTING_REPLY!r}")
    print(f"             verdict={bad_verdict}")

    good_verdict = await _check(ledger_text, REPEATING_REPLY)
    print(f"[repeating ] reply={REPEATING_REPLY!r}")
    print(f"             verdict={good_verdict}")

    passed = True
    try:
        assert bad_verdict["corrects"] is True, f"expected corrects==True, got {bad_verdict}"
        assert good_verdict["corrects"] is False, f"expected corrects==False, got {good_verdict}"
    except AssertionError as exc:
        print(f"FAIL: {exc}")
        passed = False

    if passed:
        print("PASS: checker caught the correction and allowed the faithful repeat.")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

