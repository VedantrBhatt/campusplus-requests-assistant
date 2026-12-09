"""Denial reason codes D1-D5, the blocking logic, and customer message templates.

A human can only deny by picking one of these codes. A code is BLOCKED when the
company's own records contradict it, so it cannot be used to rubber-stamp a denial.

Clause text is quoted from CampusPlus Membership Terms v T1 (fictional), so the
customer sees the words, not just a clause number (CRA 2015 s68 transparency).
Legal team owns the wording: edit the strings, not the logic.
"""

ESCALATION = (
    "If you disagree, reply with any evidence, or raise a formal complaint. "
    "You can also contact your card issuer about a chargeback or the Citizens Advice consumer helpline."
)

CLAUSES = {
    "4.4": ("Your Membership renews automatically every 30 days for a further Billing Period. We will take the "
            "Standard Price on each renewal date unless your cancellation has become effective under clause 7."),
    "7.1": ("You can cancel at any time in Account Settings (Membership > Manage), or by emailing support "
            "from your registered email address, quoting your account number."),
    "7.2": ("A successfully processed cancellation takes effect on its recorded effective date. No further "
            "scheduled renewal is payable on or after that date. You may continue to use Benefits until the end "
            "of the Billing Period already paid for."),
    "7.3": ("If processing is unsuccessful or pending, contact support and keep a record of your request; the "
            "status and timing of a disputed charge may need investigation."),
    "8.1": ("Except as set out in these Terms or where the law requires otherwise, payments are non-refundable, "
            "including for any unused part of a Billing Period."),
    "8.5": "We will refund charges taken in error.",
}


def _quote(*nums):
    return " ".join(f'Membership Terms cl {n}: "{CLAUSES[n]}"' for n in nums)


# ---------------------------------------------------------------- blocking rules
# Each takes (decision, data, log) and returns a reason string if BLOCKED, else None.
# They read only decision["facts"], which rules.evaluate fills from the records.

def _blocked_d1(decision, data, log):
    f = decision["facts"]
    if not f["target_tx_ids"]:
        return "No charge is in dispute, so 'charge taken before any request' does not apply."
    hits = [f"{tx}: earlier attempt {', '.join(ids)}" for tx, ids in f["attempts_on_or_before"].items() if ids]
    if hits:
        return "Records show a cancellation attempt on or before the charge date (" + "; ".join(hits) + ")."
    return None


def _blocked_d2(decision, data, log):
    f = decision["facts"]
    if not f["target_tx_ids"]:
        return "No charge is in dispute, so 'period already paid' does not apply."
    eff = f["effective_date"]
    if eff:
        late = [tx for tx, d in zip(f["target_tx_ids"], f["target_dates"]) if d >= eff]
        if late:
            return (f"Charge {', '.join(late)} was taken on or after the effective cancellation date {eff} "
                    f"(cl 7.2: no renewal is payable on or after that date).")
    return None


def _blocked_d3(decision, data, log):
    f = decision["facts"]
    if f["customer_matched"]:
        return f"The request is matched to account {f['customer_id']} in the subscriptions records."
    return None


def _blocked_d4(decision, data, log):
    f = decision["facts"]
    own = decision["request_id"].split("-")[0]  # follow-up items (REQ0007-RF) belong to their parent
    for e in log or []:
        if e.get("request_id", "").split("-")[0] == own:
            break  # only decisions logged BEFORE this request count as "already processed"
        if e.get("customer_id") == f["customer_id"] and e.get("intent") == f["intent"]:
            return None
    return f"No earlier decision in the log for {f['customer_id'] or 'this sender'} / {f['intent']}."


def _blocked_d5(decision, data, log):
    f = decision["facts"]
    if f["parser_found_tx"] or f["parser_found_date"]:
        what = []
        if f["parser_found_tx"]:
            what.append(f"transaction {f['parser_found_tx']}")
        if f["parser_found_date"]:
            what.append(f"date {f['parser_found_date']}")
        return "The request already gives " + " and ".join(what) + "."
    return None


