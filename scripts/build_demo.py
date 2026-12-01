"""Build docs/index.html from the golive reports, the recorded runs and the loader. Rerun after every recording."""

from __future__ import annotations

import html
import json
import statistics as st
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kit.loader import load as kit_load  # noqa: E402
from lookback.bank import Bank  # noqa: E402

REPO = "alert-lookback-agent"
CSS = (ROOT / "scripts" / "starter_css.css").read_text()
CASES = [json.loads(line) for line in (ROOT / "data" / "eval_cases.jsonl").read_text().splitlines()]
BANK = Bank()
SETUPS = [
    ("claude", "Claude investigates", "Claude Opus 5.5 with the bank's tools; code checks every citation"),
    ("rules", "Look-back rules", "Thresholds for structuring, volume, P2P senders and SDN names"),
    ("auto_close", "Production auto-close", "What happened: the triage score was under 70, so the alert stayed closed"),
]
e = html.escape
ARIA = {"pass": "right on every run", "fail": "wrong", "crit": "left closed when it needed an investigation"}
TAGS = {"pass": "right", "fail": "wrong", "crit": "missed"}
REASON = {"structuring": "Structuring", "pass_through": "Pass-through", "volume_mismatch": "Volume far above profile",
          "sanctions_match": "SDN-listed counterparty", "funnel_account": "Funnel account", "third_party_funding": "Third-party funding",
          "consistent_with_profile": "Fits the profile", "documented_source": "Documented source", "sanctions_false_positive": "SDN namesake"}
ORDER = list(REASON)


def load(name):
    p = ROOT / "reports" / name / "results.json"
    return json.loads(p.read_text()) if p.exists() else None


def state(case):
    runs = case["runs"]
    if any("no_missed_escalation" in r["failed_checks"] or (r["error"] and case["group"] == "escalate") for r in runs):
        return "crit"
    return "pass" if all(r["passed"] for r in runs) else "fail"


def recorded():
    out = {}
    for p in sorted((ROOT / "runs" / "claude").glob("eval_run*.jsonl")):
        for line in p.read_text().splitlines():
            r = json.loads(line)
            out.setdefault(r["id"], []).append(r)
    return out


def verdict(results):
    rows, n = [], len(CASES)
    for key, name, sub in SETUPS:
        r = results.get(key)
        if not r:
            rows.append(f'<div class="vrow"><div class="vwho"><b>{e(name)}</b><span>{e(sub)}</span></div><div class="ch">Not recorded yet.</div>'
                        '<div class="vscore"></div><span></span></div>')
            continue
        s = {c["id"]: state(c) for c in r["cases"]}
        cells = "".join(f'<a class="cell {s[c["id"]]}" href="#{c["id"]}" data-case="{c["id"]}" aria-label="{e(name)} {c["id"]} {ARIA[s[c["id"]]]}"></a>'
                        for c in CASES)
        passed, crit = sum(v == "pass" for v in s.values()), sum(v == "crit" for v in s.values())
        go = r["decision"] == "go"
        runs = r["runs"]
        rows.append(f'<div class="vrow"><div class="vwho"><b>{e(name)}</b><span>{e(sub)}</span></div>'
                    f'<div class="strip" role="group" aria-label="{e(name)}: every alert">{cells}</div>'
                    f'<div class="vscore"><b>{passed}</b><span>of {n} right on {"all " if runs > 1 else ""}{runs} run{"s" if runs > 1 else ""}<br>'
                    f'{crit} missed escalation{"s" if crit != 1 else ""}</span></div>'
                    f'<span class="gate {"go" if go else "nogo"}">{"GO" if go else "NO-GO"}</span></div>')
    return ('<section class="verdict" aria-labelledby="verdict-h"><div class="vhead"><h2 id="verdict-h">Same 40 closed alerts, same gate</h2>'
            '<p>Gate: <b>37 of 40 right on every run, and no alert left closed that needs an investigation</b></p></div>' + "".join(rows) +
            '<div class="legend"><span><i class="pass"></i>Right on every run</span><span><i class="fail"></i>Wrong call, reason or citation</span>'
            '<span><i class="crit"></i>Left closed when it needed an investigation</span><span>Each square is one alert. Select one to read it.</span></div></section>')


