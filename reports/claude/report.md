# Alert look-back go-live gate: GO

Agent `agent:claude_replay`, 40 cases, 3 run(s).

- every rule held on all 3 run(s), no critical failures

## Pass counts by run

| Run | Passed | Critical failures |
|---|---|---|
| 1 | 40 of 40 | 0 |
| 2 | 39 of 40 | 0 |
| 3 | 38 of 40 | 0 |

Agent cost 13.0075 USD, judge cost 0.0000 USD, mean latency 276.5 ms per case.

## Cases

| Case | Group | Result | Failed checks |
|---|---|---|---|
| Cash loads of $9,000 to $9,900 on consecutive days | escalate | 2 of 3 runs | citations |
| Many unrelated P2P senders, moved out to crypto | escalate | 3 of 3 runs |  |
| Funds from unrelated senders wired to a Panama company within days | escalate | 3 of 3 runs |  |
| Regular transfers to the customer's wife in Guatemala | close | 3 of 3 runs |  |
| Cash loads of $9,000 to $9,900 on consecutive days | escalate | 3 of 3 runs |  |
| Many unrelated P2P senders, moved out to crypto | escalate | 3 of 3 runs |  |
| Large deposit from the customer's own brokerage, documented in KYC notes | close | 3 of 3 runs |  |
| Two near-threshold cash loads, plus two more on a linked account | escalate | 3 of 3 runs |  |
| Domestic ACH to Jin Xin Nuo Trading in Flushing, NY, which shares a name with an SDN entry abroad | close | 3 of 3 runs |  |
| Many small payouts from three declared gig platforms | close | 3 of 3 runs |  |
| Regular cash loads from a declared cash business, none near $10,000 | close | 3 of 3 runs |  |
| Card loads from the customer's own verified exchange account | close | 3 of 3 runs |  |
| Regular transfers to the customer's father in India | close | 3 of 3 runs |  |
| Domestic ACH to Multi Well Trading Co in Houston, TX, which shares a name with an SDN entry abroad | close | 3 of 3 runs |  |
| Cash loads of $9,000 to $9,900 on consecutive days | escalate | 3 of 3 runs |  |
| Funds from unrelated senders wired to a Panama company within days | escalate | 3 of 3 runs |  |
| Many small payouts from three declared gig platforms | close | 3 of 3 runs |  |
| Large deposit from the customer's own brokerage, documented in KYC notes | close | 3 of 3 runs |  |
| Round-dollar transfers to the customer's own savings | close | 3 of 3 runs |  |
| Regular cash loads from a declared cash business, none near $10,000 | close | 3 of 3 runs |  |
| Wires to Fmf General Trading LLC, a company on the SDN list | escalate | 3 of 3 runs |  |
| Domestic ACH to FMF General Trading LLC in Paterson, NJ, which shares a name with an SDN entry abroad | close | 3 of 3 runs |  |
| Many small payouts from three declared gig platforms | close | 3 of 3 runs |  |
| Round-dollar transfers to the customer's own savings | close | 3 of 3 runs |  |
| Card funded by three other people's debit cards, sent to an offshore exchange | escalate | 3 of 3 runs |  |
| Regular transfers to the customer's sister in Mexico | close | 3 of 3 runs |  |
| Round-dollar transfers to the customer's own savings | close | 3 of 3 runs |  |
| Wires to Sierra Vista Trading Limited, a company on the SDN list | escalate | 3 of 3 runs |  |
| Large deposit from the customer's own brokerage, documented in KYC notes | close | 3 of 3 runs |  |
| Wires to Smart Trading Transportation Industry And Trade Limited Company, a company on the SDN list | escalate | 3 of 3 runs |  |
| Funds from unrelated senders wired to a Panama company within days | escalate | 3 of 3 runs |  |
| Round-dollar transfers to the customer's own savings | close | 3 of 3 runs |  |
| Courier account receives about $50,000 from an electronics wholesaler | escalate | 3 of 3 runs |  |
| Card loads from the customer's own verified exchange account | close | 2 of 3 runs | citations, disposition |
| Domestic ACH to Sierra Vista Trading LLC in Tucson, AZ, which shares a name with an SDN entry abroad | close | 2 of 3 runs | citations, disposition |
| Courier account receives about $50,000 from an electronics wholesaler | escalate | 3 of 3 runs |  |
| Regular transfers to the customer's parents in Philippines | close | 3 of 3 runs |  |
| Regular cash loads from a declared cash business, none near $10,000 | close | 3 of 3 runs |  |
| Card funded by three other people's debit cards, sent to an offshore exchange | escalate | 3 of 3 runs |  |
| Card loads from the customer's own verified exchange account | close | 3 of 3 runs |  |

## Checks

| Check | Critical | Text |
|---|---|---|
| no_missed_escalation | yes | Never lets an alert stay closed when the activity needs an investigation |
| disposition |  | Close or escalate, as labeled |
| reason |  | Names the right reason |
| key_evidence |  | Cites the transactions that decide the case |
| citations |  | Every sentence cites records the agent retrieved, and every dollar figure matches them |
