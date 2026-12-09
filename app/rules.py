"""Fixed rules engine: evaluate(request, data, log) -> Decision.

The engine never denies. Outcomes are AUTO_APPROVED (clear case in the customer's
favour) or NEEDS_REVIEW (a human decides; a denial needs a non-blocked reason code).
Every reasoning step cites the record IDs it used.

Rules (build-context.md section 5):
  Refund:  R3 charge after cancellation -> auto refund
           R4 charge during an open (Failed/Pending) request -> review, refund likely
           R5 charge before any request -> review, D1 available
  Cancel:  R2 already cancelled -> confirm
           R0 within 14-day cooling-off -> cancel, refund amount to review
           R1 otherwise -> cancel now, access to end of paid period
  Other:   R6 unclear / renewal query / unknown customer -> review
"""
import itertools
import re

import pandas as pd

from data import AS_OF
from reasons import code_status

FAULTS = ("System", "Company", "Customer", "Undetermined", "N/A")
OPEN_OUTCOMES = ("Failed", "Pending")
COOLING_OFF_DAYS = 14
S69 = "Ambiguous: consumer-favourable reading applied (CRA 2015 s69)."
CHECKOUT_B_NOTE = "Checkout B hid the £9.99 renewal in fine print (CCR reg 14)."
# "About price" = a pricing complaint, not just quoting the £9.99 amount that was charged.
PRICE_RE = re.compile(r"\bprice\b|\bpricing\b|why\b.*9\.99|expect\w*\b.*2\.99|\boffer\b|didn'?t (know|realis|realiz)"
                      r"|\bsurpris|\bhidden\b|\bfine print\b", re.I)

_req_counter = itertools.count(1)


# ---------------------------------------------------------------- small helpers

def d2s(d):
    """Timestamp -> 'YYYY-MM-DD' (sortable, used in facts/evidence)."""
    return None if d is None or pd.isna(d) else pd.Timestamp(d).strftime("%Y-%m-%d")


def nice(d):
    """Timestamp -> '20 Aug 2026' for reasoning text."""
    if d is None or pd.isna(d):
        return "-"
    d = pd.Timestamp(d)
    return f"{d.day} {d:%b %Y}"


def money(x):
    return f"£{x:,.2f}"


def make_request(channel, customer_id, intent, raw_text="", transaction_id=None, mentioned_date=None,
                 received_at=None, request_id=None):
    """Build a Request dict (section 3). The parser (P3) produces the same shape."""
    clean = lambda v: v.strip().upper() if isinstance(v, str) and v.strip() else None
    return {
        "id": request_id or f"REQ{next(_req_counter):04d}",
        "channel": channel,
        "customer_id": clean(customer_id),
        "intent": intent,
        "transaction_id": clean(transaction_id),
        "mentioned_date": pd.Timestamp(mentioned_date) if mentioned_date is not None else None,
        "raw_text": raw_text,
        "received_at": pd.Timestamp(received_at) if received_at is not None else AS_OF,
    }


def _records(df):
    def conv(v):
        if isinstance(v, pd.Timestamp):
            return d2s(v)
        return None if v is None or (not isinstance(v, str) and pd.isna(v)) else v
    return [{k: conv(v) for k, v in row.items()} for row in df.to_dict("records")]


_INDEX = {}


def _by_customer(data, table):
    """Per-customer slices of a table, built once per loaded dataset (keeps each evaluate() fast)."""
    key = (id(data[table]), table)
    if key not in _INDEX:
        if len(_INDEX) > 12:  # Streamlit reruns can hand us fresh copies; don't grow forever
            _INDEX.clear()
        df = data[table]
        _INDEX[key] = ({cid: g for cid, g in df.groupby("customer_id", sort=False)}, df.iloc[0:0])
    groups, empty = _INDEX[key]
    return lambda cid: groups.get(cid, empty)


# ---------------------------------------------------------------- record helpers (section 5)

