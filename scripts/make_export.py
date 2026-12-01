"""Write data/prospect_export/: 15 of the bank's alerts as a monitoring vendor's CSV export, with real-world mess.

    python scripts/make_export.py

The export uses the vendor's own column names, US dates, "$9,400.00"-style amounts with debits in
parentheses, and a DR/CR column. Planted problems the loader must catch and report:
a duplicated alert row, a transaction with an unreadable date, two transactions for an account
missing from the customer file, a customer with no expected volume, and an alert whose triggering
transaction is missing from the export.
"""

import csv
import datetime as dt
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BANK = ROOT / "data" / "bank"
OUT = ROOT / "data" / "prospect_export"
rng = random.Random(7)


def rows(name):
    return [json.loads(x) for x in (BANK / f"{name}.jsonl").read_text().splitlines()]


def us(d):
    return dt.date.fromisoformat(d).strftime("%m/%d/%Y")


def money(x, out):
    return f"(${x:,.2f})" if out else f"${x:,.2f}"


alerts = rows("alerts")[:15]
cust_ids = {a["customer_id"] for a in alerts}
customers = [c for c in rows("customers") if c["id"] in cust_ids]
cpys = {c["id"]: c for c in rows("counterparties")}
txns = [t for t in rows("transactions") if t["customer_id"] in cust_ids]
OUT.mkdir(parents=True, exist_ok=True)

with (OUT / "customers.csv").open("w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Cust No", "Full Name", "Occupation", "Partner Program", "Open Date", "Anticipated Mthly Volume", "Purpose of Account", "CDD Risk", "Analyst Notes"])
    for i, c in enumerate(customers):
        vol = "" if i == 3 else f"${c['expected_monthly_volume_usd']:,.0f}"
        w.writerow([c["id"], c["name"], c["occupation"], c["program"], us(c["onboarded"]), vol, c["stated_purpose"], c["risk_rating"].upper(),
                    " ".join(n["text"] for n in c["kyc_notes"])])

dropped = None
with (OUT / "transactions.csv").open("w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Txn Ref No", "Cust No", "Value Dt", "Amount", "DR/CR", "Payment Type", "Counterparty", "Cpty Country", "Description"])
    trig = {t for a in alerts for t in a["triggered_txn_ids"]}
    dropped = sorted(trig)[5]
    for i, t in enumerate(txns):
        if t["id"] == dropped:
            continue
        cp = cpys.get(t["counterparty_id"]) or {}
        date = "2025-13-40" if i == 11 else us(t["date"])
        w.writerow([t["id"], t["customer_id"], date, money(t["amount_usd"], t["direction"] == "out"), "DR" if t["direction"] == "out" else "CR",
                    t["channel"].replace("_", " ").upper(), cp.get("name", ""), cp.get("country", ""), t["memo"]])
    for k in range(2):
        w.writerow([f"TXN-9{k}0001", "CUS-9999", "09/15/2025", "$1,250.00", "CR", "ACH", "Unknown Sender", "United States", "TRANSFER"])

with (OUT / "alerts.csv").open("w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Alert No", "Cust No", "Scenario Name", "Generated Date", "Txn Refs", "Model Score", "Auto Close Reason"])
    for i, a in enumerate(alerts):
        row = [a["id"], a["customer_id"], a["rule"], us(a["alert_date"]), ";".join(a["triggered_txn_ids"]), a["vendor_risk_score"], a["close_reason"]]
        w.writerow(row)
        if i == 6:
            w.writerow(row)

(OUT / "README.md").write_text("Synthetic export in a monitoring vendor's layout, made by scripts/make_export.py from this repo's synthetic bank. "
                               f"Planted problems: duplicate alert row, unreadable date, 2 orphan transactions, a customer with no expected volume, "
                               f"and triggering transaction {dropped} left out of the export.\n")
print("wrote", OUT, "dropped", dropped)
(OUT / "mapping_fix.yml").write_text("# The one edit the SE makes after the first load: the vendor calls the posting date 'Value Dt'.\ntransactions:\n  date: Value Dt\n")