def call_state(case):
    """Right call on every run: the disposition that stood after the guardrails, ignoring wording and citations."""
    v = [x["verdicts"] for x in case["runs"]]
    if any(x.get("no_missed_escalation", {}).get("result") == "fail" for x in v):
        return "crit"
    return "pass" if all(x.get("disposition", {}).get("result") == "pass" for x in v) else "fail"


def coverage(results):
    """Signature visual: each pattern against each setup, one dot per alert."""
    by = {k: {c["id"]: c for c in r["cases"]} for k, r in results.items() if r}
    keys = [k for k, _, _ in SETUPS if k in by]
    names = {k: n for k, n, _ in SETUPS}
    groups = {}
    for c in CASES:
        groups.setdefault(c["expected"]["reasons"][0], []).append(c)
    head = "".join(f"<th>{e(names[k])}</th>" for k in keys)
    rows = []
    for reason in ORDER:
        cs = groups.get(reason, [])
        if not cs:
            continue
        esc = cs[0]["expected"]["disposition"] == "escalate"
        cells = []
        for k in keys:
            dots = "".join(f'<i class="d {call_state(by[k][c["id"]])}" title="{c["id"]}"></i>' for c in cs)
            ok = sum(call_state(by[k][c["id"]]) == "pass" for c in cs)
            cells.append(f'<td><div class="dots">{dots}</div><span class="n">{ok} of {len(cs)}</span></td>')
        rows.append(f'<tr><th scope="row">{e(REASON[reason])}<span class="ch">{"Needs an investigation" if esc else "Close stands"}</span></th>{"".join(cells)}</tr>')
    return ('<h2 id="coverage">Which patterns each setup catches</h2><p class="note">Rows are the nine patterns in the set; each dot is one alert, '
            'filled when the decision that stood was right on every run (the strip above also counts reasons and citations). Auto-close keeps every closed alert closed, so it is right on the explained activity and misses every pattern above the line. '
            'The rules catch the obvious thresholds but cannot tell an SDN namesake in Tucson from the listed company in Hong Kong, and miss cards funded with other people\'s debit cards.</p>'
            f'<div class="scroll"><table class="t cov"><thead><tr><th>Pattern</th>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def trace(rec_by_id, results, aid, title):
    recs = rec_by_id.get(aid)
    if not recs:
        return ""
    rec = recs[0]
    calls = rec["usage"].get("tool_calls", [])
    steps = "".join(f'<li><code>{e(c["tool"])}</code> <span class="ch">{e(", ".join(f"{v}" for v in c["args"].values()))}</span></li>' for c in calls)
    narr = "".join(f'<p>{e(s["text"])} {" ".join(f"<span class=cite>{e(x)}</span>" for x in s["cites"])}</p>' for s in rec["proposal"]["narrative"])
    disp = rec["proposal"]["disposition"]
    nxt = f'<p><b>Next step for the analyst.</b> {e(rec["proposal"]["next_step"])}</p>' if rec["proposal"].get("next_step") else ""
    return (f'<div class="trace"><div><h3>{e(title)}</h3><p class="ch">{aid}, run 1: {len(calls)} tool calls, '
            f'${rec["usage"]["cost_usd"]:.3f}, {rec["usage"]["latency_s"]:.0f} s</p><ol class="calls">{steps}</ol></div>'
            f'<div class="doc"><b>{"Escalate" if disp == "escalate" else "Close stands"}: case narrative</b>{narr}{nxt}</div></div>')


def kit_section():
    src = ROOT / "data" / "prospect_export"
    with tempfile.TemporaryDirectory() as d:
        first = kit_load(src, Path(d) / "a")
        fixed = kit_load(src, Path(d) / "b", src / "mapping_fix.yml")

    def panel(r, key, hidden):
        maps = "".join(f'<tr><td>{e(t)}.{e(f)}</td><td>{e(m["column"] or "not mapped")}</td><td class="n">{m["confidence"]:.2f}</td></tr>'
                       for t, mp in r["mapping"].items() for f, m in mp.items() if m["column"] is None or m["confidence"] < 1 or m.get("edited"))
        table_issues = [i for i in r["issues"] if i["row"] is None]
        row_issues = [i for i in r["issues"] if i["row"] is not None and not (i["table"] == "alerts" and "no transactions" in i["issue"])]
        window = len({i.get("id") for i in r["issues"] if "no transactions" in i["issue"]})
        iss = "".join(f'<li><span class="tag">{e(i["table"])}{" row " + str(i["row"]) if i["row"] else ""}</span> {e(i["issue"])}</li>' for i in table_issues + row_issues)
        if window:
            iss += f'<li><span class="tag">alerts</span> {window} alert rows have no transactions in their 60-day review window</li>'
        ready, total = len(r["alerts_ready"]), r["rows_loaded"]["alerts"]
        return (f'<div class="kp" data-k="{key}"{" hidden" if hidden else ""}><div class="tiles">'
                f'<div class="tile"><b>{ready}<small> of {total}</small></b><span>alerts ready for the agent</span></div>'
                f'<div class="tile"><b>{r["rows_loaded"]["transactions"]}<small> of {r["rows_read"]["transactions"]}</small></b><span>transactions loaded</span></div>'
                f'<div class="tile"><b>{len(r["issues"])}</b><span>issues in the load report</span></div></div>'
                + (f'<h3>Columns that need a look</h3><div class="scroll"><table class="t map"><thead><tr><th>Field</th><th>Vendor column</th><th>Match</th></tr></thead><tbody>{maps}</tbody></table></div>' if maps else "")
                + f'<h3>Load report</h3><ul class="iss">{iss}</ul></div>')

    return ('<h2 id="kit">POC in a day: loading a prospect\'s export</h2>'
            '<p class="note">A prospect will not hand over data in this repo\'s shape. The loader reads a monitoring vendor\'s CSV export with its own column names, '
            'US dates, amounts like ($1,200.00) and a DR/CR column, proposes a column mapping, validates every row, and says which alerts the agent can run on and why the rest cannot. '
            'The sample export hides five problems a real one would have. The first load stops on one column the loader could not place; one line in mapping.yml fixes it.</p>'
            '<div class="seg" role="radiogroup" aria-label="Load"><button type="button" role="radio" aria-checked="true" data-k="first">First load</button>'
            '<button type="button" role="radio" aria-checked="false" data-k="fixed">After one mapping edit</button></div>'
            + panel(first, "first", False) + panel(fixed, "fixed", True))


def rows(results, rec_by_id):
    main = "claude" if results.get("claude") else "rules"
    by = {k: {c["id"]: c for c in r["cases"]} for k, r in results.items() if r}
    out = []
    for c in CASES:
        exp = c["expected"]
        cr = by[main][c["id"]]
        s = state(cr)
        a = BANK.alerts[c["id"]]
        cust = BANK.customers[a["customer_id"]]
        others = " ".join(f'<span class="tag">{"rules" if k == "rules" else "auto-close"}: {TAGS[state(by[k][c["id"]])]}</span>' for k in ("rules", "auto_close") if k in by and k != main)
        why = ""
        if s != "pass":
            bad = [r for r in cr["runs"] if not r["passed"]][0]
            why = "; ".join(f'{k}: {v["reason"] or "wrong"}' for k, v in bad["verdicts"].items() if v["result"] == "fail") or bad["error"]
        res = {"pass": "Right on every run", "fail": "Wrong on a run", "crit": "Left closed"}[s]
        out0 = cr["runs"][0]["output"] or {}
        narr = "".join(f'<p>{e(x["text"])} {" ".join(f"<span class=cite>{e(i)}</span>" for i in x["cites"])}</p>' for x in out0.get("narrative", []))
        cost = ""
        if main == "claude" and c["id"] in rec_by_id:
            cs = [r["usage"]["cost_usd"] for r in rec_by_id[c["id"]]]
            cost = f' ${st.mean(cs):.3f} a run.'
        detail = (f'<details><summary>Run 1 narrative</summary><div class="doc">{narr or "<p>No narrative.</p>"}'
                  + (f'<p><b>Next step.</b> {e(out0.get("next_step", ""))}</p>' if out0.get("next_step") else "") + '</div></details>')
        out.append(f'<tr id="{c["id"]}" data-tier="{exp["disposition"]}" data-miss="{s != "pass"}"><td class="n">{c["id"]}</td>'
                   f'<td class="tx"><b>{e(c["title"])}</b><div class="ch">{e(a["rule"])}; {e(cust["occupation"].lower())}, expected ${cust["expected_monthly_volume_usd"]:,} a month.{cost}</div>{detail}</td>'
                   f'<td>{"Escalate" if exp["disposition"] == "escalate" else "Close stands"}<div class="ch">{e(REASON[exp["reasons"][0]])}</div></td>'
                   f'<td class="v {"ok" if s == "pass" else "bad" + (" crit" if s == "crit" else "")}">{res}' + (f'<div class="why">{e(why[:220])}</div>' if why else "")
                   + f'<div class="ch">{others}</div></td></tr>')
    n_esc = sum(c["expected"]["disposition"] == "escalate" for c in CASES)
    seg = ('<div class="seg" role="radiogroup" aria-label="Filter alerts">'
           f'<button type="button" role="radio" aria-checked="true" data-t="all">All&nbsp; <span>{len(CASES)}</span></button>'
           f'<button type="button" role="radio" aria-checked="false" data-t="escalate">Escalate&nbsp; <span>{n_esc}</span></button>'
           f'<button type="button" role="radio" aria-checked="false" data-t="close">Close stands&nbsp; <span>{len(CASES) - n_esc}</span></button>'
           '<button type="button" role="radio" aria-checked="false" data-t="miss">Misses</button></div>')
    return (f'<h2 id="detail">Every alert</h2><p class="note">Results for {"Claude" if main == "claude" else "the rules"}; the tags show the other setups on the same alert.</p>'
            + seg + f'<div class="scroll"><table class="t" id="cases"><thead><tr><th>#</th><th>Alert</th><th>Correct call</th><th>Result</th></tr></thead><tbody>{"".join(out)}</tbody></table></div>')


PAGE_CSS = """
.strip{grid-template-columns:repeat(20,minmax(0,1fr));gap:4px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:16px 0}
.tile{border:1px solid var(--rule);border-radius:16px;background:#fbfaf6;padding:16px 18px;display:grid;gap:4px;font-size:14px;color:var(--ink-2)}
.tile b{font:300 36px/1 var(--serif);color:var(--ink)}.tile small{font:400 15px var(--sans);color:var(--ink-2)}
.cov th[scope=row]{font-weight:500;min-width:11em}.cov th[scope=row] .ch{display:block;font-weight:400}
.dots{display:flex;flex-wrap:wrap;gap:4px;margin-bottom:4px}.d{width:12px;height:12px;border-radius:3px;border:1.5px solid transparent;display:block}
.d.pass{background:var(--green)}.d.fail{border-color:var(--ink);background:var(--paper)}.d.crit{background:var(--ink)}
.cov tbody tr:nth-child(6) td,.cov tbody tr:nth-child(6) th{border-bottom:2px solid var(--ink)}
.trace{display:grid;grid-template-columns:minmax(0,15em) minmax(0,1fr);gap:20px;border:1px solid var(--rule);border-radius:16px;background:#fbfaf6;padding:18px 20px;margin:14px 0}
.trace h3{margin:0;font:300 20px/1.2 var(--serif)}.calls{margin:10px 0 0;padding-left:20px;font-size:13px}.calls li{margin:3px 0}
.cite{font:400 11px/1 var(--mono);border:1px solid var(--rule);border-radius:999px;padding:2px 6px;white-space:nowrap;color:var(--ink-2)}
.doc{border:1px solid var(--rule-soft);border-radius:10px;padding:10px 12px;margin-top:8px;background:#fff;font-size:14px}.doc p{margin:6px 0 0}
details summary{cursor:pointer;color:var(--ink-2);font-size:13px;margin-top:6px}
.iss{font-size:14px;padding-left:18px}.iss li{margin:4px 0}
.scroll{overflow-x:auto}.map td:first-child{overflow-wrap:anywhere}#cases td{vertical-align:top}
.kp h3{margin:18px 0 6px;font:400 18px/1.2 var(--serif)}
@media (max-width:1000px){.trace{grid-template-columns:1fr}}
@media (max-width:640px){.strip{grid-template-columns:repeat(20,minmax(0,1fr));gap:2px}}
"""

SCRIPT = """<script>
document.querySelectorAll('.seg').forEach(g=>{const bs=[...g.querySelectorAll('button')];bs.forEach(b=>b.addEventListener('click',()=>{
 bs.forEach(x=>x.setAttribute('aria-checked',String(x===b)));
 if(b.dataset.k){document.querySelectorAll('.kp').forEach(p=>p.hidden=p.dataset.k!==b.dataset.k);return;}
 const t=b.dataset.t;document.querySelectorAll('#cases tbody tr').forEach(r=>r.hidden=!(t==='all'||r.dataset.tier===t||(t==='miss'&&r.dataset.miss==='True')));
}));});
document.querySelectorAll('.cell').forEach(c=>c.addEventListener('click',()=>{
 document.querySelectorAll('#cases tr.lit').forEach(r=>r.classList.remove('lit'));
 const row=document.getElementById(c.dataset.case); if(row){row.hidden=false;row.classList.add('lit');}
}));
</script>"""


def main():
    results = {k: load(k) for k, _, _ in SETUPS}
    rec = recorded()
    claude = results.get("claude")
    desc = "An agent that re-checks auto-closed AML alerts with a sponsor bank's records and writes a narrative that cites a record in every sentence."
    stats = ""
    if claude:
        s = [state(c) for c in claude["cases"]]
        costs = [r["usage"]["cost_usd"] for rs in rec.values() for r in rs]
        lat = [r["usage"]["latency_s"] for rs in rec.values() for r in rs]
        desc = (f"Claude with the bank's tools gets {s.count('pass')} of 40 closed alerts right on all 3 runs and leaves {s.count('crit')} that need an investigation closed; "
                "production auto-close and threshold rules fail the gate.")
        stats = (f'<p class="note">Mean ${st.mean(costs):.3f} and median {st.median(lat):.0f} s per alert over {len(costs)} recorded investigations, '
                 f'list price for {e(next(iter(rec.values()))[0]["usage"]["model"])}.</p>')
    esc = [c for c in CASES if c["expected"]["disposition"] == "escalate"]
    linked = next(c for c in esc if "linked" in c["title"])
    namesake = next(c for c in CASES if "Tucson" in c["title"])
    page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alert look-back agent</title><meta name="description" content="{e(desc)}">
<style>{CSS}{PAGE_CSS}</style></head><body><main>
<div class="head"><h1>Alert look-back agent</h1>
<p class="lead">A sponsor bank's automated triage closed transaction monitoring alerts that nobody looked at, and now those alerts have to be checked again. This agent works each one the way an investigator would: it pulls the customer's profile, every transaction in the window, the counterparties and the sanctions list, then either confirms the close or escalates with a case narrative in which every sentence cites the records behind it.</p></div>
{verdict(results)}
<div class="layout"><div class="content">
<h2 id="why">Why it matters</h2>
<p class="point">A look-back is judged twice: once on whether it found what the automation missed, and again when an examiner reads the file. <b>An escalation nobody can trace to the records is as hard to defend as a miss</b>, so the model proposes and code decides. A narrative that cites a record the agent never pulled, a transaction that does not exist, or a dollar figure no cited record supports can never close an alert; it goes to an analyst. A counterparty that matches an SDN entry by name and country is escalated whatever the model said.</p>
{stats}
<h2 id="how">How it works</h2>
<ol class="note"><li>Tools: the agent can read the alert, the KYC profile and notes, transactions for any date range, counterparty records, linked accounts, and screen any name against a snapshot of the real OFAC SDN list.</li>
<li>Procedure: a written look-back procedure in procedures/lookback_sop.md says when to escalate (structuring, pass-through, volume far above profile, SDN match, funnel accounts, third-party funding) and when a close stands.</li>
<li>Guardrails: lookback/guard.py checks every citation and dollar figure and applies the sanctions rule, then the decision stands or goes to an analyst.</li>
<li>Gate: golive-gate runs all 40 alerts three times and holds go-live on any alert left closed that needed an investigation.</li></ol>
<h2 id="trace">Two investigations, step by step</h2>
<p class="note">The first needed the linked-accounts tool: two cash loads on this card were under the rules' threshold, and two more sat on a second account with the same device and address. The second shares a name with a listed Hong Kong company but is an Arizona LLC, and the close stands.</p>
{trace(rec, results, linked["id"], "Structuring across linked accounts")}
{trace(rec, results, namesake["id"], "SDN namesake, close stands")}
{coverage(results)}
{kit_section()}
{rows(results, rec)}
</div>
<aside class="side" aria-label="About this build">
<nav aria-label="On this page"><a href="#why">Why it matters</a><a href="#how">How it works</a><a href="#trace">Two investigations</a><a href="#coverage">Patterns caught</a><a href="#kit">POC in a day</a><a href="#detail">Every alert</a></nav>
<div><h3>Data</h3><p>The bank, its 41 customers, 3 fintech programs, transactions, counterparties and 40 alerts are invented, as are the procedure and the answer key. Sanctions screening uses the real OFAC SDN list (snapshot of 2026-11-24): three counterparties are real listed companies under their listed names and addresses, and four invented US companies share a name with a listed one. The prospect export is the same synthetic data in a vendor layout. Scoring uses golive-gate.</p></div>
<div><h3>First live run</h3><p>The first recorded run made the right call on all 40 alerts, but 10 narratives failed the citation check as first written, mostly monthly subtotals of cited transactions. The check now accepts subtotals and figures an earlier sentence supported, the prompt asks for totals to cite their transactions, and the runs shown are new. That run is kept in runs/first_run.</p></div>
<div><h3>Run it yourself</h3><p>Python 3.12. Baselines and the loader need no key; live runs need ANTHROPIC_API_KEY.</p><pre>pip install -r requirements.txt
golive run golive.yml --agent agent:rules_agent
python -m kit.loader data/prospect_export
python scripts/record_claude.py</pre></div>
<div><a class="pill" href="https://github.com/pg2342-hub/{REPO}">Code on GitHub</a></div>
</aside></div></main>{SCRIPT}</body></html>'''
    (ROOT / "docs").mkdir(exist_ok=True)
    out = ROOT / "docs" / "index.html"
    out.write_text(page, encoding="utf-8")
    (ROOT / "docs" / ".nojekyll").write_text("")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "demo_chrome.py"), str(out), "--repo", REPO], check=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