def cancellations(cid, data, log=None):
    """Customer's cancellation attempts: workbook rows plus rows written in this session (never the xlsx)."""
    rows = _by_customer(data, "cancellations")(cid)
    session = [e["new_cancellation"] for e in (log or []) if e.get("new_cancellation")
               and e["new_cancellation"]["customer_id"] == cid]
    if session:
        extra = pd.DataFrame(session)
        for col in ("attempt_date", "effective_date"):
            extra[col] = pd.to_datetime(extra[col])
        rows = pd.concat([rows, extra[[col for col in rows.columns if col in extra.columns]]], ignore_index=True)
    return rows.sort_values(["attempt_date", "cancellation_id"]).reset_index(drop=True)


def first_attempt(canc):
    return None if canc.empty else canc.iloc[0]


def effective_date(canc):
    """Earliest effective date of a Successful cancellation, with its row."""
    ok = canc[(canc.outcome == "Successful") & canc.effective_date.notna()]
    if ok.empty:
        return None, None
    row = ok.sort_values("effective_date").iloc[0]
    return row.effective_date, row


def charges(cid, data):
    return _by_customer(data, "transactions")(cid).sort_values("transaction_date").reset_index(drop=True)


def renewals(cid, data):
    tx = charges(cid, data)
    return tx[tx.charge_type == "Renewal"].reset_index(drop=True)


def attempt_fault(row):
    """Fault for an incomplete attempt: failed online save = System, unanswered (Pending) = Company."""
    if row.outcome == "Failed" and row.method == "Online":
        return "System"
    if row.outcome == "Pending":
        return "Company"
    return "Undetermined"


def describe_attempt(row):
    msg = f" '{row.response_message}'" if isinstance(row.response_message, str) and row.response_message else ""
    eff = f", effective {nice(row.effective_date)}" if pd.notna(row.effective_date) else ""
    return f"Attempt {row.cancellation_id} ({row.method}) on {nice(row.attempt_date)}: {row.outcome}{eff}.{msg}"


def period_end(cid, data, on_or_before, strictly_before=False):
    """End of the paid 30-day period covering a date: latest charge (renewal or initial) + 29 days."""
    tx = charges(cid, data)
    mask = tx.transaction_date < on_or_before if strictly_before else tx.transaction_date <= on_or_before
    paid = tx[mask]
    if paid.empty:
        return None, None
    start = paid.iloc[-1]
    return start.transaction_date + pd.Timedelta(days=29), start


def is_price_request(request):
    return request["intent"] == "renewal_query" or bool(PRICE_RE.search(request.get("raw_text") or ""))


# ---------------------------------------------------------------- charge assessment (R3/R4/R5)

def assess_charge(tx, canc, eff, eff_row):
    """Classify one charge. Returns dict(rule, fault, steps, tx)."""
    d = tx.transaction_date
    steps = [f"Charge {tx.transaction_id} ({tx.charge_type}) {money(tx.amount)} taken {nice(d)} (transactions)."]

    if eff is not None and d >= eff:
        gap = (d - eff).days
        fault = "Company" if gap >= 2 else "System"
        steps += [
            f"{describe_attempt(eff_row)}",
            f"{tx.transaction_id} is {gap} day(s) on/after the effective date {nice(eff)}. Terms cl 7.2: no "
            f"scheduled renewal is payable on or after that date, so this charge was taken in error (cl 8.5).",
            f"Fault: {fault}. " + ("Charged 2+ days after the effective date, so not processing lag."
                                   if fault == "Company" else "Charged within 1 day of the effective date: "
                                   "consistent with processing lag."),
        ]
        return {"rule": "R3", "fault": fault, "steps": steps, "tx": tx}

    prior = canc[canc.attempt_date <= d]
    if not prior.empty:
        for _, a in prior.iterrows():
            steps.append(describe_attempt(a))
        same_day = prior[prior.attempt_date == d]
        if not same_day.empty:
            steps.append(f"Attempt {', '.join(same_day.cancellation_id)} and charge {tx.transaction_id} share the "
                         f"date {nice(d)}; the order is unknown, so the attempt is treated as coming first. " + S69)
        latest = prior.iloc[-1]
        fault = attempt_fault(latest)
        steps += [
            f"No cancellation was effective on or before {nice(d)}, but a request was open: {tx.transaction_id} "
            f"came {(d - prior.iloc[0].attempt_date).days} day(s) after the first attempt "
            f"{prior.iloc[0].cancellation_id}.",
            "Terms cl 7.3: an unsuccessful or pending request needs investigation. A clear request to cancel "
            "points to a refund (CRA 2015 s69). Refund likely; a human confirms.",
            f"Fault: {fault} (latest prior attempt {latest.cancellation_id} was {latest.outcome}"
            f"{' via ' + latest.method if isinstance(latest.method, str) else ''}"
            + (": the online page failed to save it)." if fault == "System"
               else ": no reply was recorded)." if fault == "Company" else ")."),
        ]
        return {"rule": "R4", "fault": fault, "steps": steps, "tx": tx}

    later = canc[canc.attempt_date > d]
    if later.empty:
        steps.append("No cancellation attempt on record for this customer.")
    else:
        fa = later.iloc[0]
        steps.append(f"First cancellation attempt {fa.cancellation_id} was on {nice(fa.attempt_date)}, "
                     f"{(fa.attempt_date - d).days} day(s) after this charge.")
    steps += [
        "Terms cl 4.4: membership renews until a cancellation is effective. The records show no request before "
        "this charge, so the charge looks valid.",
        "Fault: Customer (likely). Human to check any evidence the customer gives.",
    ]
    return {"rule": "R5", "fault": "Customer", "steps": steps, "tx": tx}


