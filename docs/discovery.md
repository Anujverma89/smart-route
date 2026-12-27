# Discovery note: NDR rescue pilot for Dellivery

Based on the client brief, the kick-off call and the 2,000 sandbox NDR events.

## The problem

About 18% of cash-on-delivery (COD) shipments fail on the first attempt. Each failure is a non-delivery report (NDR). The desk reaches about 35% of these customers, usually after the courier has already marked the parcel for return. Each return to origin (RTO) costs the brand INR 150 to 200 in freight, and brands are leaving over RTO rates.

Many of these failures can be fixed by asking the customer one question soon enough. In the sandbox data:

| Failure reason | Share of NDRs | What can fix it |
|---|---|---|
| Customer not reachable | 38% | New day and slot |
| Address issue | 23% | House number, landmark and correct pincode |
| Future delivery requested | 14% | New day and slot |
| Customer refused | 13% | Confirm, then return |
| COD not ready | 12% | Switch to prepaid, or a new day |

## Users

- **Customers** need a quick fix in English, Hindi, Hinglish or Tamil, and a way to stop messages.
- **The NDR desk** (Fatima, 40 people) needs every conversation in one place and the ability to take over.
- **The operations head** (Ritu) needs rescue numbers and the cost per rescued shipment.
- **The TMS team** (Karan) needs no overload and no duplicate bookings.
- **Couriers** need the correct date, slot and address before the next run.
- **Brands** need fewer returns, and no promises made in their name.

## Today's process

The courier marks the delivery as failed in the TMS. The desk works through a spreadsheet and calls customers one by one. About 65% are never reached, and for the rest the call often comes after the return has started.

## Pilot process

1. Read the NDR from the TMS and message the customer within 30 minutes, with a question that fits the failure reason.
2. Collect the new slot, corrected address or prepaid switch. Check it, read it back, and save it in the TMS only after the customer confirms.
3. Send one reminder if there is no reply. Pass silent customers, abuse, unclear replies and TMS failures to the desk.

## Success metrics

| Metric | Today | Target in 4 weeks |
|---|---|---|
| RTO rate on pilot brands | 31% | Below 24% |
| Re-attempt success | Not provided | Above 70% |
| Median time to resolve | Not provided | Under 2 hours |
| Contacted within 30 minutes | Not provided | All customers |
| Cost per rescued shipment | Not provided | INR 10 or less |

A shipment counts as **rescued** in the console once a new slot, corrected address or prepaid switch is saved. That is an early sign, not a delivery. RTO rate and re-attempt success need the final delivery result from the TMS.

## Scope

**In scope:** reading NDRs, chat in four language styles, re-attempts, address correction with a pincode check, prepaid switch, returns, opt-out, a timeline for each shipment, and a console with human takeover.

**Out of scope:** refunds, discounts or any price change, courier route planning, changes to the TMS or courier app, prepaid shipments, and other languages.

## Risks

- **Double-booked re-attempts:** the sandbox accepts a second booking for the same shipment. We check the shipment status before every write and send an idempotency key.
- **TMS limits and failures:** at 30 requests a minute, one extra request for each of 2,000 NDRs would take over an hour. We pace requests, retry with growing waits, and use the details already in the NDR.
- **Missed webhook events:** we poll as well, and skip NDRs already seen.
- **Personal data reaching AI providers:** addresses are read in our own code. Names, phone numbers and addresses are masked before any message goes to the language model, and call recordings are transcribed on our own server.
- **Promises to customers:** the model only picks an action. Customers get approved wording.
- **Messages after STOP:** STOP is handled without the model and blocks the customer on all their shipments.
- **Misunderstood replies:** 31% of NDRs have no preferred language. We follow the language of the reply and wait for a yes before saving.

## Questions for Dellivery

1. Is the 31% RTO rate a share of all shipments, COD shipments or NDRs? The target depends on it.
2. What are re-attempt success and time to resolve today?
3. Will the TMS tell us whether a re-attempt was delivered?
4. Ritu asked for one reminder, then the desk. Is one automated call at 30 minutes also acceptable?
5. Should we message customers whose failed attempt was days ago, or only new failures?
6. Who approves the Hindi, Hinglish and Tamil messages?
