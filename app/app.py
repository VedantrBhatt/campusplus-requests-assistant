"""CampusPlus Requests Assistant - Streamlit UI (build-context.md section 8).

Run from the project folder:  streamlit run app/app.py
Chat and email go through the same parser + rules (parser.process_message). The engine never
denies: a human denies only with a reason code that the records don't contradict.
"""
import copy
from datetime import datetime

import pandas as pd
import streamlit as st

from data import AS_OF, load_data_uncached
from mock_emails import build_emails, parity_customer, CANCEL_TEXT
from parser import LLM_MODEL, llm_available, process_message
from reasons import REASON_CODES, code_status, customer_message, denial_message, human_approval_message
from rules import d2s

st.set_page_config(page_title="CampusPlus Requests Assistant", page_icon="📨", layout="wide")


@st.cache_resource(show_spinner="Loading CampusPlus records...")
def get_data():
    # cache_resource keeps one shared copy (read-only), so the rules engine's per-customer index stays warm.
    return load_data_uncached()


DATA = get_data()
SS = st.session_state
SS.setdefault("log", [])            # list of LogEntry dicts, newest last
SS.setdefault("chat", {})           # customer_id -> [{"role", "text" | "rid"}]
SS.setdefault("email_results", {})  # email id -> latest request_id
SS.setdefault("test_results", None)
SS.setdefault("emails", build_emails(DATA))
PARITY_CID = parity_customer(DATA)

OUTCOME_BADGE = {"AUTO_APPROVED": "🟢 Auto-approved", "NEEDS_REVIEW": "🟠 Needs human review"}
STATUS_ICON = {"Approved": "✅", "Denied": "⛔", "Pending review": "🕵️"}
RULE_NAMES = {"R0": "Cooling-off cancellation", "R1": "Cancel", "R2": "Already cancelled",
              "R3": "Charge after cancellation", "R4": "Charge during open request",
              "R5": "Charge before any request", "R6": "Unclear / needs info"}


# ---------------------------------------------------------------- log helpers

def now_stamp():
    """Demo clock: the as-of date with the real time of day (keeps ordering readable)."""
    return f"{AS_OF:%Y-%m-%d} {datetime.now():%H:%M:%S}"


def get_entry(rid):
    return next((e for e in SS.log if e["request_id"] == rid), None)


def effective_of(dec):
    if dec.get("new_cancellation"):
        return dec["new_cancellation"]["effective_date"]
    if dec["rule_id"] == "R2":
        return dec["facts"]["effective_date"]
    return None


def record(req, dec):
    """Turn a Request + Decision into a LogEntry (section 3) and append it."""
    auto = dec["outcome"] == "AUTO_APPROVED"
    stamp = now_stamp()
    entry = {
        "request_id": req["id"], "channel": req["channel"], "customer_id": req["customer_id"],
        "intent": req["intent"], "transaction_id": req["transaction_id"],
        "mentioned_date": d2s(req["mentioned_date"]), "raw_text": req["raw_text"],
        "parsed_by": req.get("parsed_by", "regex"),
        "request": req, "decision": dec,
        "new_cancellation": dec.get("new_cancellation"),
        "final_status": "Approved" if auto else "Pending review",
        "decided_by": "rules" if auto else None,
        "reason_code": None,
        "customer_message": customer_message(dec),
        "timestamps": {"received": stamp, "confirmed": stamp, "effective": effective_of(dec)},
        "note": "",
    }
    SS.log.append(entry)

    # R0: the cancellation is auto-approved, the refund amount goes to a human as its own queue item.
    if dec.get("followup"):
        f = dec["followup"]
        child = copy.deepcopy(dec)
        child.update(request_id=f"{req['id']}-RF", outcome="NEEDS_REVIEW", new_cancellation=None, followup=f,
                     summary=f"Cooling-off refund: confirm the amount. Suggested: {f['suggested']} "
                             f"£{f['amount']:.2f} ({', '.join(f['tx_ids'])}).")
        child["facts"].update(intent="refund", target_tx_ids=f["tx_ids"],
                              target_dates=[t["transaction_date"] for t in dec["evidence"]["transactions"]
                                            if t["transaction_id"] in f["tx_ids"]])
        child["allowed_codes"], child["blocked_codes"] = code_status(child, DATA, SS.log)
        SS.log.append({**entry, "request_id": child["request_id"], "intent": "refund", "decision": child,
                       "new_cancellation": None, "final_status": "Pending review", "decided_by": None,
                       "customer_message": customer_message(child),
                       "timestamps": {"received": stamp, "confirmed": None, "effective": None},
                       "note": f"Follow-up to {req['id']} (cooling-off refund)"})
    return entry