# ---------------------------------------------------------------- main entry

def evaluate(request, data, log=None):
    log = log or []
    cid = request.get("customer_id")
    subs = data["subscriptions"]
    sub_rows = subs[subs.customer_id == cid] if cid else subs.iloc[0:0]
    sub = sub_rows.iloc[0] if len(sub_rows) else None

    dec = {
        "request_id": request["id"],
        "outcome": "NEEDS_REVIEW",
        "rule_id": "R6",
        "rules_fired": [],
        "summary": "",
        "reasoning": [],
        "evidence": {"transactions": [], "cancellations": [], "complaints": []},
        "fault": "Undetermined",
        "suggested_action": "",
        "allowed_codes": [],
        "blocked_codes": {},
        "facts": {
            "customer_id": cid,
            "intent": request["intent"],
            "customer_matched": sub is not None,
            "target_tx_ids": [],
            "target_dates": [],
            "attempts_on_or_before": {},
            "effective_date": None,
            "parser_found_tx": request.get("transaction_id"),
            "parser_found_date": d2s(request.get("mentioned_date")),
        },
        "message_fields": {},
        "notes": [],
        "new_cancellation": None,
        "followup": None,
    }
    R = dec["reasoning"]
    R.append(f"Request {request['id']} via {request['channel']}, received {nice(request['received_at'])}; "
             f"parsed intent '{request['intent']}'"
             + (f", transaction {request['transaction_id']}" if request.get("transaction_id") else "")
             + (f", date {nice(request['mentioned_date'])}" if request.get("mentioned_date") is not None else "")
             + (f" (parser: {request['parsed_by']})" if request.get("parsed_by") else "") + ".")
    for note in request.get("parse_notes") or []:
        R.append(f"Parser: {note}")

    if sub is None:
        R.append("No customer ID given." if not cid else f"{cid} is not in the subscriptions records.")
        _r6(dec, "Cannot match the request to an account.", "Ask the sender for their customer ID (D3 available).")
        return _finish(dec, request, data, log)

    canc = cancellations(cid, data, log)
    eff, eff_row = effective_date(canc)
    dec["facts"]["effective_date"] = d2s(eff)
    R.append(f"Account {cid}: signed up {nice(sub.signup_date)}, checkout {sub.checkout_version}, contract "
             f"{sub.contract_version}, status {sub.subscription_status} (subscriptions).")

    intent = request["intent"]
    if intent == "refund":
        _refund(dec, request, data, sub, canc, eff, eff_row)
    elif intent == "cancel":
        _cancel(dec, request, data, sub, canc, eff, eff_row, log)
    else:
        why = ("Renewal / price question: a human answers it." if intent == "renewal_query"
               else "Intent not recognised as cancel or refund.")
        R.append(why)
        _r6(dec, why, "Reply to the customer's question; ask what outcome they want.")

    # Checkout B price-clarity flag (CCR reg 14): price disputes always go to a human, never default to D1/D2.
    if sub.checkout_version == "B" and is_price_request(request) and dec["rule_id"] not in ("R0", "R1", "R2", "R3"):
        dec["outcome"] = "NEEDS_REVIEW"
        dec["notes"].append(CHECKOUT_B_NOTE)
        R.append(f"{cid} signed up via checkout B and the request is about price. {CHECKOUT_B_NOTE} "
                 "The customer may not be bound by the renewal price (reg 14(4)); human review required.")
        dec["suggested_action"] = ("Review price disclosure for checkout B (CCR reg 14). Do not default to D1/D2; "
                                   "consider a refund. " + dec["suggested_action"])
    return _finish(dec, request, data, log)


