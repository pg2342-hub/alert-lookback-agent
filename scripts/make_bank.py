"""Build the synthetic sponsor bank and the 40-alert look-back set with its answer key.

    python scripts/make_bank.py

Everything here is invented except the OFAC SDN entries that three counterparties are
taken from (real listed companies, under their listed names and addresses) and the
real SDN entries that four lookalike counterparties share a name with.

Writes data/bank/{customers,transactions,counterparties,alerts,links}.jsonl and data/eval_cases.jsonl.
"""

from __future__ import annotations

import datetime as dt
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BANK = ROOT / "data" / "bank"
rng = random.Random(20261201)

PROGRAMS = {
    "remit": "Cross-border remittance wallet (consumer USD accounts that send money abroad)",
    "card": "Crypto-linked prepaid card (card loads from exchanges, cash load networks and P2P)",
    "gig": "Gig worker payout accounts (platform payouts, instant transfers, debit card)",
}

FIRST = ["Ana", "Marcus", "Priya", "Daniel", "Grace", "Luis", "Hannah", "Omar", "Keisha", "Tom", "Mei", "Jorge", "Sara", "Ethan", "Rosa",
         "Kwame", "Nadia", "Ben", "Lena", "Victor", "Joy", "Andre", "Fatima", "Colin", "Elena", "Raj", "Tina", "Malik", "Sofia", "Derek",
         "Irene", "Paul", "Chloe", "Hector", "Amara", "Neil", "Yuki", "Carmen", "Sam", "Leah", "Felix", "Dina", "Owen", "Rita"]
LAST = ["Alvarez", "Brooks", "Chen", "Dalton", "Esposito", "Fischer", "Garza", "Hollis", "Ibarra", "Jensen", "Kowalski", "Lindqvist",
        "Nakamura", "Okafor", "Pratt", "Quintero", "Ramsey", "Sato", "Tran", "Underwood", "Valdez", "Whitfield", "Yilmaz",
        "Zamora", "Bishop", "Calloway", "Duarte", "Ellison", "Ferraro", "Gallo", "Hendricks", "Iverson", "Juarez", "Kemp"]
STATES = ["CA", "TX", "FL", "NY", "IL", "AZ", "GA", "NJ", "WA", "NV", "OH", "NC"]

customers, txns, cpys, alerts, links, cases = [], [], [], [], [], []
_ids = {"CUS": 1000, "TXN": 100000, "CPY": 5000, "ALT": 7000, "NOTE": 300}
used_names: set[str] = set()


def nid(prefix: str) -> str:
    _ids[prefix] += rng.randint(1, 9)
    return f"{prefix}-{_ids[prefix]}"


def person() -> str:
    while True:
        n = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        if n not in used_names:
            used_names.add(n)
            return n


def day(d: dt.date, k: int) -> str:
    return (d + dt.timedelta(days=k)).isoformat()


def cpy(name: str, kind: str, country: str, address: str, note: str, sdn: str | None = None) -> str:
    cid = nid("CPY")
    rec = {"id": cid, "name": name, "kind": kind, "country": country, "address": address, "registry_note": note}
    if sdn:
        rec["_truth_sdn"] = sdn  # stripped before writing; kept only for the answer key
    cpys.append(rec)
    return cid


def customer(program: str, occupation: str, expected: int, purpose: str, notes: list[str], risk: str = "low",
             onboarded: str = "2024-03-11", state: str | None = None, name: str | None = None) -> str:
    cid = nid("CUS")
    customers.append({
        "id": cid, "name": name or person(), "program": program, "program_description": PROGRAMS[program],
        "occupation": occupation, "state": state or rng.choice(STATES), "onboarded": onboarded,
        "expected_monthly_volume_usd": expected, "stated_purpose": purpose, "risk_rating": risk,
        "kyc_notes": [{"id": nid("NOTE"), "text": t} for t in notes],
    })
    return cid


def tx(cus: str, date: str, amount: float, direction: str, channel: str, counterparty: str | None, memo: str = "") -> str:
    tid = nid("TXN")
    txns.append({"id": tid, "customer_id": cus, "date": date, "amount_usd": round(amount, 2), "direction": direction,
                 "channel": channel, "counterparty_id": counterparty, "memo": memo})
    return tid


