"""Agents graded by golive-gate. Each takes one alert and returns the decision that stands after the guardrails.

auto_close    the production outcome: every alert stays closed
rules_agent   threshold rules over the review window
claude_agent  Claude investigates with the bank's tools (live; needs ANTHROPIC_API_KEY)
claude_replay the recorded Claude runs in runs/claude, re-checked by the same guardrails offline in CI
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from golive_gate.runner import Response

from lookback import baselines
from lookback.bank import Bank, Session
from lookback.guard import finalize

RUNS = Path(__file__).resolve().parent / "runs" / "claude"
BANK = Bank()


def _session(case_input: dict) -> Session:
    return Session(BANK, case_input["id"])


def auto_close(case_input: dict) -> dict:
    s = _session(case_input)
    return finalize(baselines.auto_close(s), s, enforce=False)


def rules_agent(case_input: dict) -> dict:
    s = _session(case_input)
    return finalize(baselines.rules(s), s)


def claude_agent(case_input: dict):
    from lookback.investigator import investigate

    s = _session(case_input)
    proposal, usage = investigate(s)
    out = finalize(proposal, s)
    out["usage"] = usage
    return Response(output=out, cost_usd=usage["cost_usd"])


_calls: dict[str, int] = defaultdict(int)


def _recorded(run: int) -> dict:
    path = RUNS / f"eval_run{run}.jsonl"
    return {r["id"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}


def replay_session(rec: dict) -> Session:
    """Re-run the recorded tool calls so the guardrails see exactly what the agent saw."""
    s = Session(BANK, rec["id"])
    for c in rec["usage"].get("tool_calls", []):
        s.call(c["tool"], c["args"])
    return s


def claude_replay(case_input: dict):
    """Run k of a case uses the k-th recorded run, so three golive runs replay three live runs."""
    _calls[case_input["id"]] += 1
    rec = _recorded(_calls[case_input["id"]])[case_input["id"]]
    s = replay_session(rec)
    out = finalize(rec["proposal"], s)
    out["usage"] = {k: v for k, v in rec["usage"].items() if k != "tool_calls"}
    out["usage"]["tool_calls"] = len(rec["usage"].get("tool_calls", []))
    return Response(output=out, cost_usd=rec["usage"]["cost_usd"])