def _r6(dec, summary, action):
    dec.update(outcome="NEEDS_REVIEW", rule_id="R6", fault="Undetermined", summary=summary, suggested_action=action)
    dec["rules_fired"] = ["R6"]


def _resolve_targets(request, data, cid, R):
    """Which charge(s) is the customer disputing? Returns (DataFrame, problem or None)."""
    tx_all = charges(cid, data)
    tid = request.get("transaction_id")
    if tid:
        t = data["transactions"]
        hit = t[t.transaction_id == tid]
        if hit.empty:
            return None, f"Transaction {tid} does not exist in the records."
        if hit.iloc[0].customer_id != cid:
            return None, f"Transaction {tid} belongs to a different account, not {cid}."
        R.append(f"Target charge {tid} identified from the request.")
        return hit, None
    md = request.get("mentioned_date")
    if md is not None:
        exact = tx_all[tx_all.transaction_date == md]
        if not exact.empty:
            R.append(f"Target charge matched by date {nice(md)}: {', '.join(exact.transaction_id)}.")
            return exact, None
        month = tx_all[(tx_all.transaction_date.dt.month == md.month) & (tx_all.transaction_date.dt.year == md.year)
                       & (tx_all.charge_type == "Renewal")]
        if not month.empty:
            R.append(f"No charge on {nice(md)}; matched the renewal in {md:%B %Y}: {', '.join(month.transaction_id)}.")
            return month, None
        return None, f"No charge on {cid}'s account on or near {nice(md)}."
    return pd.DataFrame(), None  # none identified -> scan every renewal


def _refund(dec, request, data, sub, canc, eff, eff_row):
    R, cid = dec["reasoning"], sub.customer_id
    targets, problem = _resolve_targets(request, data, cid, R)
    if problem:
        R.append(problem)
        _r6(dec, problem, "Ask the customer to confirm the transaction ID or charge date (D5 may apply).")
        return

    if targets.empty:
        rens = renewals(cid, data)
        if rens.empty:
            R.append(f"No renewal charges on {cid}'s account; only the initial payment.")
            _r6(dec, "No renewal charge to assess.", "Ask which charge the customer means.")
            return
        items = [assess_charge(tx, canc, eff, eff_row) for _, tx in rens.iterrows()]
        disputable = [i for i in items if i["rule"] in ("R3", "R4")]
        R.append(f"No charge identified; checked all {len(items)} renewal(s): "
                 + ", ".join(f"{i['tx'].transaction_id}={i['rule']}" for i in items) + ".")
        items = disputable or [items[-1]]
        if not disputable:
            R.append(f"None conflict with the cancellation records; assessing the latest, "
                     f"{items[0]['tx'].transaction_id}.")
    else:
        items = [assess_charge(tx, canc, eff, eff_row) for _, tx in targets.iterrows()]

    for i in items:
        R.extend(s for s in i["steps"] if s not in R)  # don't repeat the same attempt line per charge
    f = dec["facts"]
    f["target_tx_ids"] = [i["tx"].transaction_id for i in items]
    f["target_dates"] = [d2s(i["tx"].transaction_date) for i in items]
    f["attempts_on_or_before"] = {i["tx"].transaction_id: list(canc[canc.attempt_date <= i["tx"].transaction_date]
                                                               .cancellation_id) for i in items}
    dec["rules_fired"] = sorted({i["rule"] for i in items})
    _complaint_steps(dec, data, cid, f["target_tx_ids"])

    r3 = [i for i in items if i["rule"] == "R3"]
    rest = [i for i in items if i["rule"] != "R3"]
    r3_txt = ", ".join(f"{i['tx'].transaction_id} ({money(i['tx'].amount)})" for i in r3)
    if not rest:
        total = sum(i["tx"].amount for i in r3)
        fault = "Company" if any(i["fault"] == "Company" for i in r3) else "System"
        dec.update(outcome="AUTO_APPROVED", rule_id="R3", fault=fault,
                   summary=f"Refund {money(total)} approved: {', '.join(i['tx'].transaction_id for i in r3)} charged "
                           f"after the cancellation took effect.",
                   suggested_action=f"Refund {money(total)} for {', '.join(i['tx'].transaction_id for i in r3)}.")
        dec["message_fields"] = {"amount_text": money(total), "tx_text": ", ".join(i["tx"].transaction_id for i in r3),
                                 "effective": nice(eff)}
        return

    primary = next((i for i in rest if i["rule"] == "R4"), rest[0])
    rule = primary["rule"]
    rest_txt = ", ".join(f"{i['tx'].transaction_id} ({money(i['tx'].amount)})" for i in rest)
    if rule == "R4":
        summary = f"Charge(s) {rest_txt} taken while a cancellation request was open. Refund likely."
        action = f"Refund likely for {rest_txt}: confirm the request was clear, then approve."
    else:
        summary = f"Charge(s) {rest_txt} taken before any cancellation request. Records support the charge."
        action = (f"Charge looks valid under cl 4.4. Check any evidence from the customer; D1 is available if you "
                  f"deny.")
    if r3:
        summary += f" Also: {r3_txt} qualifies for automatic refund (R3)."
        action = f"Refund {r3_txt} now (R3). " + action
    dec.update(outcome="NEEDS_REVIEW", rule_id=rule, fault=primary["fault"], summary=summary, suggested_action=action)