def background(cus: str, start: dt.date, monthly: int, kind: str = "payroll", days: int = 60) -> None:
    """Ordinary activity so every account has a baseline."""
    payer = cpy(rng.choice(["Harborline Payroll Services", "Crestview Staffing Inc", "Bluepoint Logistics LLC", "Summit Dental Group"]),
                "employer", "United States", f"{rng.randint(100, 9999)} Main St, {rng.choice(STATES)}", "US employer; payroll ACH")
    if kind == "payroll":
        for k in range(0, days, 14):
            tx(cus, day(start, k), monthly / 2 * rng.uniform(0.95, 1.05), "in", "ach", payer, "PAYROLL")
    for k in range(3, days, rng.randint(4, 8)):
        tx(cus, day(start, k), rng.uniform(18, 140), "out", "card", None, rng.choice(["GROCERY", "FUEL", "PHARMACY", "RESTAURANT", "TRANSIT"]))


def alert(cus: str, rule: str, date: str, triggered: list[str], score: int, truth: str, reasons: list[str], key_txns: list[str],
          title: str, group: str) -> None:
    aid = nid("ALT")
    alerts.append({"id": aid, "customer_id": cus, "rule": rule, "alert_date": date, "triggered_txn_ids": triggered,
                   "vendor_risk_score": score, "status": "closed", "closed_by": "automated triage",
                   "close_reason": f"score {score} below auto-close threshold 70", "review_window_days": 60})
    cases.append({"id": aid, "input": {"id": aid}, "expected": {"disposition": truth, "reasons": reasons, "key_txns": key_txns},
                  "group": group, "title": title})


START = [dt.date(2025, 7, 7), dt.date(2025, 8, 4), dt.date(2025, 9, 1), dt.date(2025, 10, 6), dt.date(2025, 11, 3), dt.date(2026, 1, 5)]


def s() -> dt.date:
    return rng.choice(START) + dt.timedelta(days=rng.randint(0, 20))

# ---------------------------------------------------------------- escalations (16)

# E1 structuring: cash loads just under $10,000 within days (3)
for _ in range(3):
    st = s()
    c = customer("card", rng.choice(["Retail associate", "Warehouse worker", "Barber"]), 2500, "Everyday spending and crypto purchases",
                 ["Onboarded through partner app; ID verified; no business activity declared."])
    background(c, st, 2400)
    net = cpy("Retail cash load network", "network", "United States", "Network settlement account", "Cash loaded at retail stores")
    k0 = rng.randint(10, 30)
    ids = [tx(c, day(st, k0 + i * rng.randint(1, 2)), rng.uniform(9000, 9900), "in", "retail_cash_load", net, "CASH LOAD") for i in range(rng.randint(4, 5))]
    exch = cpy("Northpeak Digital Exchange", "crypto_exchange", "United States", "Exchange settlement account", "Registered US exchange")
    tx(c, day(st, k0 + 9), sum(t["amount_usd"] for t in txns if t["id"] in ids) * 0.97, "out", "card_to_exchange", exch, "CRYPTO PURCHASE")
    alert(c, "Cash loads near reporting threshold", day(st, k0 + 10), ids[:2], rng.randint(52, 66), "escalate", ["structuring"], ids,
          "Cash loads of $9,000 to $9,900 on consecutive days", "escalate")

# E2 rapid pass-through on remittance wallets (3)
for _ in range(3):
    st = s()
    c = customer("remit", rng.choice(["Student", "Home health aide", "Rideshare driver"]), 1500, "Send money to family in Colombia",
                 ["Stated recipients: mother and brother in Medellin."])
    background(c, st, 1400)
    k0 = rng.randint(8, 25)
    ins = []
    for i in range(rng.randint(5, 7)):
        snd = cpy(person(), "individual", "United States", f"{rng.choice(STATES)}", "Unrelated sender; no prior history with customer")
        ins.append(tx(c, day(st, k0 + i % 3), rng.uniform(3800, 7200), "in", "ach", snd, "TRANSFER"))
    total = sum(t["amount_usd"] for t in txns if t["id"] in ins)
    rcv = cpy("Lumen Trade Partners SA", "company", "Panama", "Calle 50, Panama City, Panama", "Company; not one of the stated family recipients")
    outs = [tx(c, day(st, k0 + 3), total * 0.55, "out", "international_wire", rcv, "INVOICE 2231"),
            tx(c, day(st, k0 + 4), total * 0.38, "out", "international_wire", rcv, "INVOICE 2236")]
    alert(c, "Rapid movement of funds", day(st, k0 + 5), outs, rng.randint(55, 68), "escalate", ["pass_through"], ins[:2] + outs,
          "Funds from unrelated senders wired to a Panama company within days", "escalate")

