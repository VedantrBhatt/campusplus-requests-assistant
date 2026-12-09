# BUILD CONTEXT: CampusPlus Requests Assistant (for the Claude Code session)

Read this whole file before writing code. Spec: `prd-requests-assistant.md` (same folder). Where they differ, this file wins.
Deadline: a working local demo by **18:15 UK**. Keep it simple and reliable. A working simple feature beats an ambitious broken one.

## 0. Context in one paragraph
Hackathon (UCL legal tech, 9 Dec 2026). CampusPlus is a **fictional** student subscription (£2.99 for the first 30 days, then £9.99 every 30 days). Customers complain about charges after cancelling and cancellations that fail. We are building a support tool. Customers make requests by **chat** or **email**. Both go through **one parser**, then a **fixed rules engine** decides using the company's records. Clear cases in the customer's favour are auto-approved. **Nothing is ever auto-denied.** A human denies only by choosing a reason code, and codes the records contradict are blocked. Every decision is logged with a reasoning chain and fault attribution (System / Company / Customer / Undetermined).

## 1. Data
Location on the Mac: `campusplus-drive/` inside the project folder (`legal teck hackathon`). If the xlsx files are not there, search the project folder for `subscriptions.xlsx`. Do not modify the source files. Read with pandas, using the first sheet of each file, and parse date columns with `pd.to_datetime`. Strip whitespace from string IDs. Print the shapes and columns on load to confirm.

| File | Rows | Columns |
|---|---|---|
| subscriptions.xlsx | 300 | customer_id, plan, signup_date, introductory_price, introductory_period_days, renewal_price, billing_period_days, checkout_version (A/B), contract_version, subscription_status |
| transactions.xlsx | 919 | transaction_id, customer_id, transaction_date, amount, charge_type (Initial/Renewal), payment_status (all Successful) |
| cancellations.xlsx | 119 | cancellation_id, customer_id, attempt_date, method (Online/Email), outcome (Successful/Failed/Pending), response_message, effective_date (blank unless Successful) |
| complaints.xlsx | 60 | complaint_id, customer_id, complaint_date, category, complaint_text, resolution_status, related_transaction_id, related_cancellation_id |

Facts: the records cover 1 May to 31 Oct 2026. Billing runs in 30-day periods, so a period starting on D runs through D+29 and the next renewal is due on D+30. No renewal is due on or after a successful cancellation's effective date. Access continues to the end of the paid period. There is no refund data.
**Demo "today" = 31 Oct 2026** (constant `AS_OF`), for every computed date.

## 2. File layout (keep it flat)
```
app/
  app.py        # Streamlit UI (tabs)
  data.py       # load workbooks, cached (st.cache_data)
  parser.py     # regex extractor -> Request dict; optional LLM extractor
  rules.py      # evaluate(request, data) -> Decision
  reasons.py    # 5 denial codes + blocking logic + customer message templates
  mock_emails.py
  tests.py      # golden cases, runnable via `python tests.py` and from UI
  requirements.txt  # streamlit, pandas, openpyxl (+ anthropic optional)
  README.md
```

## 3. Data structures
```python
Request = {id, channel: "chat"|"email", customer_id, intent: "cancel"|"refund"|"renewal_query"|"other",
           transaction_id|None, mentioned_date|None, raw_text, received_at}
Decision = {request_id, outcome: "AUTO_APPROVED"|"NEEDS_REVIEW", rule_id, summary,
            reasoning: [str, ...],         # step-by-step chain, each step cites the record IDs used
            evidence: {transactions:[...], cancellations:[...], complaints:[...]},
            fault: "System"|"Company"|"Customer"|"Undetermined",
            suggested_action, allowed_codes:[...], blocked_codes:{code: why}}
LogEntry = Request + Decision + {final_status: "Approved"|"Denied"|"Pending review",
           decided_by: "rules"|"human", reason_code|None, customer_message,
           timestamps: {received, confirmed, effective}}
```

## 4. Parser (regex default)
- customer_id: `CUS\d{4}`. In chat it comes from the selected customer; in email from the body or the mock sender mapping.
- transaction_id: `TX\d{4}`. Dates: "14 Aug", "14/08/2026", and month names ("my August charge" sets the month).
- intent keywords: refund/money back/charged/charge → refund; cancel/stop/end membership → cancel; renew/renewal/price/why £9.99 → renewal_query; otherwise other. Refund wins if both refund and cancel words appear.
- If the transaction isn't given but a month is, pick that customer's Renewal in that month.
- **Optional LLM toggle** (only if `ANTHROPIC_API_KEY` is set): model `claude-haiku-5-5`, with a prompt that returns only JSON matching the Request fields. If anything fails, fall back to regex. The LLM never decides.

## 5. Rules (evaluate in this order, first match wins per intent)
Helper: `first_attempt(c)`, `effective_date(c)` (earliest Successful effective_date), `renewals(c)`.

**Refund / charge disputes** (for the target renewal T, or every renewal if none was identified):
- **R3 Charge after cancellation:** T.date >= effective_date → AUTO_APPROVED refund of T.amount. Fault: Company if gap >= 2 days, System if gap <= 1 (processing lag). Expected: TX0404, TX0512, TX0676, TX0677, TX0899.
- **R4 Charge during open request:** an attempt with outcome Failed/Pending exists before T.date and there's no effective date before T.date → NEEDS_REVIEW, suggested "refund likely". Fault: System if the latest prior attempt was a Failed Online attempt; Company if Pending (unanswered); otherwise Undetermined. Expected: CUS0052 (3 renewals), CUS0107, CUS0207, CUS0010 (7 Aug).
- **R5 Charge before any request:** no attempt before T.date → NEEDS_REVIEW, D1 allowed. Fault: Customer (likely). Expected: CUS0140 / CMP047.
- If checkout_version == "B" and the request is about price → always NEEDS_REVIEW with the note "Checkout B hid the £9.99 renewal in fine print (CCR reg 14)". Never suggest D1/D2 as the default for B.

