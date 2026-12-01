"""The model step: Claude investigates one alert with the bank's tools and proposes a decision.

Claude calls the tools in lookback.bank, then submits a disposition, reason codes, a narrative
in which every sentence cites record ids, and the analyst's next step. lookback.guard then decides
what stands, so the model cannot close an alert on a narrative it cannot back with records.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .bank import TOOL_SPECS, Session
from .guard import CLOSE, ESCALATE

MODEL = os.environ.get("LOOKBACK_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("LOOKBACK_EFFORT", "medium")
PRICE_IN, PRICE_OUT = 4.0 / 1e6, 20.0 / 1e6  # USD per token, list price used for the cost column
MAX_TURNS = 14
SOP = (Path(__file__).resolve().parent.parent / "procedures" / "lookback_sop.md").read_text(encoding="utf-8")

SUBMIT = {
    "name": "submit_decision",
    "description": "Submit the decision once the investigation is done. Call it exactly once.",
    "input_schema": {
        "type": "object",
        "properties": {
            "disposition": {"type": "string", "enum": ["close", "escalate"]},
            "reasons": {"type": "array", "items": {"type": "string", "enum": sorted(ESCALATE | CLOSE)}},
            "narrative": {"type": "array", "items": {"type": "object", "properties": {
                "text": {"type": "string"}, "cites": {"type": "array", "items": {"type": "string"}}},
                "required": ["text", "cites"]}},
            "next_step": {"type": "string", "description": "For an escalation, what the analyst should obtain or check next. Empty for a close."},
        },
        "required": ["disposition", "reasons", "narrative", "next_step"],
    },
}

SYSTEM = f"""You are an AML investigator at a sponsor bank, working a look-back of transaction monitoring alerts that automated triage closed without review.
Investigate the alert you are given with the tools, following the procedure below, then call submit_decision once.
Ids in tool results (ALT-, CUS-, NOTE-, TXN-, CPY-, SDN-) are what you cite. Cite only ids a tool returned to you.
Use exact dollar amounts from the records. When a sentence states a total, cite in that same sentence exactly the transactions that make it up. Do not round.

{SOP}"""


def investigate(session: Session, client=None) -> tuple[dict, dict]:
    import anthropic

    client = client or anthropic.Anthropic()
    messages = [{"role": "user", "content": f"Alert to review: {session.alert_id}"}]
    usage = {"model": MODEL, "input_tokens": 0, "output_tokens": 0, "turns": 0}
    t0 = time.time()
    proposal = None
    for _ in range(MAX_TURNS):
        msg = client.beta.messages.create(
            model=MODEL,
            max_tokens=8000,
            system=SYSTEM,
            tools=[*TOOL_SPECS, SUBMIT],
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": EFFORT},
            messages=messages,
        )
        usage["turns"] += 1
        usage["model"] = msg.model
        usage["input_tokens"] += msg.usage.input_tokens
        usage["output_tokens"] += msg.usage.output_tokens
        if msg.stop_reason == "refusal":
            raise RuntimeError("model declined the request")
        messages.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in msg.content]})
        uses = [b for b in msg.content if b.type == "tool_use"]
        if not uses:
            messages.append({"role": "user", "content": "Call submit_decision with your decision."})
            continue
        results = []
        for u in uses:
            if u.name == "submit_decision":
                proposal = dict(u.input)
                results.append({"type": "tool_result", "tool_use_id": u.id, "content": "received"})
            else:
                out = session.call(u.name, dict(u.input))
                results.append({"type": "tool_result", "tool_use_id": u.id, "content": json.dumps(out)})
        if proposal is not None:
            break
        messages.append({"role": "user", "content": results})
    usage["latency_s"] = round(time.time() - t0, 2)
    usage["cost_usd"] = round(usage["input_tokens"] * PRICE_IN + usage["output_tokens"] * PRICE_OUT, 5)
    usage["tool_calls"] = session.calls
    if proposal is None:
        proposal = {"disposition": None, "reasons": [], "narrative": [], "next_step": "agent did not submit a decision"}
    return proposal, usage