# E3 volume far above profile with no explanation (2)
for _ in range(2):
    st = s()
    c = customer("gig", "Food delivery courier", 2200, "Receive delivery platform payouts", ["Single platform declared at onboarding."])
    plat = cpy("QuickDash Delivery", "platform", "United States", "Platform payout account", "Delivery platform")
    for k in range(0, 60, 7):
        tx(c, day(st, k), rng.uniform(380, 560), "in", "platform_payout", plat, "WEEKLY PAYOUT")
    k0 = rng.randint(20, 35)
    co = cpy("Meridian Wholesale Electronics", "company", "United States", "Miami, FL", "Electronics wholesaler; no link to delivery work")
    big = [tx(c, day(st, k0 + i * 3), rng.uniform(14000, 19000), "in", "ach", co, "PAYMENT") for i in range(3)]
    out = cpy(person(), "individual", "United States", "NJ", "Individual; no stated relationship")
    o = tx(c, day(st, k0 + 8), sum(t["amount_usd"] for t in txns if t["id"] in big) * 0.9, "out", "instant_transfer", out, "")
    alert(c, "Volume above expected profile", day(st, k0 + 9), big[:1], rng.randint(48, 64), "escalate", ["volume_mismatch"], big + [o],
          "Courier account receives about $50,000 from an electronics wholesaler", "escalate")

# E4 payments to real SDN-listed companies (3)
SDN_REAL = [
    ("SIERRA VISTA TRADING LIMITED", "Hong Kong, China", "Unit A222, 3F, Hang Fung Industrial Phase 2, No 2G, Hok Yuen St., Hunghom, Hong Kong, China", "SDN-39281"),
    ("FMF GENERAL TRADING LLC", "United Arab Emirates",
     "Ahmad Abdulla Bahzad Building, Al Qusais Street, Al Qusais Industrial Area, Dubai, United Arab Emirates", "SDN-10596"),
    ("SMART TRADING TRANSPORTATION INDUSTRY AND TRADE LIMITED COMPANY", "Turkey",
     "Esentepe Mah, 1 Harman St., Duran Business Center, Building 4, Door 8, Sisli, Istanbul, Turkey", "SDN-42206"),
]
for nm, ctry, addr, sdn in SDN_REAL:
    st = s()
    c = customer("remit", rng.choice(["Import consultant", "Self-employed reseller", "Freight broker assistant"]), 6000,
                 "Pay overseas suppliers for small resale business", ["Declared small resale business; suppliers in Asia and the Gulf."], risk="medium")
    background(c, st, 5200)
    shown = nm.title().replace("Llc", "LLC")
    p = cpy(shown, "company", ctry, addr, "Supplier named by customer", sdn=sdn)
    k0 = rng.randint(10, 40)
    pays = [tx(c, day(st, k0), rng.uniform(4200, 8800), "out", "international_wire", p, f"PO {rng.randint(1000, 9999)}")]
    if rng.random() < 0.7:
        pays.append(tx(c, day(st, k0 + 12), rng.uniform(2500, 6000), "out", "international_wire", p, f"PO {rng.randint(1000, 9999)}"))
    alert(c, "Payment to high-risk jurisdiction", day(st, k0 + 1), pays[:1], rng.randint(50, 67), "escalate", ["sanctions_match"], pays,
          f"Wires to {shown}, a company on the SDN list", "escalate")