**Cancel:**
- **R2 Already cancelled:** Successful attempt exists → AUTO_APPROVED confirmation, restating the effective date and access end.
- **R0 Cooling-off:** AS_OF - signup_date <= 14 days → AUTO_APPROVED cancel; refund amount NEEDS_REVIEW with full refund suggested (neither checkout mentions the 14-day right). Fault: Company.
- **R1 Cancel:** otherwise → AUTO_APPROVED. Effective = received date; access ends at the end of the current paid period (last renewal or signup date + 29). Write a **new cancellation row into the in-session log** (not the xlsx), with the same outcome whatever the channel.
- If there's an earlier Failed/Pending attempt, add a reasoning step: "Earlier attempt CANxxx on <date> was not completed. Fault: System/Company."

**Renewal query / other / missing customer** → **R6** NEEDS_REVIEW, fault Undetermined.
**Tie-break (CRA s69):** if records are ambiguous (e.g. the same-day attempt and charge), take the reading that favours the customer and add the reasoning step "Ambiguous: consumer-favourable reading applied (CRA 2015 s69)".

## 6. Reason codes (reasons.py)
Each code has: title, customer_reason, clause, next_step, escalation, `blocked_if(decision, data) -> str|None`.
| Code | Customer-facing reason | Blocked if |
|---|---|---|
| D1 | The charge was taken before any cancellation request. Membership renews until successfully cancelled (Membership Terms s7). | Any attempt before the charge date |
| D2 | This period was already paid and access continues to the period end, so no partial refund. | Charge date >= effective date |
| D3 | We couldn't match this request to an account. Please reply from your registered email or include your customer ID. | customer_id matched |
| D4 | This request was already processed (see reference). | No earlier decision in the log for the same customer/intent |
| D5 | We need more information: the transaction ID or charge date. | Parser found transaction_id or date |
Every denial message ends with: "If you disagree, reply with any evidence, or raise a formal complaint. You can also contact your card issuer about a chargeback or the Citizens Advice consumer helpline." Blocked codes appear **greyed out with the reason** in the UI.

## 7. Mock emails (mock_emails.py)
Make 6, each with from_name, subject, body and customer_id. Use the real IDs:
1. CUS0024: "I cancelled in July but you charged me £9.99 again on 20 Aug (TX0404). Refund please." → R3 approve.
2. CUS0140: "I shouldn't have been charged on 1 Aug, I tried to cancel." → R5 review (first attempt was 13 Aug).
3. CUS0052: "I emailed to cancel on 24 July and never heard back, you've kept charging me." → R4 review, fault Company.
4. CUS0107: "Your cancel page keeps failing, I tried twice in October and still got charged." → R4, fault System.
5. CUS0138: "Charged 29 Sep after cancelling." → R3 approve.
6. Any **Active** customer, picked from the data at load: "Please cancel my membership." → R1 approve. Use the same customer as a pre-filled chat example for the parity demo.

## 8. UI (Streamlit, wide layout, 5 tabs)
1. **Customer chat:** customer dropdown (default CUS0024), chat input, assistant reply shows the outcome plus a plain-English summary. Show the extracted Request in an expander.
2. **Company inbox:** list of mock emails; a "Process" button on each runs the same pipeline. Show a "Same engine as chat" badge.
3. **Review queue:** NEEDS_REVIEW items with the reasoning chain, evidence tables, fault and suggested action. Buttons: Approve, or Deny with a radio of D1-D5 (blocked ones disabled, showing the reason). Preview the customer message before confirming.
4. **Audit log:** a table of every LogEntry (channel, customer, intent, rule, outcome, fault, decided_by, code, timestamps), filters by channel and fault, CSV download. Small counts: auto-approved vs review, by fault.
5. **Tests:** a "Run golden tests" button with a pass/fail table.
Use st.session_state for the log and queue. A top banner reads "Demo with fictional CampusPlus data. As-of date 31 Oct 2026."

## 9. Golden tests (tests.py), all must pass
1. Refund for each of TX0404, TX0512, TX0676, TX0677, TX0899 → AUTO_APPROVED, R3; TX0899 fault System, the others Company.
2. CUS0052 renewals on 14 Aug, 13 Sep and 13 Oct → R4, fault Company. CUS0107 26 Oct → R4, fault System.
3. CUS0140 1 Aug renewal → R5, D1 allowed.
4. CUS0024 / TX0404 → D1 and D2 blocked.
5. Channel parity: the same cancel text via chat and via email for the same customer → identical outcome, rule and fault.
6. No test path produces outcome "DENIED" without a human.
If a test fails because the data disagrees with an expectation here, **report it rather than forcing it**. The data is the source of truth.

## 10. Non-goals
No real email, no payments, no auth, no database (session state + CSV export), no edits to the xlsx files, no personal emails in the code or README.

## 11. Run / deploy
`pip install -r requirements.txt && streamlit run app.py`. Optional at 18:10 if green: push to a public GitHub repo (fictional data only) and deploy on Streamlit Community Cloud. The README lists the AI tools used (Claude Code for the build, Claude for analysis) and the limits.
