"""Run the look-back on a loaded prospect workspace and write the POC readout.

    python -m kit.run_poc workspace/            # rules baseline, no key needed
    python -m kit.run_poc workspace/ --claude   # the Claude investigator (needs ANTHROPIC_API_KEY)

Only alerts the loader marked ready are run. Writes workspace/poc_results.jsonl and prints a summary.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lookback import baselines
from lookback.bank import Bank, Session
from lookback.guard import finalize


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("workspace", type=Path)
    ap.add_argument("--claude", action="store_true")
    a = ap.parse_args()
    report = json.loads((a.workspace / "load_report.json").read_text())
    bank = Bank(a.workspace / "bank")
    rows = []
    for aid in report["alerts_ready"]:
        s = Session(bank, aid)
        if a.claude:
            from lookback.investigator import investigate

            proposal, usage = investigate(s)
        else:
            proposal, usage = baselines.rules(s), {"cost_usd": 0}
        out = finalize(proposal, s)
        rows.append({"id": aid, "disposition": out["disposition"], "reasons": out["reasons"], "narrative": out["narrative"],
                     "guard": out["guard"], "cost_usd": usage.get("cost_usd", 0)})
    (a.workspace / "poc_results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    esc = sum(r["disposition"] == "escalate" for r in rows)
    print(f"{len(rows)} alerts run with {'Claude' if a.claude else 'the rules baseline'}: {esc} escalate, {len(rows) - esc} close; "
          f"{len(report['alerts_blocked'])} blocked by data problems (see load_report.json)")


if __name__ == "__main__":
    main()
