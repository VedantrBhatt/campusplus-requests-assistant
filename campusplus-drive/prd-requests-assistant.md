# PRD: CampusPlus Requests Assistant (MVP)

Written 9 Dec 2026, 17:20 UK. Target: working demo by 18:15, submit by 18:30.

## 1. Problem (from our evidence)
- 5 customers were charged £9.99 *after* their cancellation took effect (£49.95). 3 of the 5 never complained, so a complaints process alone misses them.
- Online cancellation succeeds 75% of the time (57/76) vs email 93% (40/43), p ≈ 0.015. "The cancellation page did not save your request" appears 3 times.
- 6 renewals were taken while a cancellation request was open or unanswered (£59.94). CUS0052's email has been pending since 24 Jul.
- Some complaints are not supported by the records (CMP047: charge came before the first attempt).

So CampusPlus has two channels that behave differently, no shared record of requests, and no consistent reasoning when it says yes or no.

## 2. User and promise
- **Users:** CampusPlus support agents (primary), customers (chat), compliance reviewers (log).
- **Promise:** every request, whether chat or email, goes through one engine and gets the same answer, with a written reason anyone can check.

## 3. Core principles (agreed earlier)
1. The language model **only extracts** (intent, customer ID, dates, transaction IDs). Fixed rules decide.
2. Clear cases in the customer's favour are **auto-approved**. The system **never auto-denies**.
3. A denial needs a human to pick **one of 5 reason codes**. Each gives reason, T&C clause, next step and escalation route.
4. A code is **blocked** when the records contradict it.
5. Every decision is logged with a reasoning chain and **fault attribution**: system, company, customer or undetermined.

## 4. MVP scope (must have)
| # | Feature | Done when |
|---|---|---|
| F1 | **Chat panel**: pick customer (simulated login), type request | "I want a refund for my August charge" from CUS0024 produces a request card |
| F2 | **Email inbox panel**: 5 to 6 mock emails built from real complaint cases | Each email converts to a request card with one click, through the same parser |
| F3 | **Parser**: keyword/regex extractor (default), optional LLM toggle | Intent in {cancel, refund, renewal query, other}; IDs and dates pulled out |
| F4 | **Rules engine** on the 4 workbooks | Returns decision, rule fired, evidence rows, fault |
| F5 | **Review queue**: approve, or deny via reason code (blocked codes greyed out with why) | Agent can't deny CUS0024 using "charge predates request" |
| F6 | **Audit log** with reasoning chain, channel, fault; CSV export | Log shows chat and email requests side by side |
| F7 | **Test panel**: golden cases run with one button, pass/fail shown | All golden cases pass |

**Out of scope:** real email connection (explain it as the integration path), real refunds/payments, login, production hosting, checkout A/B analysis (stays in the pitch as evidence only).

## 5. Rules (v1)
| Rule | Condition (from data) | Outcome | Fault |
|---|---|---|---|
| R0 Cooling-off | Request within 14 days of signup (or later if no cooling-off info was given, see 7a) | Auto-approve cancellation; refund amount goes to human with "full refund" suggested | Company if info missing |
| R1 Cancel | Active, no successful cancellation | Auto-approve. Effective date = request date; access to end of paid period (D+29) | n/a |
| R2 Already cancelled | Successful cancellation exists | Auto-approve confirmation; restate effective date | n/a |
| R3 Charge after cancellation | Renewal dated on/after effective date | **Auto-approve refund** | Company (≥2 days late) / System (1-day lag, e.g. TX0899) |
| R4 Charge during open request | Renewal after a Failed/Pending attempt, before any effective date | Human review, flagged "likely refund" | System (failed online save) / Company (pending email unanswered) |
| R5 Charge before any request | Renewal predates first attempt | Human review; D1 available | Customer (likely) |
| R6 Unclear | Missing ID or intent | Human review; ask for info | Undetermined |

## 6. Denial reason codes (legal person owns the wording)
| Code | Reason | Blocked when |
|---|---|---|
| D1 | Charge was taken before any cancellation request (T&Cs s7: renews until successfully cancelled) | Any attempt exists before the charge date |
| D2 | Current period already paid; access continues to period end, no partial refund | Charge is on/after effective date |
| D3 | Can't match request to an account; verify identity | Customer ID matched |
| D4 | Duplicate: request already processed | No prior matching decision |
| D5 | Not enough information; send transaction ID/date | Parser found the needed fields |

Each denial message includes the next step and escalation: reply with evidence, formal complaint, then card issuer chargeback or Citizens Advice consumer helpline. Legal anchors for the pitch: CCR 2013 regs 13-16 (pre-contract info), CRA 2015 ss62/64/68/69 (fairness, transparency), DMCCA 2024 ss225-230 (unfair commercial practices). We do **not** apply the DMCCA subscription chapter. Legal team to verify each citation.

## 7. Golden test cases (from findings)
1. TX0404, TX0512, TX0676, TX0677, TX0899 → R3 auto-approve refund (5/5).
2. CUS0052, CUS0107, CUS0207, CUS0010 open-request charges → R4 review.
3. CMP047 / CUS0140 → R5 review, D1 allowed.
4. CUS0024 → D1 and D2 blocked.
5. **Channel parity:** same request sent via chat and email → identical decision.

