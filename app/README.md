# CampusPlus Requests Assistant

A support tool for **CampusPlus**, a fictional student subscription (£2.99 for the first 30 days, then £9.99 every 30 days). Customers ask to cancel, get a refund or query a charge by **chat** or **email**. Both channels go through **one parser** and **one fixed rules engine** that checks the company's own records, so the same request gets the same answer with a written reason anyone can check.

Built for the UCL Legal Tech hackathon, 9 Dec 2026. **All data is fictional** (the hackathon pack). Not legal advice.

## Why

From the four CampusPlus workbooks (1 May to 31 Oct 2026):

- **5 renewals were charged after a cancellation took effect** (£49.95). 3 of those 5 customers never complained, so a complaints-only process misses them.
- **Online cancellation succeeds 75% of the time vs 93% by email** (57/76 vs 40/43, p ≈ 0.015). "The cancellation page did not save your request" appears 3 times.
- **6 renewals were taken while a cancellation request was open** (£59.94). One customer's email has been pending since 24 Jul with no recorded reply.
- Some complaints are **not supported by the records**: in CMP047 the charge came before the customer's first cancellation attempt.

## How it works

```
chat ─┐                    ┌─ AUTO_APPROVED  (clear case in the customer's favour)
      ├─ parser ─ rules ───┤
email ┘  (extract only)    └─ NEEDS_REVIEW ─ human: approve, or deny with a reason code
                                                    (codes the records contradict are blocked)
every decision → audit log: reasoning chain citing record IDs + fault (System / Company / Customer / Undetermined)
```

1. **The model only extracts.** The regex parser pulls out the intent (cancel / refund / renewal query / other), the customer ID, the transaction ID and dates. An optional Claude extractor (`claude-haiku-5-5`, only if `ANTHROPIC_API_KEY` is set) returns the same fields as JSON. Any ID it returns must appear in the message, and any failure falls back to regex.
2. **Fixed rules decide.** Clear cases in the customer's favour are auto-approved.
3. **Nothing is ever auto-denied.** A denial needs a human to pick one of 5 reason codes. A code is **blocked** when the records contradict it.
4. **Every decision is logged** with a step-by-step reasoning chain, the evidence rows, a fault attribution and three timestamps (received, confirmed, effective).

## Rules

| Rule | When (from the records) | Outcome | Fault |
|---|---|---|---|
| R0 Cooling-off | Cancel request within 14 days of signup | Cancellation auto-approved; refund amount goes to a human, full refund suggested | Company (neither checkout shows the 14-day right) |
| R1 Cancel | Active, no successful cancellation | Auto-approved, effective on the received date; access until the end of the paid period | Earlier failed attempt's fault, else N/A |
| R2 Already cancelled | A successful cancellation exists | Auto-approved confirmation restating the effective date | N/A |
| R3 Charge after cancellation | Charge dated on or after the effective date | **Refund auto-approved** | Company if 2+ days late; System if within 1 day (processing lag) |
| R4 Charge during open request | Failed/Pending attempt before the charge, nothing effective yet | Human review, "refund likely" | System (online page failed) / Company (email unanswered) |
| R5 Charge before any request | No attempt before the charge | Human review, D1 available | Customer (likely) |
| R6 Unclear | Unknown customer, renewal question, other | Human review | Undetermined |

Extra safeguards:
- **Checkout B price complaints always go to a human.** Checkout B hid the £9.99 renewal in fine print, so the engine never defaults to D1/D2 for them.
- **Ambiguous records are read in the customer's favour (CRA 2015 s69).** For example, an attempt and a charge on the same day.

## Denial reason codes

| Code | Customer-facing reason | Blocked when |
|---|---|---|
| D1 | Charge was taken before any cancellation request (Terms cl 4.4) | Any attempt on or before the charge date |
| D2 | Period already paid; access continues, so no partial refund (cl 7.2, 8.1) | Charge on or after the effective date |
| D3 | Can't match the request to an account (cl 7.1) | Customer ID matched |
| D4 | Duplicate: already processed | No earlier decision for this customer and intent |
| D5 | Need the transaction ID or charge date (cl 7.3) | Parser found them |

Each denial message quotes the clause text, not just its number. It also gives the next step and the escalation routes: reply with evidence, raise a formal complaint, contact your card issuer about a chargeback, or the Citizens Advice consumer helpline.

## Legal basis (summary; to be checked against the pack's Legal Reference Guide)

- **Membership Terms cl 7.2 and 8.5:** no renewal is payable on or after the effective date, and charges taken in error are refunded. This is the basis for R3.
- **CCR 2013 regs 13-16:** pre-contract information, payment-button wording and confirmation. Checkout B's button reads "Get my student offer", and its £9.99 appears only in fine print.
- **CCR 2013 Part 3:** the 14-day cooling-off right. Neither checkout mentions it (R0).
- **CRA 2015 ss62, 64, 68, 69:** fairness and transparency. Ambiguity is read for the consumer (the s69 tie-break).
- **DMCCA 2024 ss225-230:** unfair commercial practices. The tool removes the gap between the online and email channels. We do **not** apply the DMCCA subscription chapter, which is not yet in force.
- **UK GDPR Art 22:** no solely automated adverse decisions, hence "never auto-deny".

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

The app opens at http://localhost:8501. It has 5 tabs:

- **Customer chat:** a simulated login.
- **Company inbox:** 6 mock emails built from real complaint cases.
- **Review queue:** approve, or deny with a reason code.
- **Audit log:** with a CSV export.
- **Tests:** runs the golden cases.

The data loader looks for the four xlsx files in `../campusplus-drive/`, then `./data/`. It reads them only and never writes to them. The demo date is fixed at **31 Oct 2026**.

## Tests

`python tests.py` (or the Tests tab) runs 50 checks:

- **Post-cancellation refunds:** TX0404, TX0512, TX0676, TX0677 and TX0899 are auto-approved under R3. TX0899's fault is System; the others are Company.
- **Open-request charges:** CUS0052 (×3), CUS0107, CUS0207 and CUS0010 go to R4 review.
- **Charge before any request:** CUS0140 / CMP047 goes to R5 with D1 allowed. For CUS0024 / TX0404, D1 and D2 are blocked.
- **Channel parity:** the same text by chat and by email gives an identical decision.
- **Mock inbox:** all 6 emails, run end to end.
- **Parser:** intents, date formats and the LLM fallback.
- **Never auto-deny:** a sweep of about 1,300 decisions finds no automatic denial.
- **Full sweep:** all 619 renewals in the data. The engine finds exactly the 5 R3 and 6 R4 cases from the analysis.

## Limits

- No refund, chargeback or failed-payment data. The tool can't check whether a refund was actually paid.
- The data shows only which checkout version a customer was assigned, not what they actually saw.
- The regex parser is simple. It handles the common phrasings in the tests, not every way people write.
- Email is mocked. In production the same parser would read the support mailbox (Gmail / Outlook API).
- Fault attribution is a rules-based classification, not proof of cause. The online-vs-email gap is real in the data, but customers chose their channel.
- The session log lives in memory, and a page refresh starts a new session. Export the CSV to keep it.

## AI tools used

- **Claude Code** wrote the app (data loader, rules, parser, UI, tests) from our PRD and build spec. The team reviewed and directed each step.
- **Claude** helped with the data analysis, the checkout screenshot assessment and the case file. All counts come from scripts run on the workbooks. Legal points are to be verified by the team against the hackathon's Legal Reference Guide.
- **Optional at runtime:** `claude-haiku-5-5` for extraction only. It is off by default, and the fixed rules always decide.
