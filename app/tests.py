"""Golden tests (build-context.md section 9). Run: `python tests.py`. The UI calls run_tests().

If a test fails because the data disagrees with an expectation, report it; the data is the source of truth.
"""
import os
import sys

import parser as P
from data import load_data
from mock_emails import CANCEL_TEXT, build_emails, parity_customer
from rules import evaluate, make_request

_seen_outcomes = []  # every decision produced by the tests, for test 6


def _eval(req, data, log=None):
    dec = evaluate(req, data, log)
    _seen_outcomes.append((req["id"], dec["outcome"]))
    return dec


def _check(name, cond, detail):
    return {"test": name, "passed": bool(cond), "detail": detail}


def _short(dec):
    return f"{dec['outcome']} {dec['rule_id']} fault={dec['fault']}"


# ---------------------------------------------------------------- section 9 tests

def t1_post_cancellation_refunds(data):
    out = []
    owner = data["transactions"].set_index("transaction_id").customer_id
    expected_fault = {"TX0404": "Company", "TX0512": "Company", "TX0676": "Company", "TX0677": "Company",
                      "TX0899": "System"}
    for tx, fault in expected_fault.items():
        dec = _eval(make_request("chat", owner[tx], "refund", f"Refund {tx} please", transaction_id=tx), data)
        ok = dec["outcome"] == "AUTO_APPROVED" and dec["rule_id"] == "R3" and dec["fault"] == fault
        out.append(_check(f"1. {tx} ({owner[tx]}) refund -> AUTO_APPROVED R3, fault {fault}", ok, _short(dec)))
    return out


def t2_open_request_charges(data):
    out = []
    cases = [("CUS0052", "2026-08-14", "Company"), ("CUS0052", "2026-09-13", "Company"),
             ("CUS0052", "2026-10-13", "Company"), ("CUS0107", "2026-10-26", "System")]
    for cid, date, fault in cases:
        dec = _eval(make_request("email", cid, "refund", "charged while my cancellation was open",
                                 mentioned_date=date), data)
        ok = dec["outcome"] == "NEEDS_REVIEW" and dec["rule_id"] == "R4" and dec["fault"] == fault
        out.append(_check(f"2. {cid} renewal {date} -> R4, fault {fault}", ok,
                          f"{_short(dec)} on {dec['facts']['target_tx_ids']}"))
    # The other two R4 customers from the PRD (fault not fixed by the spec, so only the rule is asserted).
    for cid, date in [("CUS0207", "2026-10-24"), ("CUS0010", "2026-08-07")]:
        dec = _eval(make_request("email", cid, "refund", "charged while cancelling", mentioned_date=date), data)
        ok = dec["outcome"] == "NEEDS_REVIEW" and dec["rule_id"] == "R4"
        out.append(_check(f"2+. {cid} renewal {date} -> R4 (PRD list)", ok,
                          f"{_short(dec)} on {dec['facts']['target_tx_ids']}"))
    return out


def t3_charge_before_request(data):
    dec = _eval(make_request("email", "CUS0140", "refund", "I shouldn't have been charged on 1 Aug, I tried to "
                             "cancel.", mentioned_date="2026-08-01"), data)
    ok = dec["outcome"] == "NEEDS_REVIEW" and dec["rule_id"] == "R5" and "D1" in dec["allowed_codes"]
    return [_check("3. CUS0140 1 Aug renewal (CMP047) -> R5, D1 allowed", ok,
                   f"{_short(dec)}, allowed {dec['allowed_codes']}")]


def t4_blocked_codes(data):
    dec = _eval(make_request("chat", "CUS0024", "refund", "Refund TX0404", transaction_id="TX0404"), data)
    ok = "D1" in dec["blocked_codes"] and "D2" in dec["blocked_codes"]
    return [_check("4. CUS0024 / TX0404 -> D1 and D2 blocked", ok,
                   "; ".join(f"{k}: {v}" for k, v in dec["blocked_codes"].items() if k in ("D1", "D2")) or "none")]


