# CampusPlus data analysis: findings (9 Dec 2026)

Source: the four workbooks in `campusplus-drive/`. Scripts were run on the files as downloaded. Records cover 1 May to 31 Oct 2026. Counts below come straight from the data; legal conclusions are not drawn here.

## What checks out (the "ordinary billing" side)
- 919 payments, all `Successful`. Prices match the terms in the data: 300 initial payments at £2.99, 619 renewals at £9.99. Total £7,080.81.
- 295 of 300 customers have exactly the renewal dates the 30-day schedule predicts (signup + 30k days, stopping at any successful cancellation). No missing renewals, no duplicate transaction IDs, no payment links that point to another customer.
- The jump from £2.99 to £9.99 after 30 days is applied to every customer. All 33 "Price clarity" complaints link to a £9.99 renewal payment, and every one of those payments really exists.

## Finding 1: renewals charged after a cancellation took effect
5 customers (all 5 of the schedule exceptions) were charged one extra £9.99 renewal on or after their successful cancellation's effective date. Total £49.95.

| Transaction | Customer | Charged | Effective cancel | Gap (days) | Complained? |
|---|---|---|---|---|---|
| TX0404 | CUS0024 | 20 Aug | 23 Jul | 28 | Yes, CMP008 (Refund) |
| TX0512 | CUS0010 | 6 Sep | 13 Aug | 24 | No |
| TX0676 | CUS0128 | 29 Sep | 7 Sep | 22 | No |
| TX0677 | CUS0138 | 29 Sep | 10 Sep | 19 | Yes, CMP041 (Refund) |
| TX0899 | CUS0118 | 29 Oct | 28 Oct | 1 | No |

3 of the 5 never complained, so the complaints alone would have missed them. TX0899 is only 1 day after the effective date, so it may be a processing lag; the other four are 19 to 28 days late. The dictionary says no scheduled renewal is due on or after the effective date.

## Finding 2: cancelling online fails more often than by email
- Attempts: Online 57 of 76 successful (75%), 13 failed, 6 pending. Email 40 of 43 successful (93%), 2 failed, 1 pending. The difference is unlikely to be chance (Fisher exact test, p about 0.015).
- Caveat: customers chose the channel, and many switched to email after online failed. The data shows the gap, not why.
- 17 customers needed more than one attempt. 3 never got a successful cancellation: CUS0052 (one pending email since 24 Jul), CUS0107 (two failed online attempts), CUS0276 (one failed online attempt on 31 Oct, the last day).
- "Failed" responses include "The cancellation page did not save your request. Please retry." (3 times).

## Finding 3: charges taken while a cancellation request was open
6 renewals were taken after a customer's first cancellation attempt, before any effective cancellation (or with none ever recorded). Total £59.94 (excluding the 5 in Finding 1):
- CUS0052: 3 renewals (14 Aug, 13 Sep, 13 Oct) after a pending email attempt on 24 Jul that was never resolved. The records show no reply.
- CUS0107: 1 renewal (26 Oct) after two failed online attempts (3 and 8 Oct).
- CUS0207: 1 renewal (24 Oct), attempt 10 Oct failed, cancelled 30 Oct.
- CUS0010: 1 renewal (7 Aug), attempt pending from 18 Jul, cancelled 13 Aug.
Whether these are unlawful depends on whether the request was valid and received; the data cannot settle that.

## Finding 4: checkout A vs B (weak evidence)
Exposed means the first 30-day renewal fell inside the data and before any cancellation. Group sizes are equal (150 each, 25 sign-ups per month).

| | A | B |
|---|---|---|
| Customers exposed | 111 | 114 |
| Exposed customers with any complaint | 21 (18.9%) | 30 (26.3%) |
| Exposed customers with a Price clarity complaint | 12 (10.8%) | 21 (18.4%) |
| Cancelled by 31 Oct | 46 | 51 |

B has more complaints, but the gap could be chance (p about 0.2 for any complaint, 0.13 for price clarity), and the dictionary warns that a group difference does not show the checkout caused the complaint. Treat as a lead for reviewing the screenshots, not a finding.

## Complaints versus the records (60 complaints, one per customer)
- 36 link to a transaction and 11 to a cancellation attempt; every link points to the same customer and no complaint predates its payment.
- Not supported by the records: CMP047 (CUS0140) says the 1 Aug renewal should not have been charged because they tried to cancel, but the first attempt was 13 Aug, after that renewal.
- Resolution status says nothing about refunds: there is no refund data, and every payment is `Successful`.
- Complaint categories: Price clarity 33, Cancellation 10, Service quality 9, Refund 4, Account access 4. Status: 33 resolved, 20 unresolved, 7 pending. 14 of the 33 price-clarity complaints are unresolved.

## Where the evidence runs out
- No refund, failed-payment or chargeback data.
- Complaint text is the customer's account. Only linked events are verified.
- The data cannot show what customers saw at sign-up beyond the checkout version. The T&Cs, screenshots and legal guide are separate documents.
- Small counts: 5 post-cancellation charges, 3 never-cancelled customers, 60 complaints. Report them as counts, not rates.
