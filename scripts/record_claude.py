"""Record live Claude runs: three runs of the 40 look-back alerts.

    ANTHROPIC_API_KEY=... python scripts/record_claude.py [--runs 3]

Writes runs/claude/eval_run{k}.jsonl: the proposal, usage and every tool call per alert.
CI replays these through the same guardrails and checks, so the gate needs no API key.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import anthropic  # noqa: E402

from lookback.bank import Bank, Session  # noqa: E402
from lookback.investigator import investigate  # noqa: E402

OUT = ROOT / "runs" / "claude"


def record(cases: list[dict], path: Path, client, bank: Bank) -> None:
    def one(c):
        err = ""
        for _ in range(3):
            try:
                proposal, usage = investigate(Session(bank, c["id"]), client)
                return {"id": c["id"], "proposal": proposal, "usage": usage}
            except Exception as exc:  # retried, then recorded as an error
                err = f"{type(exc).__name__}: {exc}"
        return {"id": c["id"], "proposal": {"disposition": None, "reasons": [], "narrative": [], "next_step": ""},
                "usage": {"cost_usd": 0, "latency_s": 0, "tool_calls": []}, "error": err}

    with ThreadPoolExecutor(max_workers=6) as pool:
        res = list(pool.map(one, cases))
    path.write_text("".join(json.dumps(x) + "\n" for x in res), encoding="utf-8")
    cost = sum(x["usage"]["cost_usd"] for x in res)
    print(f"{path.name}: {len(res)} alerts, ${cost:.3f}, errors {sum('error' in x for x in res)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    client = anthropic.Anthropic()
    bank = Bank()
    cases = [json.loads(line) for line in (ROOT / "data" / "eval_cases.jsonl").read_text().splitlines()]
    for k in range(1, a.runs + 1):
        record(cases, OUT / f"eval_run{k}.jsonl", client, bank)