def run_pipeline(text, channel, customer_id=None, sender=None):
    req, dec = process_message(text, channel, DATA, SS.log, customer_id=customer_id, sender=sender,
                               use_llm=SS.get("use_llm", False))
    return record(req, dec)


def reopen(rid):
    e = get_entry(rid)
    e.update(final_status="Pending review", decided_by=None,
             note=f"Reopened by agent (was auto-approved under {e['decision']['rule_id']})")
    SS.focus = rid  # open this one in the review queue


def approve(rid):
    e = get_entry(rid)
    msg = human_approval_message(e["decision"])
    e.update(final_status="Approved", decided_by="human", reason_code=None, customer_message=msg)
    e["timestamps"]["confirmed"] = now_stamp()


def deny(rid):
    e = get_entry(rid)
    code = SS.get(f"code_{rid}")
    allowed, blocked = code_status(e["decision"], DATA, SS.log)
    if code in blocked:  # belt and braces: the button is disabled too
        st.toast(f"{code} is blocked: {blocked[code]}", icon="⛔")
        return
    e["decision"]["allowed_codes"], e["decision"]["blocked_codes"] = allowed, blocked
    e.update(final_status="Denied", decided_by="human", reason_code=code,
             customer_message=denial_message(code, e["decision"]))
    e["timestamps"]["confirmed"] = now_stamp()


# ---------------------------------------------------------------- shared rendering

def badge(text, color="green"):
    if hasattr(st, "badge"):
        st.badge(text, color=color)
    else:
        st.markdown(f":{color}-background[{text}]")


def decision_header(e):
    d = e["decision"]
    status = e["final_status"]
    who = {"rules": "by the rules", "human": "by a human", None: ""}[e["decided_by"]]
    return (f"{STATUS_ICON[status]} **{status}** {who} · {OUTCOME_BADGE[d['outcome']]} · "
            f"**{d['rule_id']}** {RULE_NAMES.get(d['rule_id'], '')} · fault: **{d['fault']}**"
            + (f" · code **{e['reason_code']}**" if e["reason_code"] else ""))


def show_reasoning(d):
    for i, step in enumerate(d["reasoning"], 1):
        st.markdown(f"{i}. {step}")


def show_evidence(d):
    ev = d["evidence"]
    targets = set(d["facts"]["target_tx_ids"])
    t1, t2, t3 = st.tabs([f"Transactions ({len(ev['transactions'])})",
                          f"Cancellations ({len(ev['cancellations'])})", f"Complaints ({len(ev['complaints'])})"])
    with t1:
        if ev["transactions"]:
            df = pd.DataFrame(ev["transactions"])
            df.insert(0, "in dispute", df.transaction_id.map(lambda t: "◀" if t in targets else ""))
            st.dataframe(df, hide_index=True, width="stretch")
        else:
            st.caption("No records.")
    for tab, key in ((t2, "cancellations"), (t3, "complaints")):
        with tab:
            if ev[key]:
                st.dataframe(pd.DataFrame(ev[key]), hide_index=True, width="stretch")
            else:
                st.caption("No records.")


# ---------------------------------------------------------------- layout

st.title("📨 CampusPlus Requests Assistant")
st.info("Demo with fictional CampusPlus data. As-of date 31 Oct 2026.", icon="ℹ️")

