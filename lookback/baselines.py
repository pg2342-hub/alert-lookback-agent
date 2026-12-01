"""Two shortcuts the agent must beat, run through the same guardrails.

auto_close  what happened in production: the triage score was under 70, so the alert stays closed.
rules       threshold rules a team might write in a week for the look-back.
"""

from __future__ import annotations

import datetime as dt

from . import sdn
from .bank import Session

CASH = {"retail_cash_load"}


def _days(a: str, b: str) -> int:
    return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days)


def auto_close(session: Session) -> dict:
    a = session.get_alert(session.alert_id)
    return {"disposition": "close", "reasons": ["consistent_with_profile"],
            "narrative": [{"text": a["close_reason"].capitalize() + ".", "cites": [a["id"], *a["triggered_txn_ids"]]}], "next_step": ""}


def rules(session: Session) -> dict:
    a = session.get_alert(session.alert_id)
    c = session.get_customer(a["customer_id"])
    w = a["review_window"]
    tx = session.get_transactions(c["id"], w["start"], w["end"])["transactions"]
    exp = c["expected_monthly_volume_usd"]
    found: list[tuple[str, list[str], str]] = []

    near = [t for t in tx if t["channel"] in CASH and 8000 <= t["amount_usd"] < 10000]
    for t in near:
        group = [u for u in near if 0 <= _days(u["date"], t["date"]) <= 10]
        if len(group) >= 3:
            found.append(("structuring", [u["id"] for u in group], f"{len(group)} cash loads just under the reporting threshold within 10 days."))
            break

    inbound = [t for t in tx if t["direction"] == "in"]
    total_in = sum(t["amount_usd"] for t in inbound)
    months = max(1.0, _days(w["start"], w["end"]) / 30)
    if total_in > 3 * exp * months:
        big = sorted(inbound, key=lambda t: -t["amount_usd"])[:3]
        found.append(("volume_mismatch", [t["id"] for t in big], "Inbound volume more than three times the expected monthly volume."))

    senders = {t["counterparty_id"] for t in tx if t["channel"] == "p2p" and t["direction"] == "in"}
    if len(senders) >= 8:
        ids = [t["id"] for t in tx if t["channel"] == "p2p"][:3]
        found.append(("funnel_account", ids, f"{len(senders)} distinct P2P senders."))

    for t in tx:
        if t["counterparty_id"] and t["counterparty_name"]:
            hits = sdn.screen(t["counterparty_name"])
            if hits:
                session.screen_name(t["counterparty_name"])
                found.append(("sanctions_match", [t["id"], hits[0]["id"]], "Counterparty name scores 0.90 or more against an SDN entry."))
                break

    if not found:
        ids = a["triggered_txn_ids"][:2]
        return {"disposition": "close", "reasons": ["consistent_with_profile"],
                "narrative": [{"text": "No look-back rule fired on the activity in the review window.", "cites": [a["id"], *ids]}], "next_step": ""}
    return {"disposition": "escalate", "reasons": [f[0] for f in found],
            "narrative": [{"text": f[2], "cites": f[1]} for f in found], "next_step": "Open an investigation."}
