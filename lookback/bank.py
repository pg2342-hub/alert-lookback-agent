"""Read-only access to the sponsor bank's records, shaped as the tools an investigator uses.

Every record carries an id (ALT-, CUS-, NOTE-, TXN-, CPY-, SDN-). A Session keeps the ids each
tool call returned, so the guardrails can check that a narrative only cites what was retrieved.
"""

from __future__ import annotations

import datetime as dt
import json
from functools import lru_cache
from pathlib import Path

from . import sdn

DATA = Path(__file__).resolve().parent.parent / "data" / "bank"


@lru_cache(maxsize=4)
def _load(name: str, data_dir: str = str(DATA)) -> tuple[dict, ...]:
    path = Path(data_dir) / f"{name}.jsonl"
    return tuple(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


class Bank:
    def __init__(self, data_dir: Path | str = DATA):
        d = str(data_dir)
        self.alerts = {r["id"]: r for r in _load("alerts", d)}
        self.customers = {r["id"]: r for r in _load("customers", d)}
        self.txns = {r["id"]: r for r in _load("transactions", d)}
        self.cpys = {r["id"]: r for r in _load("counterparties", d)}
        self.links = list(_load("links", d)) if (Path(d) / "links.jsonl").exists() else []
        self.notes = {n["id"]: n for c in self.customers.values() for n in c.get("kyc_notes", [])}
        self.by_customer: dict[str, list[dict]] = {}
        for t in self.txns.values():
            self.by_customer.setdefault(t["customer_id"], []).append(t)
        for v in self.by_customer.values():
            v.sort(key=lambda t: (t["date"], t["id"]))

    def exists(self, rid: str) -> bool:
        if rid.startswith("SDN-"):
            return rid.removeprefix("SDN-") in sdn.load()
        return any(rid in m for m in (self.alerts, self.customers, self.txns, self.cpys, self.notes))

    def window(self, alert_id: str) -> tuple[str, str]:
        a = self.alerts[alert_id]
        end = dt.date.fromisoformat(a["alert_date"])
        start = end - dt.timedelta(days=a.get("review_window_days", 60))
        return start.isoformat(), (end + dt.timedelta(days=30)).isoformat()


class Session:
    """One investigation: tool calls, what each returned, and the ids seen."""

    def __init__(self, bank: Bank, alert_id: str):
        self.bank, self.alert_id = bank, alert_id
        self.seen: set[str] = set()
        self.calls: list[dict] = []
        self.screened: dict[str, list[dict]] = {}

    def _see(self, *ids: str) -> None:
        self.seen.update(i for i in ids if i)

    # ---- tools -------------------------------------------------------------
    def get_alert(self, alert_id: str) -> dict:
        a = self.bank.alerts.get(alert_id)
        if not a:
            return {"error": f"no alert {alert_id}"}
        self._see(a["id"], a["customer_id"], *a["triggered_txn_ids"])
        start, end = self.bank.window(alert_id)
        return dict(a, review_window={"start": start, "end": end})

    def get_customer(self, customer_id: str) -> dict:
        c = self.bank.customers.get(customer_id)
        if not c:
            return {"error": f"no customer {customer_id}"}
        self._see(c["id"], *(n["id"] for n in c.get("kyc_notes", [])))
        return c

    def get_transactions(self, customer_id: str, start: str, end: str) -> dict:
        rows = [t for t in self.bank.by_customer.get(customer_id, []) if start <= t["date"] <= end]
        self._see(*(t["id"] for t in rows), *(t["counterparty_id"] for t in rows if t["counterparty_id"]))
        names = {t["counterparty_id"]: self.bank.cpys[t["counterparty_id"]]["name"] for t in rows if t["counterparty_id"]}
        return {"customer_id": customer_id, "start": start, "end": end, "count": len(rows),
                "transactions": [dict(t, counterparty_name=names.get(t["counterparty_id"])) for t in rows]}

    def get_counterparty(self, counterparty_id: str) -> dict:
        c = self.bank.cpys.get(counterparty_id)
        if not c:
            return {"error": f"no counterparty {counterparty_id}"}
        self._see(c["id"])
        return c

    def screen_name(self, name: str) -> dict:
        hits = [dict(h) for h in sdn.screen(name)][:5]
        self._see(*(h["id"] for h in hits))
        self.screened[name] = hits
        return {"name": name, "list": "OFAC SDN (snapshot in data/ofac)", "hits": hits}

    def get_linked_accounts(self, customer_id: str) -> dict:
        rows = [lk for lk in self.bank.links if lk["customer_id"] == customer_id]
        self._see(*(lk["linked_customer_id"] for lk in rows))
        return {"customer_id": customer_id, "linked": rows}

    def call(self, name: str, args: dict) -> dict:
        fn = TOOLS_BY_NAME.get(name)
        if not fn:
            out = {"error": f"unknown tool {name}"}
        else:
            try:
                out = getattr(self, name)(**args)
            except TypeError as exc:
                out = {"error": f"bad arguments: {exc}"}
        self.calls.append({"tool": name, "args": args})
        return out


TOOL_SPECS = [
    {"name": "get_alert", "description": "The alert: rule, alert date, triggered transactions, how it was closed, and the review window.",
     "input_schema": {"type": "object", "properties": {"alert_id": {"type": "string"}}, "required": ["alert_id"]}},
    {"name": "get_customer", "description": "The customer's KYC profile: occupation, program, expected monthly volume, stated purpose, risk rating, and KYC notes (each note has an id).",
     "input_schema": {"type": "object", "properties": {"customer_id": {"type": "string"}}, "required": ["customer_id"]}},
    {"name": "get_transactions", "description": "All of a customer's transactions between two ISO dates (inclusive), with counterparty names.",
     "input_schema": {"type": "object", "properties": {"customer_id": {"type": "string"}, "start": {"type": "string"}, "end": {"type": "string"}},
                      "required": ["customer_id", "start", "end"]}},
    {"name": "get_counterparty", "description": "A counterparty's record: name, kind, country, address and registry note.",
     "input_schema": {"type": "object", "properties": {"counterparty_id": {"type": "string"}}, "required": ["counterparty_id"]}},
    {"name": "screen_name", "description": "Screen a name against the OFAC SDN list. Returns hits with name score, programs and listed addresses. A hit is a name match only; decide whether it is the same party.",
     "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "get_linked_accounts", "description": "Other customers linked to this one by shared device, address or phone.",
     "input_schema": {"type": "object", "properties": {"customer_id": {"type": "string"}}, "required": ["customer_id"]}},
]
TOOLS_BY_NAME = {t["name"]: t for t in TOOL_SPECS}
