# CampusPlus Requests Assistant: demo script and run sheet

Deck: https://claude.ai/artifact/9TnEtwP6CVRUWL2qzfcRCf (speaker notes on every slide carry the timings)
App: http://localhost:8501

## Before you go on (5 min before)

1. If the app isn't running, run `app/.venv/bin/streamlit run app/app.py` from the project folder.
2. **Refresh the browser tab.** This gives a clean session: "Requests logged 0" in the sidebar.
3. Stay on the **Customer chat** tab, logged in as CUS0024 (the default).
4. Open the deck in Present mode on the other screen, or in a second window.
5. **Don't click Run golden tests during the pitch.** It renumbers the request IDs.

## The 3 minutes

| Time | Slide | What to say (one line) |
|---|---|---|
| 0:00 | 1 Cover | Students say they were charged after cancelling; CampusPlus says they agreed. We built a tool that decides from the records. |
| 0:10 | 2 Evidence | £49.95 charged after cancellation took effect, and 3 of those 5 customers never complained. £59.94 charged while a request sat open. Online cancelling works 75% of the time; email works 93%. |
| 0:35 | 3 Claims vs records | We keep what customers say, what the records show and the law apart. CMP047's claim isn't supported, and the tool says so. |
| 0:55 | 4 Law | Terms 7.2 and 8.5 give the auto-refund. GDPR Art 22 means nothing is auto-denied. We didn't apply the DMCCA subscription rules because they aren't in force. |
| 1:20 | 5 How it works | The model only extracts, fixed rules decide, a human denies. |
| 1:35 | 6 → **switch to app** | Live demo (below). |
| 2:20 | 7 Tested | 50/50 checks pass. A blind sweep of all 619 renewals finds exactly our 5 + 6 charges, with 0 automatic denials. |
| 2:35 | 8 Limits | There is no refund data, so we can say a refund is owed but not that it was paid. Fault is a label, not proof. |
| 2:45 | 9 Team | Each role in one line: evidence → legal test → rule → test. |
| 2:55 | 10 Close | "The records decide. A human denies. Every decision is logged." |

## Live demo (45 seconds, four clicks)

1. **Chat.** Click the example button **"CUS0024: refund my August charge"**.
   - Point at: *Auto-approved · R3 · fault Company*, and the reply quoting Terms cl 8.5.
   - Say: "Cancelled 23 July, charged 20 August. Refunded automatically."
2. **Company inbox.** Click **Process** on "Wrong charge on 1 August" (CUS0140).
   - Point at: *Needs human review · R5 · fault Customer*.
   - Say: "The customer says they tried to cancel first, but the records show the attempt came 12 days after the charge. A human decides, not the bot."
3. **Back to chat.** Click **"Agent: reopen for human review"** under the CUS0024 answer. Open the **Review queue** tab and choose **"Deny with a reason code"** on the 🔁 item.
   - Point at: *D1 blocked*, and the banner "this request cannot be denied".
   - Say: "Even a human can't refuse this one, because the records contradict every reason."
4. **Audit log.** Point at the chat row and the email row side by side, the fault column, and *Auto-denied 0*.

If the app breaks, go to appendix slides 11–14. They have the same four screens.

## Likely judge questions

- **"Why not let the AI decide?"** A wrong denial is unlawful under Art 22 and hurts the customer. Extraction is the only part the model does, and any ID it returns must appear in the message.
- **"What's the p-value from?"** It compares online and email cancellation success (57/76 vs 40/43). Know which test your data person ran.
- **"Isn't the online/email gap just who chose each channel?"** It could be. We say so on the limits slide. The "page did not save your request" errors are direct evidence of a system failure.
- **"How do you know a refund wasn't already paid?"** We don't: there is no refund data. The tool says a refund is owed and logs it.
- **"Who did what?"** Each person answers for their own part.
- **"What would you build next?"** Connect a real mailbox, add refund data, and use the internal support procedures as a second check.

## Submission form (due 19:00, no edits after)

- **Title:** CampusPlus Requests Assistant
- **Summary:** A support tool that answers cancellation, refund and charge requests from CampusPlus's own records. Chat and email go through one parser and one fixed rules engine. Clear cases in the customer's favour are auto-approved, everything else goes to a human, and nothing is ever auto-denied. Each decision is logged with record IDs, a fault label and the clause relied on. Tested on 50 checks, including a sweep that rediscovers the 5 post-cancellation and 6 open-request charges found in our analysis.
- **User and problem:** CampusPlus support agents and the students they serve. The records show customers charged after cancelling, and different outcomes depending on the channel used.
- **Links:** deck (share it first so judges can open it), GitHub repo, Streamlit app if deployed. No personal email addresses anywhere.