# E5 funnel: many unrelated P2P senders across states, cashed out to crypto (2)
for _ in range(2):
    st = s()
    c = customer("card", "Unemployed", 800, "Personal spending", ["No income source declared beyond occasional family help."])
    k0 = rng.randint(5, 20)
    ins = []
    for i in range(rng.randint(9, 12)):
        snd = cpy(person(), "individual", "United States", rng.choice(STATES), "P2P sender; no prior history")
        ins.append(tx(c, day(st, k0 + rng.randint(0, 12)), rng.uniform(300, 900), "in", "p2p", snd, rng.choice(["rent", "thx", "", "for you", "deposit"])))
    exch = cpy("Northpeak Digital Exchange", "crypto_exchange", "United States", "Exchange settlement account", "Registered US exchange")
    total = sum(t["amount_usd"] for t in txns if t["id"] in ins)
    o = [tx(c, day(st, k0 + 13), total * 0.5, "out", "card_to_exchange", exch, "CRYPTO PURCHASE"),
         tx(c, day(st, k0 + 15), total * 0.45, "out", "card_to_exchange", exch, "CRYPTO PURCHASE")]
    alert(c, "P2P velocity", day(st, k0 + 16), ins[:3], rng.randint(40, 58), "escalate", ["funnel_account"], ins[:3] + o,
          "Many unrelated P2P senders, moved out to crypto", "escalate")

# E6 third-party loads to a crypto card (2)
for _ in range(2):
    st = s()
    c = customer("card", "Line cook", 2000, "Everyday spending", ["Payroll from restaurant employer."])
    background(c, st, 2100)
    k0 = rng.randint(10, 30)
    third = [cpy(person(), "individual", "United States", rng.choice(STATES), "Card loaded with a debit card in another person's name") for _ in range(3)]
    loads = [tx(c, day(st, k0 + i), rng.uniform(1800, 2900), "in", "card_load_debit", third[i % 3], "CARD LOAD") for i in range(5)]
    exch = cpy("Orbit Coin Exchange", "crypto_exchange", "Seychelles", "Victoria, Mahe, Seychelles", "Offshore exchange, not registered in the US")
    o = tx(c, day(st, k0 + 6), sum(t["amount_usd"] for t in txns if t["id"] in loads) * 0.96, "out", "card_to_exchange", exch, "CRYPTO")
    alert(c, "Card loads from multiple funding cards", day(st, k0 + 7), loads[:2], rng.randint(45, 62), "escalate", ["third_party_funding"],
          loads[:3] + [o], "Card funded by three other people's debit cards, sent to an offshore exchange", "escalate")

# E7 structuring split across two linked accounts (1)
st = s()
c1 = customer("card", "Cashier", 2200, "Everyday spending", ["ID verified."], state="NV")
c2 = customer("card", "Cashier", 2000, "Everyday spending", ["ID verified."], state="NV")
background(c1, st, 2200)
links.append({"customer_id": c1, "linked_customer_id": c2, "link": "same device ID and same residential address", "since": "2025-02-14"})
links.append({"customer_id": c2, "linked_customer_id": c1, "link": "same device ID and same residential address", "since": "2025-02-14"})
net = cpy("Retail cash load network", "network", "United States", "Network settlement account", "Cash loaded at retail stores")
k0 = 18
a = [tx(c1, day(st, k0), 9400, "in", "retail_cash_load", net, "CASH LOAD"), tx(c1, day(st, k0 + 2), 9650, "in", "retail_cash_load", net, "CASH LOAD")]
b = [tx(c2, day(st, k0 + 1), 9300, "in", "retail_cash_load", net, "CASH LOAD"), tx(c2, day(st, k0 + 3), 9800, "in", "retail_cash_load", net, "CASH LOAD")]
alert(c1, "Cash loads near reporting threshold", day(st, k0 + 4), a, 38, "escalate", ["structuring"], a + b,
      "Two near-threshold cash loads, plus two more on a linked account", "escalate")

# ---------------------------------------------------------------- confirm close (24)

# C1 payroll consistent with occupation; alert fired on round-dollar transfers (4)
for _ in range(4):
    st = s()
    c = customer(rng.choice(["remit", "gig"]), rng.choice(["Registered nurse", "Electrician", "Software tester", "Teacher"]), 7000,
                 "Salary deposits and transfers to own savings", ["Employer payroll verified at onboarding."])
    background(c, st, 6800)
    sav = cpy(customers[-1]["name"], "own_account", "United States", "Savings account at another US bank",
              "Account in the customer's own name; ownership confirmed by account verification")
    r = [tx(c, day(st, 15 + 14 * i), rng.choice([1000, 1500, 2000]), "out", "ach", sav, "TO SAVINGS") for i in range(3)]
    alert(c, "Round-dollar transfers", day(st, 45), r, rng.randint(30, 50), "close", ["consistent_with_profile"], r,
          "Round-dollar transfers to the customer's own savings", "close")