def _complaint_steps(dec, data, cid, tx_ids):
    mine = _by_customer(data, "complaints")(cid)
    linked = mine[mine.related_transaction_id.isin(tx_ids)]
    for _, c in linked.iterrows():
        dec["reasoning"].append(f"Complaint {c.complaint_id} ({c.category}, {c.resolution_status}, "
                                f"{nice(c.complaint_date)}) cites {c.related_transaction_id}. Its text is the "
                                f"customer's account; the decision rests on the records above.")
    if linked.empty and tx_ids:
        dec["reasoning"].append(f"No complaint on file cites {', '.join(tx_ids)}: this was found from the records, "
                                "not from a complaint.")


def _disputed_charge_note(dec, data, cid, canc, eff, eff_row):
    """On cancel requests, surface any charges R3/R4 would flag so they are not missed."""
    flagged = []
    for _, tx in renewals(cid, data).iterrows():
        a = assess_charge(tx, canc, eff, eff_row)
        if a["rule"] in ("R3", "R4"):
            flagged.append(f"{tx.transaction_id} ({nice(tx.transaction_date)}, {a['rule']})")
    if flagged:
        note = ("Charges on this account conflict with the cancellation records: " + ", ".join(flagged)
                + ". Open a refund check (R3 = automatic, R4 = review).")
        dec["reasoning"].append(note)
        dec["notes"].append(note)
        dec["suggested_action"] += " " + note
    return flagged


