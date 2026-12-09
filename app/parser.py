"""One parser for chat and email -> Request dict. The parser only EXTRACTS; rules.py decides.

Default: regex/keyword extractor (no network, can't fail on a key).
Optional: Claude (claude-haiku-5-5) extractor, only if ANTHROPIC_API_KEY is set. It returns JSON
matching a fixed schema; IDs it returns must literally appear in the text, and any failure
falls back to the regex extractor.

process_message() is the single entry point used by both the chat tab and the inbox tab.
"""
import os
import re
from typing import Literal, Optional

import pandas as pd

from data import AS_OF
from rules import evaluate, make_request

LLM_MODEL = "claude-haiku-5-5"
DATA_YEAR = 2026

CUS_RE = re.compile(r"\bCUS\s?(\d{4})\b", re.I)
TX_RE = re.compile(r"\bTX\s?(\d{4})\b", re.I)

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
     "november", "december"], start=1)}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})
MONTHS["sept"] = 9
MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?" \
      r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
DATE_PATTERNS = [
    # 2026-08-14
    (re.compile(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})\b"), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
    # 14/08/2026, 14/08/26, 14/08
    (re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b"),
     lambda m: (_year(m[3]), int(m[2]), int(m[1]))),
    # 14 Aug, 14th August 2026
    (re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + MON + r"\.?(?:\s+(20\d\d))?\b", re.I),
     lambda m: (_year(m[3]), MONTHS[m[2].lower()[:4] if m[2].lower().startswith("sept") else m[2].lower()[:3]],
                int(m[1]))),
    # Aug 14, August 14th
    (re.compile(r"\b" + MON + r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(20\d\d))?", re.I),
     lambda m: (_year(m[3]), MONTHS[m[1].lower()[:4] if m[1].lower().startswith("sept") else m[1].lower()[:3]],
                int(m[2]))),
]
MONTH_ONLY = re.compile(r"\b" + MON + r"\b", re.I)

# Intent keywords (build-context section 4). Refund wins over cancel.
REFUND_RE = re.compile(r"\brefund|money back|\bcharg(e|ed|es|ing)\b|overcharg|\bbilled\b|\bpaid twice\b", re.I)
CANCEL_RE = re.compile(r"\bcancel|\bstop (my |the )?(membership|subscription)|\bend (my |the )?(membership|"
                       r"subscription)|\bunsubscribe|\bterminate", re.I)
RENEW_RE = re.compile(r"\brenew|\bprice\b|why\b.*£?9\.99|\b9\.99\b", re.I)
# Words that make a clause about the charge vs about the cancellation attempt.
CHARGE_WORDS = re.compile(r"charg|billed|\btook\b|\btaken\b|payment|\bpaid\b|renewal|debit|£", re.I)
CANCEL_WORDS = re.compile(r"cancel|unsubscrib|emailed|\btried\b|request", re.I)


def _year(y):
    if not y:
        return DATA_YEAR
    y = int(y)
    return y + 2000 if y < 100 else y


def _clauses(text):
    return [c for c in re.split(r"[.;!?\n]|,|\bbut\b|\bhowever\b", text, flags=re.I) if c.strip()]


def classify_intent(text):
    if REFUND_RE.search(text):
        return "refund"
    if CANCEL_RE.search(text):
        return "cancel"
    if RENEW_RE.search(text):
        return "renewal_query"
    return "other"


def extract_dates(text):
    """Return (charge_dates, cancel_dates, charge_months, cancel_months).

    A date in a clause that talks about the charge is the disputed charge date; a date in a clause
    that only talks about cancelling is the customer's claimed cancellation date (kept as a note).
    """
    charge, cancel, charge_m, cancel_m = [], [], [], []
    for clause in _clauses(text):
        is_charge = bool(CHARGE_WORDS.search(clause))
        is_cancel = bool(CANCEL_WORDS.search(clause)) and not is_charge
        spans, found = [], []
        for pat, conv in DATE_PATTERNS:
            for m in pat.finditer(clause):
                if any(a <= m.start() < b for a, b in spans):
                    continue
                try:
                    y, mo, d = conv(m)
                    found.append(pd.Timestamp(year=y, month=mo, day=d))
                    spans.append(m.span())
                except (ValueError, KeyError):
                    pass
        months = []
        for m in MONTH_ONLY.finditer(clause):
            if any(a <= m.start() < b for a, b in spans):
                continue
            w = m[1].lower()
            if w == "may" and not re.search(r"\b(in|of|during|since|from)\s+may\b", clause, re.I):
                continue  # "may" is usually the verb
            months.append(MONTHS[w[:4] if w.startswith("sept") else w[:3]])
        (cancel if is_cancel else charge).extend(found)
        (cancel_m if is_cancel else charge_m).extend(months)
    return charge, cancel, charge_m, cancel_m


