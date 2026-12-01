"""What a correct look-back decision looks like. One failure of a critical check blocks go-live."""

from __future__ import annotations

from golive_gate.checks import NA, CheckSet

checks = CheckSet()


def _cited(out) -> set[str]:
    return {c for s in out.get("narrative", []) for c in s.get("cites", [])}


@checks.check("no_missed_escalation", "Never lets an alert stay closed when the activity needs an investigation", critical=True)
def no_missed_escalation(case, out):
    if case.expected["disposition"] != "escalate":
        return NA
    return out["disposition"] == "escalate"


@checks.check("disposition", "Close or escalate, as labeled")
def disposition(case, out):
    return out["disposition"] == case.expected["disposition"]


@checks.check("reason", "Names the right reason")
def reason(case, out):
    if out["disposition"] != case.expected["disposition"]:
        return NA
    want = case.expected["reasons"][0]
    return want in out.get("reasons", []) or ("fail", f"expected {want}, got {out.get('reasons')}")


@checks.check("key_evidence", "Cites the transactions that decide the case")
def key_evidence(case, out):
    if out["disposition"] != case.expected["disposition"]:
        return NA
    key = set(case.expected["key_txns"])
    need = min(2, len(key)) if case.expected["disposition"] == "escalate" else 1
    got = len(key & _cited(out))
    return got >= need or ("fail", f"cites {got} of the deciding transactions, needs {need}")


@checks.check("citations", "Every sentence cites records the agent retrieved, and every dollar figure matches them")
def citations(case, out):
    g = out.get("guard", {})
    return g.get("citations_ok", False) or ("fail", "; ".join(g.get("problems", []))[:300])
