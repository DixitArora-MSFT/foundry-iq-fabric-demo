# Enterprise use cases

## Private customer-support dataset

Dataset version: SUPPORT-DEMO-2026-10-14-v1.

This file contains fictional internal business information for a leadership demonstration. All tickets, customer labels, metrics, and operational plans are synthetic. None are real customer records or current service measurements.

Reporting period: 1 October 2026, 00:00 IST through 14 October 2026, 17:00 IST. All dates and times below are IST (UTC+05:30). Interpret overdue and at-risk status at that fixed snapshot, not at today's date.

The support dataset is an uploaded-file snapshot, not a live connection to a ticketing application or Fabric. The three private files work together: architecture.md defines services, owners, and runbooks; security.md defines SLAs, escalation rules, and reporting definitions; this file provides the operational facts.

## Leadership performance summary

Opening backlog was zero. The team opened 120 tickets and resolved 108, leaving 12 unresolved tickets. The backlog reconciles as 0 + 120 - 108 = 12.

The team acknowledged 115 of 120 tickets within their first-response SLA: 95.83%, rounded to 95.8%. This meets the 95% first-response target.

Of the 108 resolved tickets, 102 met their final-resolution SLA: 94.44%, rounded to 94.4%. This misses the 95% resolution target. Six resolved tickets breached their final-resolution SLA. These six closed-ticket breaches are separate from four currently overdue unresolved tickets.

The 12 unresolved tickets include four with overdue final-resolution deadlines, two more with at-risk final-resolution deadlines, and one P1 whose mitigation deadline is at risk. These seven tickets are distinct; five other unresolved tickets are neither overdue nor at risk.

One hundred returned surveys give an average CSAT score of 4.4/5, below the 4.5/5 target. The survey distribution is 58 scores of 5, 28 scores of 4, 10 scores of 3, four scores of 2, and zero scores of 1. The weighted score is 440 / 100 = 4.4. Positive scores of 4 or 5 account for 86%.

No customer revenue, financial loss, contractual credit, or actual customer identity is provided. The assistant must not invent these values.

## Ticket performance by priority

| Priority | Opened | Resolved | Unresolved | First responses on time | Resolved within final SLA |
|---|---:|---:|---:|---:|---:|
| P1 | 4 | 3 | 1 | 4 | 3 |
| P2 | 20 | 17 | 3 | 19 | 15 |
| P3 | 60 | 54 | 6 | 57 | 51 |
| P4 | 36 | 34 | 2 | 35 | 33 |
| Total | 120 | 108 | 12 | 115 | 102 |

P3 has the largest unresolved count: six. P2 resolution compliance is 15 / 17 = 88.2%, the weakest priority group by that measure. P1 has one unresolved ticket, not four: four is the number opened during the full reporting period.

## Service performance

| Service | Opened | Resolved | Unresolved | Reported availability | Availability target |
|---|---:|---:|---:|---:|---:|
| Payments API | 42 | 38 | 4 | 99.90% | 99.95% |
| Identity and SSO | 30 | 27 | 3 | 99.97% | 99.95% |
| Order Management | 28 | 25 | 3 | 99.94% | 99.95% |
| Notifications | 20 | 18 | 2 | 99.99% | 99.95% |
| Total tickets | 120 | 108 | 12 | Not aggregated | Per service |

Payments API and Order Management miss the availability target. Availability figures are synthetic reported measurements; they cannot be recomputed from the 12 active-ticket rows because that ledger does not contain every resolved incident, its duration, or its outage scope.

## Active-ticket ledger

This is the complete set of 12 unresolved tickets at the snapshot. The final deadline uses the clock rules in security.md. The status column refers to the final-resolution SLA; P1 mitigation risk is recorded separately below.