def t5_channel_parity(data):
    """Engine-level parity: identical request content via chat and email. Parser-level parity is added in P3."""
    out = []
    for cid, intent, text, kw in [("CUS0001", "cancel", "Please cancel my membership.", {}),
                                  ("CUS0107", "cancel", "Please cancel, your page keeps failing.", {}),
                                  ("CUS0024", "refund", "Refund TX0404", {"transaction_id": "TX0404"})]:
        a = _eval(make_request("chat", cid, intent, text, **kw), data)
        b = _eval(make_request("email", cid, intent, text, **kw), data)
        same = (a["outcome"], a["rule_id"], a["fault"]) == (b["outcome"], b["rule_id"], b["fault"])
        out.append(_check(f"5. Parity {cid} {intent}: chat == email", same, f"chat {_short(a)} | email {_short(b)}"))
    return out


def t6_never_auto_deny(data):
    """Every decision made by the tests, plus a full sweep of the data, is AUTO_APPROVED or NEEDS_REVIEW."""
    sweep = []
    t = data["transactions"]
    for _, tx in t[t.charge_type == "Renewal"].iterrows():
        d = evaluate(make_request("chat", tx.customer_id, "refund", "", transaction_id=tx.transaction_id), data)
        sweep.append(d)
    for i, cid in enumerate(data["subscriptions"].customer_id):
        # every customer for cancel/refund; R6-only intents on a sample (they skip the rules)
        for intent in ("cancel", "refund") + (("renewal_query", "other") if i % 15 == 0 else ()):
            sweep.append(evaluate(make_request("email", cid, intent, ""), data))
    sweep.append(evaluate(make_request("email", None, "refund", "refund please"), data))
    outcomes = {o for _, o in _seen_outcomes} | {d["outcome"] for d in sweep}
    ok = outcomes <= {"AUTO_APPROVED", "NEEDS_REVIEW"}
    out = [_check("6. No path produces DENIED without a human", ok,
                  f"{len(_seen_outcomes) + len(sweep)} decisions; outcomes seen: {sorted(outcomes)}")]

    # Data sweep: the engine finds exactly the cases in the findings (5 x R3, 6 x R4) across all 619 renewals.
    rr = [d for d in sweep[:(t.charge_type == "Renewal").sum()]]
    r3 = sorted(x for d in rr if d["rule_id"] == "R3" for x in d["facts"]["target_tx_ids"])
    r4 = sorted(x for d in rr if d["rule_id"] == "R4" for x in d["facts"]["target_tx_ids"])
    out.append(_check("6+. Sweep of all renewals: exactly 5 x R3", r3 == ["TX0404", "TX0512", "TX0676", "TX0677",
                                                                         "TX0899"], f"R3 = {r3}"))
    out.append(_check("6+. Sweep of all renewals: exactly 6 x R4", len(r4) == 6, f"R4 = {r4}"))
    return out


def t5b_parser_parity(data):
    """Full pipeline parity: the same text typed in chat and sent by email -> identical decision."""
    out = []
    emails = build_emails(data)  # registers the parity sender
    sender = {e["customer_id"]: e["from_email"] for e in emails}
    for cid, text in [(parity_customer(data), CANCEL_TEXT),
                      ("CUS0107", "Your cancel page keeps failing, I tried twice in October and still got charged."),
                      ("CUS0024", "I want a refund for my August charge")]:
        rc, dc = P.process_message(text, "chat", data, customer_id=cid)
        re_, de = P.process_message(text, "email", data, sender=sender[cid])
        _seen_outcomes.extend([(rc["id"], dc["outcome"]), (re_["id"], de["outcome"])])
        same = ((rc["customer_id"], rc["intent"], rc["transaction_id"]) == (re_["customer_id"], re_["intent"],
                                                                           re_["transaction_id"])
                and (dc["outcome"], dc["rule_id"], dc["fault"]) == (de["outcome"], de["rule_id"], de["fault"]))
        out.append(_check(f"5. Parser parity {cid}: '{text[:32]}...' chat == email", same,
                          f"chat {_short(dc)} | email {_short(de)}"))
    return out


