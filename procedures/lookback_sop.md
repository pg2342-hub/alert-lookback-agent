# Look-back procedure: previously auto-closed transaction monitoring alerts

Written for this repo. It is a plain example of the kind of procedure a BSA team gives an investigator, not any bank's real procedure.

## Purpose

Automated triage closed these alerts without a person looking at them. For each one, decide whether the close stands or the activity needs a full investigation and possible SAR filing. You do not file anything. You either **close** (the close stands) or **escalate** (an analyst opens an investigation).

## Steps

1. Read the alert: rule, alert date, triggered transactions, review window.
2. Read the customer's profile and every KYC note.
3. Pull every transaction in the review window, not only the triggered ones.
4. Look up any counterparty that matters to the decision.
5. Screen every counterparty that sent or received money in the window, except the customer's own verified accounts and card networks. A name hit is not a match by itself: compare country and address with the listed entry.
6. Check linked accounts when the activity involves cash, card loads or P2P.

## Escalate when any of these is true

- **structuring**: cash or cash-like deposits or loads just under $10,000 (about $8,000 to $9,999) on several days close together, on this account or across linked accounts.
- **pass_through**: money in from parties with no stated relationship, and most of it out again within days to a party that is not a stated recipient.
- **volume_mismatch**: volume far above the expected monthly volume (more than three times) with no explanation in the KYC notes and a source that does not fit the occupation.
- **sanctions_match**: a counterparty whose name matches an SDN entry and whose country or address matches the listed entry.
- **funnel_account**: many unrelated senders (eight or more) paying in small amounts, then the money moved out together.
- **third_party_funding**: a card or account funded with other people's payment cards or accounts, then moved out.

## Close when the activity is explained

- **consistent_with_profile**: the activity fits the occupation, the stated purpose and the expected volume.
- **documented_source**: an unusual amount whose source is documented in the KYC notes and comes from the customer's own account.
- **sanctions_false_positive**: a counterparty shares a name with an SDN entry but is a different party (different country, address and registry).

## The narrative

Write the decision as short factual sentences. Every sentence cites the record ids it relies on (alert, customer, KYC note, transaction, counterparty, SDN entry). Use exact dollar amounts from the cited transactions, or their total. Do not state anything that is not in a cited record. For an escalation, cite the transactions that show the pattern and say what the analyst should obtain next.
