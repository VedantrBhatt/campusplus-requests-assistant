# Prompt list for the Claude Code session

Open Claude Code in the `legal teck hackathon` folder. Put `build-context.md` and `prd-requests-assistant.md` in that folder first. Send these one at a time, and check the result before you send the next.

**P1 (setup, about 3 min)**
> Read build-context.md and prd-requests-assistant.md fully. Find the four CampusPlus xlsx files in this folder. Create the app/ folder layout from section 2, set up requirements.txt and a venv, and write data.py. Load all four workbooks and print their row counts and columns. Confirm 300/919/119/60 rows. Don't build the UI yet.

**P2 (rules + reasons, about 10 min)**
> Implement rules.py and reasons.py exactly as sections 3, 5 and 6 of build-context.md say. Every reasoning step must cite the record IDs it used. Then write tests.py from section 9 and run `python tests.py`. Show me the pass/fail table. If a test fails, tell me whether the code or the expectation is wrong before you change anything.

**P3 (parser + mock emails, about 5 min)**
> Implement parser.py (regex default, optional LLM toggle only if ANTHROPIC_API_KEY is set, with a fallback to regex) and mock_emails.py from section 7. Add parser cases to tests.py, including the channel parity test, and run the tests again.

**P4 (UI, about 12 min)**
> Build app.py with the 5 tabs in section 8. Use session_state for the log and review queue. Blocked reason codes must be visible but disabled, with the reason shown. Start it with `streamlit run app/app.py` and tell me the local URL.

**P5 (demo pass, about 5 min)**
> Walk through the demo script in prd section 10 and fix anything that breaks: (1) a chat refund from CUS0024 is auto-approved with fault Company, (2) processing the CUS0140 email sends it to the review queue, (3) on CUS0024 the D1 code is blocked, (4) the audit log shows chat and email rows with fault, (5) the Tests tab is all green. Keep the fixes minimal.

**P6 (README + optional deploy, about 5 min; only if green by 18:10)**
> Write README.md: what it does, how to run it, the rules table, the legal basis summary, the tests, the limits, and the AI tools used. No personal emails. Then help me create a public GitHub repo and deploy to Streamlit Community Cloud. Tell me each step I need to click.

**If behind schedule:** skip the LLM toggle and P6. A screen recording of P5 is the backup demo.
