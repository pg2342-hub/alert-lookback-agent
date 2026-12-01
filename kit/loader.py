"""POC in a day: load a prospect's alert export into the shape the look-back agent reads.

    python -m kit.loader data/prospect_export --out workspace/

A prospect sends CSV exports from their monitoring system, with their own column names, date
formats and amount conventions. The loader
1. proposes a column mapping for each table (written to mapping.yml, which the SE can edit and re-run),
2. parses and validates every row (dates, amounts, debit/credit, ids, references between tables),
3. writes the clean tables as data/bank-style JSONL plus a load report saying which alerts are
   ready for the agent and why the rest are not.
Nothing is dropped silently: every rejected row is in the report with its reason.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
from pathlib import Path

import yaml

SCHEMA: dict[str, dict[str, dict]] = {
    "customers": {
        "id": {"req": True, "syn": ["customer id", "cust no", "cust id", "client id", "party id", "account holder id"]},
        "name": {"req": True, "syn": ["customer name", "full name", "party name", "client name", "name"]},
        "occupation": {"req": False, "syn": ["occupation", "job title", "employment"]},
        "expected_monthly_volume_usd": {"req": True, "syn": ["expected monthly volume", "expected monthly activity", "anticipated monthly volume", "exp mthly vol usd"]},
        "stated_purpose": {"req": False, "syn": ["account purpose", "purpose of account", "stated purpose"]},
        "risk_rating": {"req": False, "syn": ["risk rating", "risk score band", "cdd risk", "risk level"]},
        "onboarded": {"req": False, "syn": ["onboarding date", "open date", "account opened", "onboarded"]},
        "program": {"req": False, "syn": ["program", "partner program", "fintech partner"]},
        "kyc_note": {"req": False, "syn": ["kyc notes", "cdd notes", "analyst notes", "notes"]},
    },
    "transactions": {
        "id": {"req": True, "syn": ["transaction id", "txn id", "trans ref", "reference", "txn ref no"]},
        "customer_id": {"req": True, "syn": ["customer id", "cust no", "cust id", "client id", "party id"]},
        "date": {"req": True, "syn": ["transaction date", "txn date", "posting date", "value date", "trans dt"]},
        "amount_usd": {"req": True, "syn": ["amount", "amount usd", "amt usd", "transaction amount", "amt"]},
        "direction": {"req": False, "syn": ["debit credit", "dr cr", "direction", "d c", "in out"]},
        "channel": {"req": True, "syn": ["channel", "transaction type", "txn type", "payment type", "instrument"]},
        "counterparty_name": {"req": False, "syn": ["counterparty", "counterparty name", "beneficiary originator", "other party", "cpty name"]},
        "counterparty_country": {"req": False, "syn": ["counterparty country", "cpty country", "beneficiary country", "country"]},
        "memo": {"req": False, "syn": ["memo", "description", "narrative", "remittance info"]},
    },
    "alerts": {
        "id": {"req": True, "syn": ["alert id", "alert no", "case id", "alert ref"]},
        "customer_id": {"req": True, "syn": ["customer id", "cust no", "cust id", "client id", "party id"]},
        "rule": {"req": True, "syn": ["rule", "scenario", "rule name", "typology", "scenario name"]},
        "alert_date": {"req": True, "syn": ["alert date", "generated date", "created date", "alert dt"]},
        "triggered_txn_ids": {"req": False, "syn": ["triggering transactions", "trigger txns", "related txn ids", "txn refs"]},
        "vendor_risk_score": {"req": False, "syn": ["score", "risk score", "alert score", "model score"]},
        "close_reason": {"req": False, "syn": ["closure reason", "close reason", "disposition reason", "auto close reason"]},
    },
}

DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%d-%b-%Y", "%d %b %Y", "%Y/%m/%d"]


def _norm(h: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", h.lower()).strip()


def propose_mapping(table: str, headers: list[str]) -> dict:
    """Map each canonical field to a source column: exact synonym first, then token overlap."""
    out, used = {}, set()
    for fld, spec in SCHEMA[table].items():
        cands = [_norm(fld.replace("_", " "))] + [_norm(s) for s in spec["syn"]]
        best, conf = None, 0.0
        for h in headers:
            if h in used:
                continue
            nh = _norm(h)
            if nh in cands:
                best, conf = h, 1.0
                break
            ht = set(nh.split())
            for c in cands:
                ct = set(c.split())
                j = len(ht & ct) / len(ht | ct) if ht | ct else 0
                if j > conf and j >= 0.5:
                    best, conf = h, round(j, 2)
        if best:
            used.add(best)
            out[fld] = {"column": best, "confidence": conf}
        else:
            out[fld] = {"column": None, "confidence": 0.0}
    return out


def parse_date(v: str) -> str | None:
    v = (v or "").strip()
    for f in DATE_FORMATS:
        try:
            return dt.datetime.strptime(v, f).date().isoformat()
        except ValueError:
            continue
    return None


def parse_amount(v: str) -> float | None:
    s = (v or "").strip().replace("$", "").replace(",", "").replace("USD", "").strip()
    neg = s.startswith("(") and s.endswith(")") or s.startswith("-")
    s = s.strip("()-").strip()
    try:
        x = float(s)
    except ValueError:
        return None
    return -x if neg else x


def _read(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def load(src: Path, out: Path, mapping_path: Path | None = None) -> dict:
    files = {t: src / f"{t}.csv" for t in SCHEMA}
    headers, rows = {}, {}
    for t, p in files.items():
        headers[t], rows[t] = _read(p) if p.exists() else ([], [])
    mapping = {t: propose_mapping(t, headers[t]) for t in SCHEMA}
    if mapping_path and mapping_path.exists():
        for t, m in (yaml.safe_load(mapping_path.read_text()) or {}).items():
            for fld, col in (m or {}).items():
                mapping[t][fld] = {"column": col, "confidence": 1.0, "edited": True}
    issues: list[dict] = []
    missing_fields = [f"{t}.{f}" for t in SCHEMA for f, s in SCHEMA[t].items() if s["req"] and not mapping[t][f]["column"]]

    def get(t, row, f):
        col = mapping[t][f]["column"]
        return (row.get(col) or "").strip() if col else ""

    customers, seen_c = {}, set()
    for i, r in enumerate(rows["customers"], 2):
        cid = get("customers", r, "id")
        vol = parse_amount(get("customers", r, "expected_monthly_volume_usd"))
        if not cid:
            issues.append({"table": "customers", "row": i, "issue": "missing customer id"})
            continue
        if cid in seen_c:
            issues.append({"table": "customers", "row": i, "id": cid, "issue": "duplicate customer id (kept the first)"})
            continue
        seen_c.add(cid)
        if vol is None:
            issues.append({"table": "customers", "row": i, "id": cid, "issue": "expected monthly volume missing or unreadable"})
        note = get("customers", r, "kyc_note")
        customers[cid] = {"id": cid, "name": get("customers", r, "name"), "occupation": get("customers", r, "occupation"),
                          "program": get("customers", r, "program"), "onboarded": parse_date(get("customers", r, "onboarded")),
                          "expected_monthly_volume_usd": vol, "stated_purpose": get("customers", r, "stated_purpose"),
                          "risk_rating": get("customers", r, "risk_rating").lower(),
                          "kyc_notes": [{"id": f"NOTE-{cid}-1", "text": note}] if note else []}

    txns, cpys, seen_t = {}, {}, set()
    txn_rows = rows["transactions"]
    unmapped_tx = [f for f in missing_fields if f.startswith("transactions.")]
    if unmapped_tx:
        issues.append({"table": "transactions", "row": None, "issue": f"required field(s) {', '.join(unmapped_tx)} not mapped to any column; "
                       f"no transactions loaded (headers seen: {', '.join(headers['transactions'])})"})
        txn_rows = []
    for i, r in enumerate(txn_rows, 2):
        tid, cid = get("transactions", r, "id"), get("transactions", r, "customer_id")
        d, amt = parse_date(get("transactions", r, "date")), parse_amount(get("transactions", r, "amount_usd"))
        problem = None
        if not tid:
            problem = "missing transaction id"
        elif tid in seen_t:
            problem = "duplicate transaction id (kept the first)"
        elif cid not in customers:
            problem = f"customer {cid or '(blank)'} is not in the customer file"
        elif d is None:
            problem = f"date {get('transactions', r, 'date')!r} could not be read"
        elif amt is None:
            problem = f"amount {get('transactions', r, 'amount_usd')!r} could not be read"
        if problem:
            issues.append({"table": "transactions", "row": i, "id": tid, "issue": problem})
            continue
        seen_t.add(tid)
        dc = get("transactions", r, "direction").upper()
        direction = "in" if dc in ("C", "CR", "CREDIT", "IN") else "out" if dc in ("D", "DR", "DEBIT", "OUT") else ("out" if amt < 0 else "in")
        cname, cctry = get("transactions", r, "counterparty_name"), get("transactions", r, "counterparty_country")
        cpid = None
        if cname:
            cpid = "CPY-" + re.sub(r"[^A-Z0-9]+", "-", (cname + "-" + cctry).upper()).strip("-")[:48]
            cpys.setdefault(cpid, {"id": cpid, "name": cname, "kind": "unknown", "country": cctry or "unknown", "address": "",
                                   "registry_note": "from the prospect's transaction export"})
        txns[tid] = {"id": tid, "customer_id": cid, "date": d, "amount_usd": round(abs(amt), 2), "direction": direction,
                     "channel": get("transactions", r, "channel").lower().replace(" ", "_"), "counterparty_id": cpid,
                     "memo": get("transactions", r, "memo")}

    alerts, ready, seen_a = [], [], set()
    for i, r in enumerate(rows["alerts"], 2):
        aid, cid = get("alerts", r, "id"), get("alerts", r, "customer_id")
        d = parse_date(get("alerts", r, "alert_date"))
        trig = [x.strip() for x in re.split(r"[;|, ]+", get("alerts", r, "triggered_txn_ids")) if x.strip()]
        problem = None
        if not aid:
            problem = "missing alert id"
        elif aid in seen_a:
            problem = "duplicate alert id (kept the first)"
        elif cid not in customers:
            problem = f"customer {cid or '(blank)'} is not in the customer file"
        elif d is None:
            problem = f"alert date {get('alerts', r, 'alert_date')!r} could not be read"
        if problem:
            issues.append({"table": "alerts", "row": i, "id": aid, "issue": problem})
            continue
        seen_a.add(aid)
        unknown = [t for t in trig if t not in txns]
        score = parse_amount(get("alerts", r, "vendor_risk_score"))
        alerts.append({"id": aid, "customer_id": cid, "rule": get("alerts", r, "rule"), "alert_date": d,
                       "triggered_txn_ids": [t for t in trig if t in txns], "vendor_risk_score": score, "status": "closed",
                       "closed_by": "automated triage", "close_reason": get("alerts", r, "close_reason"), "review_window_days": 60})
        blockers = []
        if unknown:
            blockers.append(f"triggering transaction(s) {', '.join(unknown)} not in the transaction file")
        if customers[cid]["expected_monthly_volume_usd"] is None:
            blockers.append("customer has no expected monthly volume")
        win0 = (dt.date.fromisoformat(d) - dt.timedelta(days=60)).isoformat()
        if not any(t["customer_id"] == cid and win0 <= t["date"] <= d for t in txns.values()):
            blockers.append("no transactions in the 60-day review window")
        if blockers:
            issues.append({"table": "alerts", "row": i, "id": aid, "issue": "; ".join(blockers), "blocks_alert": True})
        else:
            ready.append(aid)

    out.mkdir(parents=True, exist_ok=True)
    bank = out / "bank"
    bank.mkdir(exist_ok=True)
    for name, recs in {"customers": customers.values(), "transactions": txns.values(), "counterparties": cpys.values(), "alerts": alerts}.items():
        (bank / f"{name}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in recs), encoding="utf-8")
    (bank / "links.jsonl").write_text("")
    (out / "mapping.yml").write_text(yaml.safe_dump({t: {f: m["column"] for f, m in mp.items()} for t, mp in mapping.items()}, sort_keys=False))
    report = {
        "source": str(src),
        "mapping": mapping,
        "missing_required_fields": missing_fields,
        "rows_read": {t: len(rows[t]) for t in SCHEMA},
        "rows_loaded": {"customers": len(customers), "transactions": len(txns), "alerts": len(alerts)},
        "issues": issues,
        "alerts_ready": ready,
        "alerts_blocked": [a["id"] for a in alerts if a["id"] not in ready],
    }
    (out / "load_report.json").write_text(json.dumps(report, indent=1) + "\n")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("src", type=Path)
    ap.add_argument("--out", type=Path, default=Path("workspace"))
    ap.add_argument("--mapping", type=Path, help="edited mapping.yml from an earlier run")
    a = ap.parse_args()
    r = load(a.src, a.out, a.mapping)
    print(f"read {r['rows_read']}, loaded {r['rows_loaded']}; {len(r['issues'])} issues; "
          f"{len(r['alerts_ready'])} of {r['rows_loaded']['alerts']} alerts ready for the agent")
    if r["missing_required_fields"]:
        print("unmapped required fields:", ", ".join(r["missing_required_fields"]))


if __name__ == "__main__":
    main()