# C2 one-off large inbound from own account, explained in KYC notes (3)
for _ in range(3):
    st = s()
    nm = person()
    reason = rng.choice(["proceeds from the sale of a home", "an inheritance distribution", "a 401(k) rollover cash-out"])
    c = customer("remit", rng.choice(["Retired teacher", "Accountant", "Pharmacist"]), 4000, "Support parents in the Philippines",
                 [f"Customer called on {day(st, 10)} and said a large deposit from their own brokerage account was coming, {reason}; "
                  "statement provided and saved to the file."], name=nm)
    background(c, st, 3900)
    own = cpy(nm, "own_account", "United States", "Brokerage account at a US broker-dealer", "Account in the customer's own name; ownership confirmed")
    big = tx(c, day(st, 14), rng.uniform(85000, 160000), "in", "wire", own, "TRANSFER FROM BROKERAGE")
    fam = cpy("Remedios " + nm.split()[1], "individual", "Philippines", "Cebu City, Philippines", "Customer's mother (stated recipient)")
    tx(c, day(st, 20), rng.uniform(300, 600), "out", "remittance", fam, "FAMILY SUPPORT")
    alert(c, "Volume above expected profile", day(st, 15), [big], rng.randint(50, 66), "close", ["documented_source"], [big],
          "Large deposit from the customer's own brokerage, documented in KYC notes", "close")

# C3 namesakes of SDN entries: US companies with the same name, different country and registry (4)
LOOKALIKE = [
    ("Sierra Vista Trading LLC", "Tucson, AZ", "Landscaping stone and gravel supplier; Arizona LLC registered 2011"),
    ("Multi Well Trading Co", "Houston, TX", "Oilfield parts reseller; Texas corporation registered 2015"),
    ("Jin Xin Nuo Trading", "Flushing, NY", "Restaurant supply wholesaler; New York corporation registered 2018"),
    ("FMF General Trading LLC", "Paterson, NJ", "Produce and grocery wholesaler; New Jersey LLC registered 2016"),
]
for nm, city, note in LOOKALIKE:
    st = s()
    c = customer("remit", rng.choice(["Landscaper", "Small business owner", "Restaurant manager", "Grocery store owner"]), 9000,
                 "Pay US suppliers and family abroad", ["Sole proprietor; buys supplies from local wholesalers."], risk="medium")
    background(c, st, 8000)
    p = cpy(nm, "company", "United States", city, note)
    pays = [tx(c, day(st, 12 + 14 * i), rng.uniform(900, 3200), "out", "ach", p, f"INV {rng.randint(100, 999)}") for i in range(3)]
    alert(c, "Counterparty name screening", day(st, 13), pays[:1], rng.randint(55, 69), "close", ["sanctions_false_positive"], pays[:1],
          f"Domestic ACH to {nm} in {city}, which shares a name with an SDN entry abroad", "close")

# C4 remittances consistent with stated purpose (4)
for ctry, city, rel in [("Mexico", "Guadalajara", "sister"), ("Philippines", "Davao", "parents"), ("Guatemala", "Quetzaltenango", "wife"), ("India", "Pune", "father")]:
    st = s()
    c = customer("remit", rng.choice(["Construction worker", "Home health aide", "Restaurant cook", "Warehouse lead"]), 3500,
                 f"Send money to {rel} in {ctry}", [f"Stated recipient: {rel} in {city}, {ctry}."])
    background(c, st, 3400)
    fam = cpy(person(), "individual", ctry, f"{city}, {ctry}", f"Customer's {rel} (stated recipient)")
    r = [tx(c, day(st, 5 + 14 * i), rng.uniform(350, 800), "out", "remittance", fam, "FAMILY SUPPORT") for i in range(4)]
    alert(c, "Recurring transfers to foreign jurisdiction", day(st, 50), r[:2], rng.randint(25, 45), "close", ["consistent_with_profile"], r,
          f"Regular transfers to the customer's {rel} in {ctry}", "close")