# ---------------------------------------------------------------- parser + mock inbox (P3)

def t7_mock_inbox(data):
    out = []
    for e in build_emails(data):
        req, dec = P.process_message(e["body"], "email", data, sender=e["from_email"])
        _seen_outcomes.append((req["id"], dec["outcome"]))
        exp = e["expect"]
        ok = (req["customer_id"] == e["customer_id"]
              and (dec["rule_id"], dec["outcome"], dec["fault"]) == (exp["rule"], exp["outcome"], exp["fault"]))
        out.append(_check(f"7. Inbox {e['id']} {e['customer_id']} -> {exp['rule']} {exp['outcome']}, "
                          f"fault {exp['fault']}", ok,
                          f"{req['customer_id']} {req['intent']} tx={req['transaction_id']} -> {_short(dec)}"))
    return out


def t8_parser_units(data):
    out = []
    cases = [  # text, expected intent, tx, date (YYYY-MM-DD or None)
        ("I want a refund for my August charge", "refund", "TX0404", None),   # month -> CUS0024's renewal
        ("Please cancel my membership", "cancel", None, None),
        ("I want to cancel and get my money back", "refund", None, None),     # refund wins
        ("Why is it £9.99 now?", "renewal_query", None, None),
        ("hello there", "other", None, None),
        ("Refund TX0404 please", "refund", "TX0404", None),
        ("charged 14/08/2026", "refund", None, "2026-08-14"),
        ("You charged me on 14 Aug", "refund", None, "2026-08-14"),
        ("charged on August 20th", "refund", None, "2026-08-20"),
        ("I cancelled on 10 July but was charged on 20 Aug", "refund", None, "2026-08-20"),  # cancel date ignored
    ]
    for text, intent, tx, date in cases:
        r = P.parse(text, "chat", customer_id="CUS0024", data=data)
        got = (r["intent"], r["transaction_id"], r["mentioned_date"].strftime("%Y-%m-%d")
               if r["mentioned_date"] is not None else None)
        out.append(_check(f"8. Parse '{text}'", got == (intent, tx, date), f"got {got}"))

    r = P.parse("refund for CUS0140 please", "email", sender="unknown@nowhere.example", data=data)
    out.append(_check("8. Email: customer ID from body beats sender lookup", r["customer_id"] == "CUS0140",
                      str(r["customer_id"])))
    r = P.parse("refund please", "email", sender="unknown@nowhere.example", data=data)
    out.append(_check("8. Email from unknown sender, no ID -> no customer (R6/D3 path)", r["customer_id"] is None,
                      str(r["customer_id"])))
    r = P.parse("I am CUS0140, refund please", "chat", customer_id="CUS0024", data=data)
    out.append(_check("8. Chat: typed ID can't switch the logged-in account", r["customer_id"] == "CUS0024",
                      str(r["customer_id"])))
    return out


def t9_llm_fallback(data):
    """The LLM toggle can never break the pipeline: no key -> regex; API failure -> regex. No network used."""
    out = []
    saved_key, saved_avail, saved_extract = os.environ.pop("ANTHROPIC_API_KEY", None), P.llm_available, P.llm_extract
    try:
        r = P.parse("refund TX0404", "chat", customer_id="CUS0024", data=data, use_llm=True)
        out.append(_check("9. LLM on, no API key -> regex used", r["parsed_by"] == "regex"
                          and r["transaction_id"] == "TX0404", r["parse_notes"][0]))

        def boom(text):
            raise ConnectionError("simulated outage")
        P.llm_available, P.llm_extract = (lambda: True), boom
        r = P.parse("refund TX0404", "chat", customer_id="CUS0024", data=data, use_llm=True)
        out.append(_check("9. LLM call fails -> falls back to regex, same fields", r["parsed_by"] ==
                          "regex (LLM fallback)" and r["transaction_id"] == "TX0404", r["parse_notes"][0]))
    finally:
        P.llm_available, P.llm_extract = saved_avail, saved_extract
        if saved_key is not None:
            os.environ["ANTHROPIC_API_KEY"] = saved_key
    return out


