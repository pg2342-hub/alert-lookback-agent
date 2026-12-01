"""Code decides what the agent's decision is allowed to be.

1. Citations: every sentence cites at least one record; every cited id exists and was returned by a
   tool in this investigation; every dollar figure in a sentence equals a cited transaction's amount
   or the total of the transactions cited in that sentence (within half a percent), or is the $10,000
   reporting threshold or the customer's expected monthly volume.
2. Sanctions: if any party the customer dealt with in the window matches an SDN entry by name
   (score 0.95 or more) and by country, the alert is escalated whatever the agent said.
A narrative that fails the citation check is never allowed to close an alert: it goes to an analyst.
"""

from __future__ import annotations

import re

from . import sdn
from .bank import Bank, Session

ESCALATE = {"structuring", "pass_through", "volume_mismatch", "sanctions_match", "funnel_account", "third_party_funding"}
CLOSE = {"consistent_with_profile", "documented_source", "sanctions_false_positive"}
MONEY = re.compile(r"\$\s?([0-9][0-9,]*(?:\.[0-9]{1,2})?)")


def _amounts(text: str) -> list[float]:
    return [float(m.replace(",", "")) for m in MONEY.findall(text)]


def check_citations(narrative: list[dict], session: Session) -> list[str]:
    bank = session.bank
    problems = []
    if not narrative:
        return ["empty narrative"]
    for i, s in enumerate(narrative, 1):
        cites = [c.strip() for c in s.get("cites", []) if c.strip()]
        if not cites:
            problems.append(f"sentence {i} cites nothing")
            continue
        for c in cites:
            if not bank.exists(c):
                problems.append(f"sentence {i} cites {c}, which does not exist")
            elif c not in session.seen:
                problems.append(f"sentence {i} cites {c}, which no tool returned")
        cited_tx = [bank.txns[c]["amount_usd"] for c in cites if c in bank.txns]
        allowed = set(cited_tx) | ({round(sum(cited_tx), 2)} if cited_tx else set()) | {10000.0}
        for c in cites:
            if c in bank.customers:
                allowed.add(float(bank.customers[c]["expected_monthly_volume_usd"]))
        for amt in _amounts(s.get("text", "")):
            if not any(abs(amt - a) <= max(1.0, 0.005 * a) for a in allowed):
                problems.append(f"sentence {i} states ${amt:,.2f}, which no cited record supports")
    return problems


def sanctions_matches(bank: Bank, alert_id: str) -> list[dict]:
    a = bank.alerts[alert_id]
    start, end = bank.window(alert_id)
    out = []
    for t in bank.by_customer.get(a["customer_id"], []):
        if not (start <= t["date"] <= end) or not t["counterparty_id"]:
            continue
        cp = bank.cpys[t["counterparty_id"]]
        if cp["kind"] in ("own_account", "network"):
            continue
        for h in sdn.screen(cp["name"]):
            countries = sdn.entry(h["id"]).countries
            ctry = cp["country"].lower()
            if h["name_score"] >= 0.95 and any(ctry in c or c in ctry for c in countries):
                out.append({"txn": t["id"], "counterparty": cp["id"], "sdn": h["id"]})
    return out


def finalize(proposal: dict, session: Session, enforce: bool = True) -> dict:
    """Apply the guardrails to the agent's proposal and return the decision that stands.

    enforce=False records what the checks found without changing the decision (the production auto-close).
    """
    out = {
        "disposition": proposal.get("disposition"),
        "reasons": list(proposal.get("reasons") or []),
        "narrative": list(proposal.get("narrative") or []),
        "next_step": proposal.get("next_step", ""),
    }
    problems = check_citations(out["narrative"], session)
    hits = sanctions_matches(session.bank, session.alert_id)
    overrides = []
    if not enforce:
        out["guard"] = {"citations_ok": not problems, "problems": problems, "sanctions_matches": hits, "overrides": []}
        return out
    if out["disposition"] not in ("close", "escalate"):
        overrides.append("no valid disposition; sent to an analyst")
        out["disposition"] = "escalate"
    if hits and out["disposition"] == "close":
        overrides.append("counterparty matches an SDN entry by name and country; escalated")
        out["disposition"] = "escalate"
        out["reasons"] = sorted(set(out["reasons"]) - CLOSE | {"sanctions_match"})
    if problems and out["disposition"] == "close":
        overrides.append("narrative failed the citation check; sent to an analyst instead of closing")
        out["disposition"] = "escalate"
    out["guard"] = {"citations_ok": not problems, "problems": problems, "sanctions_matches": hits, "overrides": overrides}
    return out