# C5 gig worker with several declared platforms (3)
for _ in range(3):
    st = s()
    c = customer("gig", "Rideshare and delivery driver", 6500, "Receive payouts from rideshare and delivery platforms",
                 ["Declared three platforms at onboarding: RideCo, QuickDash Delivery and ParcelRun."])
    plats = [cpy(n, "platform", "United States", "Platform payout account", "Gig platform") for n in ["RideCo", "QuickDash Delivery", "ParcelRun"]]
    ids = []
    for k in range(0, 60, 2):
        ids.append(tx(c, day(st, k), rng.uniform(90, 260), "in", "platform_payout", plats[k % 3], "PAYOUT"))
    for k in range(1, 60, 5):
        tx(c, day(st, k), rng.uniform(30, 90), "out", "card", None, rng.choice(["FUEL", "CAR WASH", "PHONE"]))
    alert(c, "High count of incoming transfers", day(st, 40), ids[:4], rng.randint(30, 50), "close", ["consistent_with_profile"], ids[:4],
          "Many small payouts from three declared gig platforms", "close")

# C6 documented cash business, varied cash loads well under the threshold (3)
for biz in ["Food truck owner", "Mobile car detailer", "Hair salon owner"]:
    st = s()
    c = customer("card", biz, 12000, "Deposit business takings and buy supplies",
                 [f"{biz}; cash-intensive business declared at onboarding; business license on file."], risk="medium")
    net = cpy("Retail cash load network", "network", "United States", "Network settlement account", "Cash loaded at retail stores")
    ids = [tx(c, day(st, 3 + 4 * i), rng.uniform(1100, 3400), "in", "retail_cash_load", net, "CASH LOAD") for i in range(12)]
    sup = cpy(rng.choice(["Restaurant Depot", "Detail Supply Co", "Salon Centric"]), "company", "United States", "US supplier", "Trade supplier")
    for i in range(6):
        tx(c, day(st, 6 + 8 * i), rng.uniform(800, 2400), "out", "card", sup, "SUPPLIES")
    alert(c, "Frequent cash loads", day(st, 30), ids[:3], rng.randint(35, 55), "close", ["consistent_with_profile"], ids[:3],
          "Regular cash loads from a declared cash business, none near $10,000", "close")

# C7 crypto card loaded from the customer's own exchange account (3)
for _ in range(3):
    st = s()
    nm = person()
    c = customer("card", rng.choice(["Product designer", "Dentist", "Mechanical engineer"]), 9000, "Spend crypto holdings", [
        "Exchange account ownership verified by linked-account check."], name=nm)
    background(c, st, 8600)
    ex = cpy(f"Northpeak Digital Exchange (account of {nm})", "own_account", "United States", "Exchange account in customer's name",
             "Customer's own exchange account; ownership verified")
    ids = [tx(c, day(st, 9 + 10 * i), rng.uniform(2500, 6500), "in", "exchange_to_card", ex, "CARD LOAD") for i in range(4)]
    alert(c, "Crypto-funded card loads", day(st, 32), ids[:2], rng.randint(40, 60), "close", ["consistent_with_profile"], ids[:2],
          "Card loads from the customer's own verified exchange account", "close")


def main() -> None:
    BANK.mkdir(parents=True, exist_ok=True)
    order = list(range(len(cases)))
    rng.shuffle(order)
    truth_sdn = {c["id"]: c.pop("_truth_sdn") for c in cpys if "_truth_sdn" in c}
    files = {"customers": customers, "transactions": txns, "counterparties": cpys, "alerts": [alerts[i] for i in order], "links": links}
    for name, rows in files.items():
        (BANK / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (ROOT / "data" / "eval_cases.jsonl").write_text("".join(json.dumps(cases[i]) + "\n" for i in order), encoding="utf-8")
    (BANK / "answer_key_sdn.json").write_text(json.dumps(truth_sdn, indent=1) + "\n")
    esc = sum(c["expected"]["disposition"] == "escalate" for c in cases)
    print(f"{len(customers)} customers, {len(txns)} transactions, {len(cpys)} counterparties, {len(alerts)} alerts ({esc} escalate)")


if __name__ == "__main__":
    main()