## 7a. Legal requirements: how the product meets them, and the grey areas
Based on the Legal Reference Guide as we summarised it earlier. Legal team to verify every line against the guide itself.

| Requirement | What the product does | Grey area, and how we handle it (customer side / company side) |
|---|---|---|
| **Request, confirmation and processing are separate events** (guide) | Log stores 3 timestamps per request: received, confirmed to customer, effective. Billing-stop check runs off "received". | Is a "Failed" online attempt a valid request? Customer: they clearly asked. Company: T&Cs say "successfully cancelled". **We log the attempt as received and send it to review (R4), never silently drop it.** |
| **CCR 2013 regs 13-16** (pre-contract info, button wording, confirmation) | Every decision sends a written confirmation (durable record) restating price, renewal and effective date. | Checkout B hides £9.99 in fine print and the button doesn't say "pay". Customer: may not be bound by the renewal (reg 14(4)). Company: info was on the page. **Engine flags checkout B customers on price-clarity requests for human review instead of a D-code denial.** |
| **CCR Part 3, 14-day cooling-off** | R0: requests within 14 days of signup are auto-approved for cancellation. | Neither checkout mentions the cooling-off right, which may extend the period (up to 12 months). The deduction for service already used depends on the customer having asked for an immediate start, which the screens don't show. **Suggest full refund, human confirms.** |
| **CRA 2015 s62/s68** fairness and transparency | Denial codes can only cite clauses that are shown in plain words in the message. | A term can be fair on paper and still not transparent. **Reason code text quotes the clause, not just its number.** |
| **CRA 2015 s64** price exempt from fairness review only if transparent and prominent | Price-clarity requests show the customer exactly what their checkout version showed. | Checkout A likely meets this; B may not. **Same rule applied per checkout version, recorded in the log.** |
| **CRA 2015 s69** ambiguous term read in consumer's favour | Tie-break rule: where records or terms are ambiguous, the engine takes the consumer-favourable reading and flags it. | Company may disagree; the flag lets a human override, with the reason logged. |
| **DMCCA 2024 ss225-230** unfair commercial practices (misleading actions/omissions) | One cancellation path for chat and email (channel parity test); every denial states the next step and escalation route. | A harder online route than email may count as an unfair practice. **The product removes the channel gap rather than arguing about it.** We do **not** apply the DMCCA subscription chapter (not in force until 2027). |
| **UK GDPR Art 22** no solely automated adverse decisions | Never auto-deny; a human picks the reason code, and blocked codes stop rubber-stamping. | Auto-approve is in the customer's favour, so it's outside Art 22's concern. |

**Pitch line:** the product doesn't decide the grey areas for the company. It records the facts both sides need, resolves ambiguity in the customer's favour by default (s69), and sends anything adverse to a human with reasons.

## 8. Build approach
- **Stack:** Python, Streamlit (UI), pandas (reads the 4 xlsx files), openpyxl. One `app.py` plus `rules.py`, `parser.py`, `reasons.py`, `tests.py`. Log kept in session state and exported to CSV.
- **LLM:** optional. Regex parser is the default so the demo can't fail on an API key or network. If a key is available, Claude (claude-haiku-5-5) extracts to a fixed JSON schema; rules still decide.
- **Where:** built and run on a team laptop, in the `legal teck hackathon` folder where the data already is.

## 9. Hosting
- **Demo:** run locally (`streamlit run app.py`) on the presenting laptop. No dependency on venue Wi-Fi.
- **Judge link:** if done by 18:10, push to a public GitHub repo (fictional data only, no personal emails) and deploy on Streamlit Community Cloud. Fallback link: the case file artifact plus a 60-second screen recording.

## 10. Pitch (3 min) and demo script
- **0:00-0:30 Evidence:** 5 post-cancellation charges, 3 never complained; online vs email gap.
- **0:30-0:50 Law:** what the records show vs what customers claim vs our legal view; never auto-deny is our fairness safeguard.
- **0:50-2:10 Demo:** (1) CUS0024 chat refund → auto-approved, fault: company. (2) Email from CUS0140 → review queue, D1 allowed. (3) Try D1 on CUS0024 → blocked with reason. (4) Log + fault column. (5) Run tests: all green.
- **2:10-2:40 Testing and limits:** golden cases; no refund data; regex parser is simple; email is mocked.
- **2:40-3:00 Team and integration path:** plugs into existing inbox, no workflow replacement.

**Q&A prep:** Why not auto-deny? Why rules not AI? How would email connect (Gmail/Outlook API → same parser)? What if the records are wrong?

## 11. Team split (4 people)
- Dev: app and UI. Data: rules + golden tests. Legal: reason codes, clauses, citations check. Presenter: slides, demo script, submission form.

## 12. Timeline
17:30 agree PRD · 17:30-18:05 build · 18:05-18:15 test + optional deploy · 18:15-18:25 rehearse · 18:30 submit.