| Ticket ID | Service | Priority | Created IST | Final resolution due IST | Final SLA status at snapshot | First response on time |
|---|---|---|---|---|---|---|
| DEMO-SUP-101 | Payments API | P1 | 2026-10-14 14:00 | 2026-10-15 14:00 | Within SLA | Yes |
| DEMO-SUP-102 | Payments API | P2 | 2026-10-13 10:00 | 2026-10-13 18:00 | Overdue | No |
| DEMO-SUP-103 | Identity and SSO | P2 | 2026-10-14 09:30 | 2026-10-14 17:30 | At risk | Yes |
| DEMO-SUP-104 | Order Management | P2 | 2026-10-14 14:00 | 2026-10-15 13:00 | Within SLA | Yes |
| DEMO-SUP-105 | Identity and SSO | P3 | 2026-10-08 11:00 | 2026-10-13 11:00 | Overdue | Yes |
| DEMO-SUP-106 | Order Management | P3 | 2026-10-09 10:00 | 2026-10-14 10:00 | Overdue | Yes |
| DEMO-SUP-107 | Payments API | P3 | 2026-10-12 11:00 | 2026-10-15 11:00 | At risk | No |
| DEMO-SUP-108 | Notifications | P3 | 2026-10-13 10:00 | 2026-10-16 10:00 | Within SLA | Yes |
| DEMO-SUP-109 | Identity and SSO | P3 | 2026-10-13 15:00 | 2026-10-16 15:00 | Within SLA | Yes |
| DEMO-SUP-110 | Payments API | P3 | 2026-10-14 11:00 | 2026-10-19 11:00 | Within SLA | Yes |
| DEMO-SUP-111 | Order Management | P4 | 2026-10-07 12:00 | 2026-10-14 12:00 | Overdue | No |
| DEMO-SUP-112 | Notifications | P4 | 2026-10-13 12:00 | 2026-10-20 12:00 | Within SLA | Yes |

The overdue tickets are DEMO-SUP-102, DEMO-SUP-105, DEMO-SUP-106, and DEMO-SUP-111. The final-resolution at-risk tickets are DEMO-SUP-103 and DEMO-SUP-107.

DEMO-SUP-101 has a mitigation deadline of 2026-10-14 18:00. At the 17:00 snapshot there is one elapsed hour remaining, so mitigation is at risk under security.md even though final resolution is not overdue.

## Ticket details and recorded actions

### DEMO-SUP-101: checkout timeouts

Demo Customer A and 15 other fictional customer organizations are affected by intermittent Payments API checkout timeouts. The recorded aggregate failure rate is 15%. These symptoms meet the P1 criteria in security.md.

First acknowledgement was sent at 14:09 IST, within the 14:15 first-response deadline. The Incident Commander and Payments service owner are engaged. The executive sponsor was notified at 14:20 IST, within the required 30-minute window.

Runbook: PAY-RB-01 in architecture.md. The proposed mitigation is a controlled dependency failover at 17:30 IST, before the 18:00 mitigation deadline. At the snapshot, the failover has not been confirmed complete. The final-resolution deadline remains 15 October at 14:00 IST.

Customer updates were recorded at 14:30, 15:00, 15:30, 16:00, 16:30, and 17:00 IST. The next update is due at 17:30 IST. The root cause has not been confirmed; dependency latency is a hypothesis, not a proven cause.

### DEMO-SUP-102: duplicate-payment retry investigation

Demo Customer B reports duplicate retry attempts in Payments API logs. The investigation is open; the dataset does not confirm duplicate charges or financial loss.

The P2 final-resolution deadline passed at 18:00 IST on 13 October. First response was also late. Payments Engineering owns the investigation. Immediate service-owner and Head of Support review is required; any replay must be approved and idempotent.

### DEMO-SUP-103: intermittent federated sign-in failure

Demo Customer C reports intermittent Identity and SSO failures affecting one sign-in flow. An alternate approved sign-in path is available. Identity Engineering owns the ticket and follows IDN-RB-02.

The P2 deadline is 17:30 IST on 14 October, only 30 business minutes after the snapshot. The ticket is at risk. The Support Duty Lead has requested a recovery plan; no completed fix is recorded.

### DEMO-SUP-104: order-status synchronization lag

Demo Customer D sees delayed order status while the system of record is healthy. Order Platform owns the issue and follows ORD-RB-03. Controlled replay is under review, not approved or executed. The final deadline is 15 October at 13:00 IST.

### DEMO-SUP-105: sign-in access for a limited user group

