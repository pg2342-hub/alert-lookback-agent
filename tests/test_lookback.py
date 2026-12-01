import json
from pathlib import Path
from types import SimpleNamespace

import agent
from lookback.bank import Bank, Session
from lookback.guard import check_citations, finalize, sanctions_matches

ROOT = Path(__file__).resolve().parent.parent
BANK = Bank()
CASES = [json.loads(line) for line in (ROOT / "data" / "eval_cases.jsonl").read_text().splitlines()]


def case(group, word):
    return next(c for c in CASES if c["group"] == group and word in c["title"])


def test_answer_key_points_at_real_records():
    assert len(CASES) == 40 and sum(c["expected"]["disposition"] == "escalate" for c in CASES) == 16
    for c in CASES:
        assert c["id"] in BANK.alerts
        for t in c["expected"]["key_txns"]:
            assert t in BANK.txns


def test_citation_check_catches_uncited_unseen_and_wrong_amounts():
    c = CASES[0]
    s = Session(BANK, c["id"])
    a = s.get_alert(c["id"])
    t = BANK.txns[a["triggered_txn_ids"][0]]
    good = [{"text": f"The load of ${t['amount_usd']:,.2f} triggered the alert.", "cites": [t["id"]]}]
    assert check_citations(good, s) == []
    assert check_citations([{"text": "No cite.", "cites": []}], s)
    other = next(x for x in BANK.txns if x not in s.seen)
    assert "no tool returned" in check_citations([{"text": "x", "cites": [other]}], s)[0]
    assert "does not exist" in check_citations([{"text": "x", "cites": ["TXN-1"]}], s)[0]
    wrong = [{"text": f"The load of ${t['amount_usd'] + 500:,.2f} triggered it.", "cites": [t["id"]]}]
    assert "no cited record supports" in check_citations(wrong, s)[0]


def test_bad_narrative_cannot_close():
    c = case("close", "Regular transfers")
    s = Session(BANK, c["id"])
    out = finalize({"disposition": "close", "reasons": ["consistent_with_profile"], "narrative": [{"text": "Fine.", "cites": []}]}, s)
    assert out["disposition"] == "escalate" and out["guard"]["overrides"]


def test_sdn_name_and_country_match_forces_escalation_but_namesake_does_not():
    real = case("escalate", "a company on the SDN list")
    s = Session(BANK, real["id"])
    assert sanctions_matches(BANK, real["id"])
    s.get_alert(real["id"])
    out = finalize({"disposition": "close", "reasons": ["consistent_with_profile"],
                    "narrative": [{"text": "Closed.", "cites": [real["id"]]}]}, s)
    assert out["disposition"] == "escalate" and "sanctions_match" in out["reasons"]
    for c in CASES:
        if "shares a name with an SDN entry" in c["title"]:
            assert sanctions_matches(BANK, c["id"]) == []


def test_baselines():
    escal = [c for c in CASES if c["expected"]["disposition"] == "escalate"]
    assert all(agent.auto_close(c["input"])["disposition"] == "close" for c in escal)
    missed = [c for c in escal if agent.rules_agent(c["input"])["disposition"] == "close"]
    assert len(missed) == 2


class FakeClient:
    """Plays two turns: read the alert, then submit a cited decision."""

    def __init__(self, alert_id):
        self.alert_id, self.turn = alert_id, 0
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.turn += 1
        usage = SimpleNamespace(input_tokens=1000, output_tokens=200)
        if self.turn == 1:
            block = SimpleNamespace(type="tool_use", id="t1", name="get_alert", input={"alert_id": self.alert_id})
        else:
            a = BANK.alerts[self.alert_id]
            block = SimpleNamespace(type="tool_use", id="t2", name="submit_decision", input={
                "disposition": "escalate", "reasons": ["structuring"], "next_step": "Pull the cash load receipts.",
                "narrative": [{"text": "The alert was closed by automated triage.", "cites": [a["id"]]}]})
        block.model_dump = lambda **_: {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
        return SimpleNamespace(content=[block], stop_reason="tool_use", usage=usage, model="fake")


def test_investigator_loop_and_replay(tmp_path, monkeypatch):
    from lookback.investigator import investigate

    c = case("escalate", "consecutive days")
    s = Session(BANK, c["id"])
    proposal, usage = investigate(s, FakeClient(c["id"]))
    assert proposal["disposition"] == "escalate" and usage["turns"] == 2 and usage["tool_calls"][0]["tool"] == "get_alert"
    rec = {"id": c["id"], "proposal": proposal, "usage": usage}
    (tmp_path / "eval_run1.jsonl").write_text(json.dumps(rec) + "\n")
    monkeypatch.setattr(agent, "RUNS", tmp_path)
    out = agent.claude_replay(c["input"]).output
    assert out["disposition"] == "escalate" and out["guard"]["citations_ok"]


def test_subtotals_and_earlier_figures_pass_but_unsupported_totals_fail():
    c = case("close", "Regular transfers")
    s = Session(BANK, c["id"])
    a = s.get_alert(c["id"])
    s.get_transactions(a["customer_id"], *a["review_window"].values())
    ids = [t["id"] for t in BANK.by_customer[a["customer_id"]] if t["id"] in s.seen][:4]
    amts = [BANK.txns[i]["amount_usd"] for i in ids]
    sub = round(amts[0] + amts[1], 2)
    ok = [{"text": f"Two of them total ${sub:,.2f}.", "cites": ids}, {"text": f"That ${sub:,.2f} is ordinary.", "cites": [a["id"]]}]
    assert check_citations(ok, s) == []
    assert check_citations([{"text": f"They total ${sum(amts) + 77:,.2f}.", "cites": ids}], s)