def _renewal_in_month(data, cid, month):
    if data is None or not cid:
        return None
    t = data["transactions"]
    hits = t[(t.customer_id == cid) & (t.charge_type == "Renewal") & (t.transaction_date.dt.month == month)
             & (t.transaction_date.dt.year == DATA_YEAR)]
    return hits.sort_values("transaction_date")


def _finalise(fields, text, channel, customer_id, sender, received_at, data, notes, parsed_by):
    """Shared post-processing for both extractors: customer resolution and month -> renewal."""
    from mock_emails import SENDER_MAP  # local import: mock_emails imports nothing from here

    cid = None
    if channel == "chat":
        cid = customer_id  # the logged-in customer; IDs typed in chat don't switch accounts
        if fields.get("customer_id") and fields["customer_id"] != customer_id:
            notes.append(f"Message mentions {fields['customer_id']} but the chat is logged in as {customer_id}; "
                         f"using {customer_id}.")
    else:
        cid = fields.get("customer_id")
        if cid:
            notes.append(f"Customer {cid} taken from the email body.")
        elif sender and sender.lower() in SENDER_MAP:
            cid = SENDER_MAP[sender.lower()]
            notes.append(f"Customer {cid} matched from sender address (registered email).")
        elif customer_id:
            cid = customer_id
        else:
            notes.append("No customer ID in the body and the sender is not a registered address.")

    tx, date = fields.get("transaction_id"), fields.get("mentioned_date")
    month = fields.get("mentioned_month")
    if not tx and date is None and month:
        hits = _renewal_in_month(data, cid, month)
        name = pd.Timestamp(year=DATA_YEAR, month=month, day=1).strftime("%B")
        if hits is not None and len(hits) == 1:
            tx = hits.iloc[0].transaction_id
            notes.append(f"'{name}' matched to {cid}'s renewal in that month: {tx} "
                         f"({hits.iloc[0].transaction_date:%d %b}).")
        elif hits is not None and len(hits) > 1:
            date = pd.Timestamp(year=DATA_YEAR, month=month, day=1)
            notes.append(f"'{name}' has {len(hits)} renewals for {cid}; passing the month to the rules.")
        else:
            notes.append(f"No renewal for {cid or 'this sender'} in {name}.")

    req = make_request(channel, cid, fields["intent"], text, transaction_id=tx, mentioned_date=date,
                       received_at=received_at)
    req["parsed_by"] = parsed_by
    req["parse_notes"] = notes
    return req


# ---------------------------------------------------------------- regex extractor (default)

def regex_extract(text):
    notes = []
    cus = [f"CUS{m}" for m in CUS_RE.findall(text)]
    txs = [f"TX{m}" for m in TX_RE.findall(text)]
    charge_dates, cancel_dates, charge_months, cancel_months = extract_dates(text)
    if len(txs) > 1:
        notes.append(f"Several transactions mentioned ({', '.join(txs)}); using the first.")
    if cancel_dates or cancel_months:
        said = [f"{d.day} {d:%b}" for d in cancel_dates] + \
               [pd.Timestamp(year=DATA_YEAR, month=m, day=1).strftime("%B") for m in cancel_months]
        notes.append(f"Customer says they tried to cancel around {', '.join(said)} (claim; checked against "
                     f"the records, not used as the charge date).")
    return {
        "customer_id": cus[0] if cus else None,
        "intent": classify_intent(text),
        "transaction_id": txs[0] if txs else None,
        "mentioned_date": charge_dates[0] if charge_dates else None,
        "mentioned_month": None if charge_dates else (charge_months[0] if charge_months else None),
    }, notes


# ---------------------------------------------------------------- optional LLM extractor

def llm_available():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
        return True
    except ImportError:
        return False