with st.sidebar:
    st.header("Settings")
    has_llm = llm_available()
    st.toggle(f"Use Claude extractor ({LLM_MODEL})", key="use_llm", disabled=not has_llm,
              help="Extraction only; the fixed rules still decide. Falls back to regex on any failure."
              if has_llm else "Set ANTHROPIC_API_KEY to enable. Regex extractor is the default.")
    st.caption("Parser: " + ("Claude, with regex fallback" if SS.get("use_llm") else "regex (default)"))
    st.divider()
    pending = sum(e["final_status"] == "Pending review" for e in SS.log)
    st.metric("Requests logged", len(SS.log))
    st.metric("Waiting for review", pending)
    if st.button("Reset session", width="stretch"):
        for k in ("log", "chat", "email_results", "test_results"):
            SS.pop(k, None)
        st.rerun()
    st.divider()
    st.caption("Principles: the model only extracts; fixed rules decide; clear customer-favourable cases are "
               "auto-approved; **nothing is auto-denied**; a human denies only with a reason code the records "
               "don't contradict.")

tab_chat, tab_inbox, tab_review, tab_log, tab_tests = st.tabs(
    ["💬 Customer chat", "📥 Company inbox", f"🕵️ Review queue ({pending})", "📜 Audit log", "✅ Tests"])

# ---------------------------------------------------------------- 1. chat
with tab_chat:
    subs = DATA["subscriptions"].sort_values("customer_id")
    labels = {r.customer_id: f"{r.customer_id} · {r.subscription_status} · checkout {r.checkout_version}"
              for r in subs.itertuples()}
    SS.setdefault("chat_customer", "CUS0024")

    # Callbacks run before the page is drawn, so the sidebar counts and queue badge are current.
    def send_chat(cid, text):
        if not text or not text.strip():
            return
        msgs = SS.chat.setdefault(cid, [])
        msgs.append({"role": "user", "text": text})
        e = run_pipeline(text, "chat", customer_id=cid)
        msgs.append({"role": "assistant", "rid": e["request_id"]})

    def queue_example(cid, text):
        SS.chat_customer = cid
        send_chat(cid, text)

    def on_chat_submit():
        send_chat(SS.chat_customer, SS.get("chat_in"))

    left, right = st.columns([2, 1])
    with left:
        cid = st.selectbox("Logged in as (simulated login)", list(labels), key="chat_customer",
                           format_func=labels.get)
    with right:
        st.caption("Try an example")
        st.button("CUS0024: refund my August charge", on_click=queue_example,
                  args=("CUS0024", "I want a refund for my August charge"), width="stretch")
        st.button(f"{PARITY_CID}: cancel (parity demo with inbox EM6)", on_click=queue_example,
                  args=(PARITY_CID, CANCEL_TEXT), width="stretch")

    history = st.container(height=460)
    st.chat_input(f"Message CampusPlus support as {cid}...", key="chat_in", on_submit=on_chat_submit)

    with history:
        msgs = SS.chat.get(cid, [])
        if not msgs:
            st.caption("No messages yet. Type a request (cancel, refund, a question about a charge) or use an "
                       "example.")
        for m in msgs:
            if m["role"] == "user":
                st.chat_message("user").write(m["text"])
                continue
            e = get_entry(m["rid"])
            d = e["decision"]
            with st.chat_message("assistant"):
                st.markdown(decision_header(e))
                st.markdown(f"**{d['summary']}**")
                st.write(e["customer_message"])
                with st.expander("Extracted request (what the parser saw)"):
                    req = e["request"]
                    st.json({k: (d2s(v) if k in ("mentioned_date", "received_at") else v) for k, v in req.items()})
                with st.expander("Reasoning chain"):
                    show_reasoning(d)
                if e["final_status"] == "Approved" and e["decided_by"] == "rules":
                    st.button("Agent: reopen for human review", key=f"reopen_{e['request_id']}",
                              on_click=reopen, args=(e["request_id"],),
                              help="Lets an agent try to override. Reason codes the records contradict stay "
                                   "blocked.")