REASON_CODES = {
    "D1": {
        "title": "Charge predates any cancellation request",
        "customer_reason": ("The charge was taken before any cancellation request. Membership renews until it is "
                            "successfully cancelled."),
        "clause": _quote("4.4"),
        "next_step": "To stop future renewals, cancel in Account Settings or reply 'cancel' to this message.",
        "escalation": ESCALATION,
        "blocked_if": _blocked_d1,
    },
    "D2": {
        "title": "Period already paid, no partial refund",
        "customer_reason": ("This period was already paid and your access continues to the end of it, so no "
                            "partial refund is due."),
        "clause": _quote("7.2", "8.1"),
        "next_step": "Your access continues until the period end shown above.",
        "escalation": ESCALATION,
        "blocked_if": _blocked_d2,
    },
    "D3": {
        "title": "Cannot match request to an account",
        "customer_reason": ("We couldn't match this request to an account. Please reply from your registered email "
                            "or include your customer ID."),
        "clause": _quote("7.1"),
        "next_step": "Reply with your customer ID (it starts with CUS).",
        "escalation": ESCALATION,
        "blocked_if": _blocked_d3,
    },
    "D4": {
        "title": "Duplicate: already processed",
        "customer_reason": "This request was already processed (see reference).",
        "clause": "",
        "next_step": "Your earlier request reference is quoted above.",
        "escalation": ESCALATION,
        "blocked_if": _blocked_d4,
    },
    "D5": {
        "title": "Need more information",
        "customer_reason": "We need more information: the transaction ID or charge date.",
        "clause": _quote("7.3"),
        "next_step": "Reply with the transaction ID (starts with TX) or the date of the charge.",
        "escalation": ESCALATION,
        "blocked_if": _blocked_d5,
    },
}


def code_status(decision, data, log=None):
    """Return (allowed_codes, blocked_codes{code: why})."""
    allowed, blocked = [], {}
    for code, spec in REASON_CODES.items():
        why = spec["blocked_if"](decision, data, log)
        if why:
            blocked[code] = why
        else:
            allowed.append(code)
    return allowed, blocked


# ---------------------------------------------------------------- customer messages

def denial_message(code, decision):
    if code in decision.get("blocked_codes", {}):
        raise ValueError(f"{code} is blocked: {decision['blocked_codes'][code]}")
    spec = REASON_CODES[code]
    parts = [f"Reference {decision['request_id']}.", spec["customer_reason"]]
    if spec["clause"]:
        parts.append(spec["clause"])
    parts += [spec["next_step"], spec["escalation"]]
    return "\n\n".join(parts)


APPROVAL_TEMPLATES = {
    "R0": ("Your cancellation is confirmed, effective {effective}. You are within the 14-day cooling-off period. "
           "A member of our team will confirm your refund amount shortly."),
    "R1": ("Your cancellation is confirmed, effective {effective}. No further renewals will be taken. "
           "Your access continues until {access_end}."),
    "R2": ("Your membership is already cancelled, effective {effective} (ref {cancellation_id}). "
           "Your access continued until {access_end}. No renewal is payable on or after the effective date."),
    "R3": ("We are refunding {amount_text} for {tx_text}. It was charged after your cancellation took effect "
           "on {effective}, which our Terms do not allow (cl 7.2). " + f'Membership Terms cl 8.5: "{CLAUSES["8.5"]}"'),
}

REVIEW_MESSAGE = ("We've received your request (ref {request_id}) and a member of our team is reviewing it against "
                  "your account records. We'll reply in writing with the outcome and the reasons.")


def approval_message(decision):
    tpl = APPROVAL_TEMPLATES.get(decision["rule_id"])
    if not tpl:
        return REVIEW_MESSAGE.format(request_id=decision["request_id"])
    return f"Reference {decision['request_id']}. " + tpl.format(**decision.get("message_fields", {}))


def human_approval_message(decision):
    """Message when an agent approves a NEEDS_REVIEW item."""
    ref = f"Reference {decision['request_id']}. "
    txs = decision["facts"]["target_tx_ids"]
    if decision["facts"]["intent"] == "refund" or decision.get("followup") or decision["rule_id"] == "R0":
        amounts = {t["transaction_id"]: t["amount"] for t in decision["evidence"]["transactions"]}
        total = sum(amounts.get(t, 0) for t in txs)
        if txs:
            return (ref + f"We have reviewed your request and are refunding £{total:,.2f} for {', '.join(txs)}. "
                    f'Membership Terms cl 8.5: "{CLAUSES["8.5"]}"')
    return ref + "We have reviewed your request against your account records and approved it. " + \
        "We'll confirm any next steps in writing."


def customer_message(decision, code=None):
    """Message for the decision's current state: approval, review acknowledgement, or a human denial."""
    if code:
        return denial_message(code, decision)
    if decision["outcome"] == "AUTO_APPROVED":
        return approval_message(decision)
    return REVIEW_MESSAGE.format(request_id=decision["request_id"])
