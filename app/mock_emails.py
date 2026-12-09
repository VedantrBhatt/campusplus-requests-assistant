"""Mock company inbox (build-context.md section 7). Fictional senders, real CampusPlus record IDs.

Email intake is simulated: in production the same parser would read from the Gmail/Outlook API.
SENDER_MAP stands in for "registered email -> account" lookup (Terms cl 7.1). All addresses are
fictional (.example domain) - no personal data.
"""
from data import AS_OF

FIXED_EMAILS = [
    {
        "id": "EM1", "customer_id": "CUS0024", "from_name": "Jordan Ellis", "from_email": "j.ellis@student.example",
        "subject": "Charged after I cancelled",
        "body": "Hi, I cancelled in July but you charged me £9.99 again on 20 Aug (TX0404). Refund please.",
        "expect": {"rule": "R3", "outcome": "AUTO_APPROVED", "fault": "Company"},
    },
    {
        "id": "EM2", "customer_id": "CUS0140", "from_name": "Priya Shah", "from_email": "p.shah@student.example",
        "subject": "Wrong charge on 1 August",
        "body": "I shouldn't have been charged on 1 Aug, I tried to cancel.",
        "expect": {"rule": "R5", "outcome": "NEEDS_REVIEW", "fault": "Customer"},
    },
    {
        "id": "EM3", "customer_id": "CUS0052", "from_name": "Sam Okafor", "from_email": "s.okafor@student.example",
        "subject": "Still being charged",
        "body": "I emailed to cancel on 24 July and never heard back, you've kept charging me.",
        "expect": {"rule": "R4", "outcome": "NEEDS_REVIEW", "fault": "Company"},
    },
    {
        "id": "EM4", "customer_id": "CUS0107", "from_name": "Alex Novak", "from_email": "a.novak@student.example",
        "subject": "Your cancel page is broken",
        "body": "Your cancel page keeps failing, I tried twice in October and still got charged.",
        "expect": {"rule": "R4", "outcome": "NEEDS_REVIEW", "fault": "System"},
    },
    {
        "id": "EM5", "customer_id": "CUS0138", "from_name": "Morgan Reid", "from_email": "m.reid@student.example",
        "subject": "Charged after cancelling",
        "body": "Charged 29 Sep after cancelling.",
        "expect": {"rule": "R3", "outcome": "AUTO_APPROVED", "fault": "Company"},
    },
]

CANCEL_TEXT = "Please cancel my membership."
PARITY_SENDER = "r.campbell@student.example"

# Registered address -> account. Built from the fixed emails plus the parity customer (set at load).
SENDER_MAP = {e["from_email"]: e["customer_id"] for e in FIXED_EMAILS}


def parity_customer(data):
    """A clean Active customer for the chat/email parity demo: no attempts, no complaints, past the
    14-day cooling-off window and with no renewal in dispute. Deterministic (first by ID)."""
    s, c, k = data["subscriptions"], data["cancellations"], data["complaints"]
    ok = s[(s.subscription_status == "Active")
           & ((AS_OF - s.signup_date).dt.days > 14)
           & ~s.customer_id.isin(c.customer_id)
           & ~s.customer_id.isin(k.customer_id)].sort_values("customer_id")
    return ok.customer_id.iloc[0]


def build_emails(data):
    cid = parity_customer(data)
    SENDER_MAP[PARITY_SENDER] = cid
    sixth = {
        "id": "EM6", "customer_id": cid, "from_name": "Riley Campbell", "from_email": PARITY_SENDER,
        "subject": "Cancel please", "body": CANCEL_TEXT,
        "expect": {"rule": "R1", "outcome": "AUTO_APPROVED", "fault": "N/A"},
    }
    return [dict(e) for e in FIXED_EMAILS] + [sixth]