# ---------------------------------------------------------------- 2. inbox
with tab_inbox:
    c1, c2 = st.columns([3, 1])
    with c1:
        badge("Same engine as chat")
        st.caption("Mock inbox built from real complaint cases. In production the same parser would read the "
                   "support mailbox (Gmail / Outlook API); nothing else changes.")

    def process_email(em):
        e = run_pipeline(em["body"], "email", sender=em["from_email"])
        SS.email_results[em["id"]] = e["request_id"]

    with c2:
        def process_all():
            for em in SS.emails:
                if em["id"] not in SS.email_results:
                    process_email(em)
        st.button("Process all", width="stretch", on_click=process_all)

    for em in SS.emails:
        with st.container(border=True):
            a, b = st.columns([4, 1])
            with a:
                st.markdown(f"**{em['subject']}** · from {em['from_name']} &lt;{em['from_email']}&gt;")
                st.write(em["body"])
            with b:
                done = em["id"] in SS.email_results
                st.button("Process again" if done else "Process", key=f"proc_{em['id']}", on_click=process_email,
                          args=(em,), width="stretch", type="secondary" if done else "primary")
            rid = SS.email_results.get(em["id"])
            if rid:
                e = get_entry(rid)
                st.markdown(f"`{rid}` → " + decision_header(e))
                st.caption(e["decision"]["summary"])
                with st.expander("Reasoning chain and reply"):
                    show_reasoning(e["decision"])
                    st.markdown("**Reply to customer:**")
                    st.write(e["customer_message"])

# ---------------------------------------------------------------- 3. review queue
with tab_review:
    queue = [e for e in SS.log if e["final_status"] == "Pending review"]
    if not queue:
        st.success("Queue is empty. Requests that need a human appear here (R4, R5, R6, cooling-off refunds, "
                   "checkout B price questions, reopened items).")
    for i, e in enumerate(queue):
        d, rid = e["decision"], e["request_id"]
        title = (f"{rid} · {e['channel']} · {e['customer_id'] or 'unknown sender'} · {e['intent']} · "
                 f"{d['rule_id']} {RULE_NAMES.get(d['rule_id'], '')} · fault {d['fault']}")
        with st.expander(("🔁 " if rid == SS.get("focus") else "") + title,
                         expanded=(i == 0 or rid == SS.get("focus"))):
            if e["note"]:
                st.caption(e["note"])
            st.markdown(f"**{d['summary']}**")
            st.info(f"Suggested action: {d['suggested_action']}", icon="💡")
            for n in d["notes"]:
                st.warning(n, icon="⚖️")
            st.markdown(f"> {e['raw_text']}" if e["raw_text"] else "")
            col1, col2 = st.columns([3, 2])
            with col1:
                st.markdown("**Reasoning chain**")
                show_reasoning(d)
                st.markdown("**Evidence (company records)**")
                show_evidence(d)
            with col2:
                st.markdown("**Decision**")
                action = st.radio("Action", ["Approve", "Deny with a reason code"], key=f"act_{rid}",
                                  horizontal=True)
                if action == "Approve":
                    preview = human_approval_message(d)
                    st.text_area("Customer message preview", preview, height=150, disabled=True,
                                 key=f"prev_a_{rid}")
                    st.button("Confirm approval", key=f"ok_{rid}", type="primary", on_click=approve, args=(rid,))
                else:
                    allowed, blocked = code_status(d, DATA, SS.log)
                    if not allowed:
                        st.error("Every reason code is blocked by the records: this request cannot be denied. "
                                 "Approve it or escalate.", icon="⛔")
                    codes = list(REASON_CODES)
                    code = st.radio(
                        "Reason code (blocked codes are disabled; the records contradict them)", codes,
                        key=f"code_{rid}", index=codes.index(allowed[0]) if allowed else 0,
                        format_func=lambda c: (f"🚫 {c} · {REASON_CODES[c]['title']} (blocked)" if c in blocked
                                               else f"{c} · {REASON_CODES[c]['title']}"),
                        captions=[f"Blocked: {blocked[c]}" if c in blocked else "Available" for c in codes])
                    if code in blocked:
                        st.error(f"{code} cannot be used: {blocked[code]}", icon="🚫")
                    else:
                        d_preview = {**d, "blocked_codes": blocked}
                        st.text_area("Customer message preview", denial_message(code, d_preview), height=260,
                                     disabled=True, key=f"prev_d_{rid}_{code}")
                    st.button("Confirm denial", key=f"deny_{rid}", type="primary", on_click=deny, args=(rid,),
                              disabled=code in blocked)

