# CampusPlus Requests Assistant

Code of Law: The Legal Tech Hackathon (UCL DSS × UCL LegalTech), 9 December 2026.

A support tool that answers cancellation, refund and charge requests from CampusPlus's own records. Chat and email go through one parser and one fixed rules engine:

- **Auto-approved:** clear cases in the customer's favour.
- **Human review:** everything else.
- **Nothing is ever auto-denied.**

Every decision is logged with the record IDs it relied on, a fault label and the clause applied.

**Users:** CampusPlus support agents, and the students whose requests they handle.

## What's here

| Folder | Contents |
|---|---|
| [`app/`](app/) | The Streamlit app: rules engine, parser, reason codes, mock inbox, 50 tests. [Full README](app/README.md) |
| [`analysis/`](analysis/) | Our findings from the four workbooks and the checkout legal assessment |
| [`pitch/`](pitch/) | Demo script, timings and likely judge questions |
| [`campusplus-drive/`](campusplus-drive/) | The organisers' evidence pack (workbooks, terms, procedures, legal guide, data dictionary, checkout screens), plus our PRD and build spec |

All data is the hackathon's **fictional** evidence pack. This is not legal advice.

## Key findings

- **5 renewals were charged after a cancellation took effect** (£49.95). 3 of the 5 customers never complained.
- **6 renewals were charged while a cancellation request was open** (£59.94).
- **Online cancellation succeeds 75% of the time, email 93%** (57/76 vs 40/43, p ≈ 0.015).

## Run it

```bash
cd app
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py      # http://localhost:8501
python tests.py           # 50/50 checks
```

The app reads the workbooks from `campusplus-drive/` and never writes to them. The demo date is fixed at 31 Oct 2026.

## AI use

**Claude Code wrote the code from our PRD and build spec.** Claude helped draft the analysis.

The team reviewed every rule against the sources and re-derived every number with scripts. The optional runtime extractor (`claude-haiku-5-5`) is off by default, and the fixed rules always decide.