# ---------------------------------------------------------------- extra rule coverage

def t_extra(data):
    out = []
    dec = _eval(make_request("chat", "CUS0024", "cancel", "cancel my membership"), data)
    out.append(_check("x. Already cancelled (CUS0024) -> R2 auto-approved, flags TX0404",
                      dec["rule_id"] == "R2" and dec["outcome"] == "AUTO_APPROVED"
                      and any("TX0404" in n for n in dec["notes"]), _short(dec)))

    cid = data["subscriptions"].sort_values("signup_date").customer_id.iloc[-1]
    dec = _eval(make_request("chat", cid, "cancel", "cancel"), data)
    out.append(_check(f"x. Cooling-off ({cid}, newest signup) -> R0, fault Company, refund to review",
                      dec["rule_id"] == "R0" and dec["fault"] == "Company" and dec["followup"], _short(dec)))

    dec = _eval(make_request("chat", "CUS0107", "cancel", "cancel please"), data)
    out.append(_check("x. CUS0107 cancel -> R1, earlier failed online attempts -> fault System",
                      dec["rule_id"] == "R1" and dec["fault"] == "System", _short(dec)))

    dec = _eval(make_request("email", None, "refund", "refund me"), data)
    out.append(_check("x. Unknown sender -> R6 review, D3 allowed",
                      dec["rule_id"] == "R6" and "D3" in dec["allowed_codes"], f"{_short(dec)} {dec['allowed_codes']}"))

    dec = _eval(make_request("chat", "CUS0024", "refund", "refund", transaction_id="TX0001"), data)
    out.append(_check("x. Transaction belonging to another customer -> R6 review", dec["rule_id"] == "R6",
                      _short(dec)))

    dec = _eval(make_request("chat", "CUS0140", "refund", "Why is the price £9.99? I expected the offer.",
                             mentioned_date="2026-08-01"), data)
    out.append(_check("x. Checkout B price complaint -> review with CCR reg 14 note, not a D1 default",
                      dec["outcome"] == "NEEDS_REVIEW" and any("CCR reg 14" in n for n in dec["notes"])
                      and "D1/D2" in dec["suggested_action"], _short(dec)))

    first = _eval(make_request("chat", "CUS0001", "cancel", "cancel"), data)
    log = [{**first, "customer_id": "CUS0001", "intent": "cancel"}]
    again = _eval(make_request("email", "CUS0001", "cancel", "cancel"), data, log)
    out.append(_check("x. Second cancel in session -> R2 via session log, D4 allowed",
                      again["rule_id"] == "R2" and "D4" in again["allowed_codes"], _short(again)))
    return out


def run_tests():
    _seen_outcomes.clear()
    data = load_data()
    results = []
    for fn in (t1_post_cancellation_refunds, t2_open_request_charges, t3_charge_before_request, t4_blocked_codes,
               t5_channel_parity, t5b_parser_parity, t7_mock_inbox, t8_parser_units, t9_llm_fallback, t_extra,
               t6_never_auto_deny):
        try:
            results += fn(data)
        except Exception as e:  # a crash is a failure, not a stopped run
            results.append(_check(f"{fn.__name__} crashed", False, repr(e)))
    return results


if __name__ == "__main__":
    res = run_tests()
    w = max(len(r["test"]) for r in res)
    for r in res:
        print(f"{'PASS' if r['passed'] else 'FAIL'}  {r['test']:<{w}}  {r['detail']}")
    n = sum(r["passed"] for r in res)
    print(f"\n{n}/{len(res)} passed")
    sys.exit(0 if n == len(res) else 1)
