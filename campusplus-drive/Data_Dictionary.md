# CampusPlus Data Dictionary (extracted from Drive: Data Dictionary.pdf)

Fictional document created for the Legal Tech and Data Science Society hackathon. CampusPlus is not a real company.

The records cover 1 May-31 October 2026. IDs are text keys, prices are in GBP, and dates use the UK calendar. Billing runs in 30-day periods, not calendar months. A blank optional link means no event was linked.

## 01 Dataset Field Reference

### subscriptions.xlsx
| Field | Type | Description |
|---|---|---|
| customer_id | Text | Unique customer ID |
| plan | Text | Membership tier |
| signup_date | Date | Subscription start date |
| introductory_price | GBP decimal | Initial charge |
| introductory_period_days | Integer | Length of the introductory period |
| renewal_price | GBP decimal | Recurring charge after the introductory period |
| billing_period_days | Integer | Number of days between scheduled renewals |
| checkout_version | Text | Checkout screen shown at sign-up: A or B |
| contract_version | Text | Terms version |
| subscription_status | Text | Whether a successful cancellation was recorded by 31 October; it does not show when paid access ends |

### transactions.xlsx
| Field | Type | Description |
|---|---|---|
| transaction_id | Text | Unique payment event ID |
| customer_id | Text | Customer ID linking to subscriptions.xlsx |
| transaction_date | Date | Date the payment was recorded |
| amount | GBP decimal | Payment amount |
| charge_type | Text | Initial or Renewal |
| payment_status | Text | Recorded payment outcome |

### cancellations.xlsx
| Field | Type | Description |
|---|---|---|
| cancellation_id | Text | Unique cancellation attempt ID |
| customer_id | Text | Customer ID linking to subscriptions.xlsx |
| attempt_date | Date | Date of the attempt |
| method | Text | Online or Email |
| outcome | Text | Result of this attempt: Successful, Failed or Pending |
| response_message | Text | Response recorded for the attempt |
| effective_date | Date | Effective date for a successful cancellation; blank for other outcomes |

### complaints.xlsx
| Field | Type | Description |
|---|---|---|
| complaint_id | Text | Unique complaint ID |
| customer_id | Text | Customer ID linking to subscriptions.xlsx |
| complaint_date | Date | Date the complaint was submitted |
| category | Text | Broad issue category |
| complaint_text | Text | The customer's account of what happened |
| resolution_status | Text | Resolved, Unresolved or Pending; a status does not tell you whether money was refunded or fault admitted |
| related_transaction_id | Text | Optional link to a transaction mentioned in the complaint |
| related_cancellation_id | Text | Optional link to a relevant cancellation attempt |

## 02 How the files link together
2.1 customer_id connects each workbook to subscriptions.xlsx. A customer may have several payments, cancellation attempts or complaints. Transaction and cancellation IDs identify individual events. Complaint links refer to events for the same customer where a link was supplied.

## 03 Reading the records
3.1 Cancellations and access: Active and Cancelled describe whether a successful cancellation was recorded by 31 October. Future scheduled billing stops on or after a successful cancellation's effective date. Access can continue through the period already paid for. A 30-day period starting on D runs through D + 29; the next renewal is due on D + 30. Access expiry is derived from the billing dates; there is no separate access-expiry field.
3.2 Attempts and customers: Each cancellation row is one attempt. A failed or pending attempt has no effective date. A customer may succeed later, so count people separately from attempts.
3.3 Payments and complaints: The transactions file records payment events and their status. Complaint text records a customer's account, which may not be confirmed by the other records. A payment mentioned in a complaint is not an additional transaction unless it appears in the transactions file. A complaint link helps identify the event being discussed; it does not verify the account.

## 04 Dataset sizes
| Dataset | Records | What one row represents |
|---|---|---|
| Subscriptions | 300 | One customer and their membership details |
| Transactions | 919 | One recorded payment event |
| Cancellations | 119 | One cancellation attempt; 100 customers attempted at least once |
| Complaints | 60 | One complaint submitted by a customer |

## 05 Categories and blank fields
5.1 Subscriptions: plan is CampusPlus Premium; checkout_version is A or B; contract_version is T1. subscription_status is Active or Cancelled at the 31 October cutoff. Cancelled means the cancellation was processed; it does not mean paid access ended on that date.
5.2 Transactions: charge_type is Initial or Renewal. Every payment in this extract has status Successful. The records do not show failed attempts or refunds, and a successful payment is not necessarily a correctly billed payment.
5.3 Cancellations: method is Online or Email; outcome is Successful, Failed or Pending. Only successful attempts have an effective_date. A later successful attempt does not change the outcome recorded for an earlier attempt.
5.4 Complaints: Categories are Price clarity, Cancellation, Refund, Account access and Service quality. A blank transaction or cancellation link means no event was linked; it does not settle what happened.

## 06 Joining records safely
6.1 A customer can have several payments, attempts and complaints. Joining transactions directly to cancellations on customer_id can duplicate rows. For example, two payments joined to three attempts produce six rows. Summarise each event file before comparing customer counts or payment totals.
6.2 A customer counts as exposed to a scheduled renewal when their first 30-day renewal date falls within the observation period and before any effective cancellation. State the group and denominator when comparing complaints. Sign-up dates and cancellations affect how many renewals could be observed, and a difference between checkout groups does not by itself show that the checkout caused a complaint.
6.3 For billing checks, a period starting on D runs through D + 29, with the next renewal due on D + 30. Once a successful cancellation takes effect, no scheduled renewal is due on or after that date. Access from an already-paid period can continue. Complaint wording is a customer account; check the linked records before treating it as a recorded event.