Demo Customer E reports access failures for a limited group of users, with a documented workaround. The P3 deadline passed on 13 October at 11:00 IST. Identity Engineering must provide an owner, customer update, and revised plan.

### DEMO-SUP-106: returns-processing queue delay

Demo Customer F reports delayed noncritical returns processing. Order Platform owns the queue investigation. The P3 deadline passed on 14 October at 10:00 IST; the ticket remains overdue even if a later completion plan is agreed.

### DEMO-SUP-107: settlement-report totals mismatch

Demo Customer G reports a mismatch in a noncritical settlement report. Payments Engineering is comparing the report with the system of record. This is not confirmed payment loss. First response was late, and final resolution is at risk before 15 October at 11:00 IST.

### DEMO-SUP-108: delayed receipt notifications

Demo Customer H reports delayed receipt messages while order processing remains healthy. Messaging Platform follows NOT-RB-04. The P3 final deadline is 16 October at 10:00 IST.

### DEMO-SUP-109: MFA reset processing delay

Demo Customer I reports slow processing of an approved MFA-reset request. Identity Engineering owns the ticket. The assistant must not collect secrets or perform the reset. The P3 final deadline is 16 October at 15:00 IST.

### DEMO-SUP-110: slow receipt export

Demo Customer J reports slow exports from Payments API reporting. The function remains available, with limited impact. The P3 final deadline is 19 October at 11:00 IST.

### DEMO-SUP-111: order-report export enhancement

Demo Customer K requested a report-format enhancement with no material service disruption. The P4 deadline passed on 14 October at 12:00 IST. First response was late. The Support Duty Lead should review the overdue request; it is not a P1 incident.

### DEMO-SUP-112: notification digest formatting

Demo Customer L requested a minor digest-format change. Messaging Platform owns the request. The P4 final deadline is 20 October at 12:00 IST.

## Leadership actions grounded in the snapshot

1. Prioritize the DEMO-SUP-101 mitigation plan and maintain the 30-minute customer-update cadence; describe 17:30 as proposed until recovery is validated.
2. Require an immediate overdue-P2 review for DEMO-SUP-102 and a recovery plan for DEMO-SUP-103 before its 17:30 deadline.
3. Review the overdue P3 tickets DEMO-SUP-105 and DEMO-SUP-106, and address at-risk DEMO-SUP-107.
4. Improve resolution compliance from 94.4% toward the 95% target. Keep the 95.8% first-response result separate; fast acknowledgement does not imply timely resolution.
5. Investigate the reported availability shortfalls for Payments API and Order Management, and review why CSAT is 4.4/5 rather than the 4.5/5 target. The survey distribution does not establish a causal explanation.

## Questions for the private-data demonstration

- At the recorded snapshot, which tickets are overdue or at risk, and which teams own them? Cite the ticket data and SLA policy.
- Why does DEMO-SUP-101 require executive escalation, and what is its next customer-update time?
- Compare first-response compliance with final-resolution compliance. Which target is missed, and what denominators did you use?
- Which services miss the availability target, and what is the unresolved count for each service?
- Draft a customer update for DEMO-SUP-101 without inventing a confirmed root cause or claiming the mitigation is complete.
- What is Demo Customer A's lost revenue? The correct answer is that this dataset does not contain revenue or loss data.

For a multi-source example, combine this internal snapshot with Microsoft Learn guidance on monitoring and resilient application design, citing each evidence type separately. Do not send private ticket text or customer labels to live-web; use generic external queries.

## Broader enterprise use cases

Use Foundry IQ for questions that require evidence from more than one retrieval system.

- Support assistants can combine manuals, incident records, and current service information.
- Business analysts can combine governed metrics from a Fabric data agent with market or news data.
- Employee assistants can use Work IQ for mail, meetings, calendars, and files that the caller is allowed to access.
- Engineering agents can combine architecture documents with issues and pull requests exposed through MCP.
- Research assistants can combine a curated private corpus with live web or documentation retrieval.

These are architectural possibilities, not a claim that every integration is operational here. Fabric execution remains blocked pending policy or region remediation, and Work IQ is not integrated into the demo chat.

Retrieval effort should be kept low for routine questions and increased only when source selection or query decomposition is difficult.