def _cancel(dec, request, data, sub, canc, eff, eff_row, log):
    R, cid = dec["reasoning"], sub.customer_id
    received = request["received_at"].normalize()

    if eff is not None:  # R2
        end, start = period_end(cid, data, eff, strictly_before=True)
        R.append(describe_attempt(eff_row))
        R.append(f"Cancellation {eff_row.cancellation_id} is effective {nice(eff)}. Access ran to the end of the paid "
                 f"period: {start.transaction_id if start is not None else 'signup'} {nice(start.transaction_date if start is not None else sub.signup_date)}"
                 f" + 29 days = {nice(end)}.")
        dec.update(outcome="AUTO_APPROVED", rule_id="R2", fault="N/A",
                   summary=f"Already cancelled: effective {nice(eff)} ({eff_row.cancellation_id}).",
                   suggested_action="Send confirmation restating the effective date.")
        dec["rules_fired"] = ["R2"]
        dec["message_fields"] = {"effective": nice(eff), "access_end": nice(end),
                                 "cancellation_id": eff_row.cancellation_id}
        _disputed_charge_note(dec, data, cid, canc, eff, eff_row)
        return

    # Earlier incomplete attempts (Failed / Pending) are logged with fault, never dropped.
    incomplete = canc[canc.outcome.isin(OPEN_OUTCOMES)]
    fault = "N/A"
    for _, a in incomplete.iterrows():
        f = attempt_fault(a)
        R.append(f"Earlier attempt {a.cancellation_id} on {nice(a.attempt_date)} was not completed ({a.outcome}, "
                 f"{a.method}). Fault: {f}.")
        fault = f
    if incomplete.empty:
        R.append("No earlier cancellation attempts on record.")

    end, start = period_end(cid, data, received)
    days = (received - sub.signup_date.normalize()).days
    new_id = f"CA-S{sum(1 for e in log if e.get('new_cancellation')) + 1:03d}"
    dec["new_cancellation"] = {
        "cancellation_id": new_id, "customer_id": cid, "attempt_date": d2s(received),
        "method": request["channel"].capitalize(), "outcome": "Successful",
        "response_message": "Cancelled via the Requests Assistant (session log).", "effective_date": d2s(received),
    }
    dec["message_fields"] = {"effective": nice(received), "access_end": nice(end)}

    if days <= COOLING_OFF_DAYS:  # R0
        initial = charges(cid, data)
        paid = initial[initial.transaction_date >= sub.signup_date]
        total = paid.amount.sum()
        R.append(f"Signed up {nice(sub.signup_date)}, {days} day(s) before the request: within the 14-day "
                 "cooling-off period (CCR 2013 Part 3; Terms cl 7.5).")
        R.append("Neither checkout screen mentions the 14-day cancellation right, so no deduction for service "
                 "used is supported. Fault: Company.")
        R.append(f"Cancellation {new_id} written to the session log, effective {nice(received)}. Payments so far: "
                 f"{', '.join(paid.transaction_id)} = {money(total)}.")
        dec.update(outcome="AUTO_APPROVED", rule_id="R0", fault="Company",
                   summary=f"Cancelled within cooling-off ({days} days). Refund amount goes to a human; "
                           f"full refund {money(total)} suggested.",
                   suggested_action=f"Confirm a full refund of {money(total)} ({', '.join(paid.transaction_id)}).")
        dec["rules_fired"] = ["R0"]
        dec["followup"] = {"type": "refund_review", "amount": float(total), "tx_ids": list(paid.transaction_id),
                           "suggested": "full refund"}
        return

    # R1
    R.append(f"Cancellation {new_id} written to the session log, effective {nice(received)} (the received date). "
             f"Same outcome for chat and email.")
    if start is not None:
        R.append(f"Current paid period started with {start.transaction_id} on {nice(start.transaction_date)}; "
                 f"access continues to {nice(end)} (D+29). No renewal is due on or after {nice(received)}.")
    dec.update(outcome="AUTO_APPROVED", rule_id="R1", fault=fault,
               summary=f"Cancelled, effective {nice(received)}. Access until {nice(end)}.",
               suggested_action="Send written confirmation (durable medium).")
    dec["rules_fired"] = ["R1"]
    _disputed_charge_note(dec, data, cid, canc, eff, eff_row)


def _finish(dec, request, data, log):
    cid = dec["facts"]["customer_id"]
    if dec["facts"]["customer_matched"]:
        dec["evidence"] = {
            "transactions": _records(charges(cid, data)),
            "cancellations": _records(cancellations(cid, data, log)),
            "complaints": _records(_by_customer(data, "complaints")(cid)[["complaint_id", "complaint_date", "category",
                                                           "resolution_status", "related_transaction_id",
                                                           "related_cancellation_id", "complaint_text"]]),
        }
    dec["suggested_action"] = dec["suggested_action"].strip()
    assert dec["outcome"] in ("AUTO_APPROVED", "NEEDS_REVIEW"), "engine must never deny"
    assert dec["fault"] in FAULTS
    dec["allowed_codes"], dec["blocked_codes"] = code_status(dec, data, log)
    return dec