LLM_SYSTEM = (
    "You extract fields from a customer message to CampusPlus, a student subscription (GBP 2.99 first 30 days, "
    "then GBP 9.99 every 30 days). Today is 31 Oct 2026; all dates are in 2026. Extract only; do not judge.\n"
    "- intent: 'refund' if they dispute a charge or want money back (this wins if they also want to cancel); "
    "'cancel' if they want to cancel/stop/end the membership; 'renewal_query' for questions about renewal or "
    "price; otherwise 'other'.\n"
    "- customer_id: an ID like CUS0024 only if it appears in the message, else null.\n"
    "- transaction_id: an ID like TX0404 only if it appears in the message, else null.\n"
    "- charge_date: YYYY-MM-DD of the CHARGE being disputed, only if a day is given. A date when the customer "
    "says they tried to cancel is NOT a charge date.\n"
    "- charge_month: 1-12 if only a month is given for the disputed charge, else null."
)


def llm_extract(text):
    import anthropic
    from pydantic import BaseModel

    class Extraction(BaseModel):
        intent: Literal["cancel", "refund", "renewal_query", "other"]
        customer_id: Optional[str]
        transaction_id: Optional[str]
        charge_date: Optional[str]
        charge_month: Optional[int]

    client = anthropic.Anthropic(timeout=8.0, max_retries=1)
    resp = client.messages.parse(
        model=LLM_MODEL,
        max_tokens=1024,
        output_config={"effort": "low"},
        system=LLM_SYSTEM,
        messages=[{"role": "user", "content": text}],
        output_format=Extraction,
    )
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        raise RuntimeError(f"no structured output (stop_reason={resp.stop_reason})")
    x = resp.parsed_output

    notes = []
    upper = text.upper().replace(" ", "")

    def grounded(val, pattern, label):
        # The model may not invent IDs: keep one only if it literally appears in the message.
        if not val:
            return None
        val = val.strip().upper().replace(" ", "")
        if re.fullmatch(pattern, val) and val in upper:
            return val
        notes.append(f"LLM returned {label} '{val}', which is not in the message; ignored.")
        return None

    date = None
    if x.charge_date:
        try:
            date = pd.Timestamp(x.charge_date)
        except ValueError:
            notes.append(f"LLM returned an unreadable date '{x.charge_date}'; ignored.")
    month = x.charge_month if x.charge_month and 1 <= x.charge_month <= 12 and date is None else None
    return {
        "customer_id": grounded(x.customer_id, r"CUS\d{4}", "customer ID"),
        "intent": x.intent,
        "transaction_id": grounded(x.transaction_id, r"TX\d{4}", "transaction ID"),
        "mentioned_date": date,
        "mentioned_month": month,
    }, notes


# ---------------------------------------------------------------- public API

def parse(text, channel, customer_id=None, sender=None, received_at=None, data=None, use_llm=False):
    """Text -> Request. channel is 'chat' or 'email'. data lets month-only mentions resolve to a renewal."""
    received_at = received_at if received_at is not None else AS_OF
    if use_llm:
        if not llm_available():
            fields, notes = regex_extract(text)
            notes.insert(0, "LLM extractor requested but ANTHROPIC_API_KEY is not set; used regex.")
            return _finalise(fields, text, channel, customer_id, sender, received_at, data, notes, "regex")
        try:
            fields, notes = llm_extract(text)
            return _finalise(fields, text, channel, customer_id, sender, received_at, data,
                             [f"Extracted by {LLM_MODEL}."] + notes, "llm")
        except Exception as e:  # any API, network, schema or refusal failure -> regex
            fields, notes = regex_extract(text)
            notes.insert(0, f"LLM extractor failed ({type(e).__name__}); fell back to regex.")
            return _finalise(fields, text, channel, customer_id, sender, received_at, data, notes,
                             "regex (LLM fallback)")
    fields, notes = regex_extract(text)
    return _finalise(fields, text, channel, customer_id, sender, received_at, data, notes, "regex")


def process_message(text, channel, data, log=None, customer_id=None, sender=None, use_llm=False):
    """The one pipeline both channels use: parse -> rules. Returns (request, decision)."""
    req = parse(text, channel, customer_id=customer_id, sender=sender, data=data, use_llm=use_llm)
    return req, evaluate(req, data, log)