# ---------------------------------------------------------------- 4. audit log
with tab_log:
    if not SS.log:
        st.caption("Nothing logged yet. Use the chat or the inbox.")
    else:
        rows = [{
            "request_id": e["request_id"], "channel": e["channel"], "customer": e["customer_id"],
            "intent": e["intent"], "rule": e["decision"]["rule_id"], "engine outcome": e["decision"]["outcome"],
            "fault": e["decision"]["fault"], "final status": e["final_status"], "decided_by": e["decided_by"],
            "code": e["reason_code"], "received": e["timestamps"]["received"],
            "confirmed": e["timestamps"]["confirmed"], "effective": e["timestamps"]["effective"],
            "summary": e["decision"]["summary"], "parsed_by": e["parsed_by"],
            "reasoning": " | ".join(e["decision"]["reasoning"]), "customer_message": e["customer_message"],
        } for e in SS.log]
        df = pd.DataFrame(rows)

        m = st.columns(5)
        m[0].metric("Requests", len(df))
        m[1].metric("Auto-approved", int((df["engine outcome"] == "AUTO_APPROVED").sum()))
        m[2].metric("Sent to review", int((df["engine outcome"] == "NEEDS_REVIEW").sum()))
        m[3].metric("Human-denied", int((df["final status"] == "Denied").sum()))
        m[4].metric("Auto-denied", 0, help="Always 0: the engine cannot deny.")
        st.markdown("**By fault:** " + " · ".join(f"{k}: {v}" for k, v in df.fault.value_counts().items()))

        f1, f2 = st.columns(2)
        ch = f1.multiselect("Channel", sorted(df.channel.unique()), default=sorted(df.channel.unique()))
        fl = f2.multiselect("Fault", sorted(df.fault.unique()), default=sorted(df.fault.unique()))
        view = df[df.channel.isin(ch) & df.fault.isin(fl)]
        st.dataframe(view.drop(columns=["reasoning", "customer_message"]), hide_index=True,
                     width="stretch")
        st.download_button("Download log as CSV", view.to_csv(index=False).encode(), "campusplus_audit_log.csv",
                           "text/csv")

        st.markdown("**Inspect an entry**")
        pick = st.selectbox("Request", view.request_id.tolist()[::-1], label_visibility="collapsed")
        if pick:
            e = get_entry(pick)
            st.markdown(decision_header(e))
            st.markdown(f"> {e['raw_text']}" if e["raw_text"] else "")
            show_reasoning(e["decision"])
            st.markdown("**Message sent to customer:**")
            st.write(e["customer_message"])

# ---------------------------------------------------------------- 5. tests
with tab_tests:
    st.caption("Golden cases from the findings (section 9), parser and inbox cases, channel parity, and a sweep "
               "of every renewal in the data. Takes a few seconds.")
    if st.button("Run golden tests", type="primary"):
        from tests import run_tests
        with st.spinner("Running..."):
            SS.test_results = run_tests()
    if SS.test_results:
        res = pd.DataFrame(SS.test_results)
        n = int(res.passed.sum())
        (st.success if n == len(res) else st.error)(f"{n}/{len(res)} passed")
        res.insert(0, "result", res.pop("passed").map({True: "✅ PASS", False: "❌ FAIL"}))
        st.dataframe(res, hide_index=True, width="stretch", height=600)
