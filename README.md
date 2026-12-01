# alert-lookback-agent

[![ci](https://github.com/pg2342-hub/alert-lookback-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/pg2342-hub/alert-lookback-agent/actions/workflows/ci.yml)

**Demo: https://pranavgudise.dev/alert-lookback-agent/**

A sponsor bank's automated triage closed transaction monitoring alerts that nobody looked at, and now those alerts have to be checked again. This agent works each one the way an investigator would. It pulls the alert, the KYC profile, every transaction in the review window, the counterparties, linked accounts and the OFAC SDN list. Then it either confirms the close or escalates with a case narrative in which every sentence cites the records behind it.

The model proposes and code decides. A narrative that cites a record the agent never pulled, a transaction that does not exist, or a dollar figure no cited record supports can never close an alert, and it goes to an analyst instead. A counterparty that matches an SDN entry by name and country is escalated whatever the model said.

## Results

Forty closed alerts, three runs each, graded by [golive-gate](https://pypi.org/project/golive-gate/). The gate needs 37 of 40 right on every run and no alert left closed that needed an investigation.

| Setup | Right per run | Missed escalations | Gate |
|---|---|---|---|
| Claude investigates (claude-opus-5-5) | 40, 39, 38 of 40 | 0 | go |
| Look-back rules | 22 of 40 each run | 2 | no-go |
| Production auto-close | 17 of 40 each run | 16 | no-go |

The three Claude misses were caught by the guardrails. Two closes cited a figure or a transaction id no record supports, so they went to an analyst instead of closing. One correct escalation stated a dollar figure it could not back. Cost was a mean of $0.108 and a median of 16 seconds per alert over 120 recorded investigations, at list price.

The first recorded run made the right call on all 40 alerts, but 10 narratives failed the citation check as first written, mostly monthly subtotals of cited transactions. The check now accepts subtotals and figures an earlier sentence already supported, and the prompt asks for totals to cite their transactions. That run is kept in `runs/first_run`.

## What is in here

| Path | What it does |
|---|---|
| `lookback/bank.py` | The bank's records and the six tools the agent can call |
| `lookback/investigator.py` | The Claude tool-use loop and the `submit_decision` tool |
| `lookback/guard.py` | Citation and dollar-figure checks, the sanctions rule, and the final decision |
| `lookback/baselines.py` | Production auto-close and threshold rules, for comparison |
| `procedures/lookback_sop.md` | The written look-back procedure the agent follows |
| `kit/` | POC in a day: load a monitoring vendor's CSV export, propose a column mapping, validate rows, and run on the alerts that are ready |
| `golive.yml`, `gate.yml`, `checks.py` | The eval set, gate and checks |
| `runs/claude/` | The recorded live runs, replayed offline in CI through the same guardrails |

## Run it

Python 3.12.

```
pip install -r requirements.txt
pytest -q
golive run golive.yml --agent agent:rules_agent --out reports/rules
golive run golive.yml --agent agent:claude_replay --out reports/claude      # recorded runs, no key
ANTHROPIC_API_KEY=... golive run golive.yml --agent agent:claude_agent --runs 1 --out reports/live
```

POC in a day, on the sample vendor export:

```
python -m kit.loader data/prospect_export --out out                            # first load: what blocks
python -m kit.loader data/prospect_export --out out --mapping data/prospect_export/mapping_fix.yml
python -m kit.run_poc out/
```

## Data

The bank, its 41 customers, transactions, counterparties and 40 alerts are invented, as are the procedure and the answer key. Sanctions screening uses a snapshot of the real OFAC SDN list (2026-11-24). Three counterparties are real listed companies under their listed names and addresses, and four invented US companies share a name with a listed one.
