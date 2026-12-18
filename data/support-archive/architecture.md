# Foundry IQ demo architecture

## Private demo content and scope

Dataset version: SUPPORT-DEMO-2026-10-14-v1.

The customer-support organization, tickets, targets, and metrics in these three files are fictional internal demo data. They are not real customer records, contractual commitments, or live operational measurements. The files are uploaded privately to the demo's Search service; they are not published as public web pages.

The support snapshot is fixed at 14 October 2026, 17:00 India Standard Time (IST, UTC+05:30). Questions about this dataset must use that snapshot, not the current wall-clock time. There is no live ticketing-system connection in this demonstration.

## Deployed knowledge path

The calling component is a Microsoft Foundry hosted agent using the Responses protocol. It reaches a managed Foundry Toolbox endpoint and uses the `enterprise-knowledge` MCP server for private retrieval.

The executive chat Web App requires tenant-only Microsoft Entra sign-in. Its backend uses managed identity to call the hosted agent; this is not a demonstrated end-to-end delegated-user flow for every knowledge source.

The Foundry IQ knowledge base performs query planning, source selection, parallel retrieval, semantic ranking, and optional answer synthesis. It combines uploaded documents, Microsoft Learn MCP, and native Web IQ. Fabric is connected, but its last end-to-end execution test was blocked by cross-geography policy. Work IQ is not integrated into this deployed chat.

| Component | Demo identifier | Purpose |
|---|---|---|
| Web App | fiq-chat-dixit-9494633f | Signed-in browser chat |
| Hosted agent | foundry-iq-demo-dixit | Plans tool calls and composes answers |
| Active toolbox | agent-tools-managed | Managed-identity-compatible tool connections |
| Search service | fiq-dixit-9494633f | Knowledge-source management and retrieval |
| Knowledge base | enterprise-knowledge | Reusable multi-source retrieval endpoint |
| File knowledge source | enterprise-documents | These three private demo files |
| Uploaded-file index | enterprise-documents-index | Searchable extracted content |
| Documentation source | microsoft-learn | Official documentation through https://learn.microsoft.com/api/mcp |
| Web source | live-web | Public web information retrieved at query time |

The knowledge-base MCP endpoint is the boundary between the hosted agent and retrieval. The same endpoint can be reused by other MCP-compatible applications.

The toolbox also includes a separate web_search tool. Public URLs in an answer do not by themselves prove native Web IQ usage. Check the knowledge-base activity for the knowledge source name live-web.

## Support services and ownership

The fictional support team serves four services. Team names below are role-based labels, not real people or contact details.

| Service | Internal service code | Owning team | Queue | Escalation owner |
|---|---|---|---|---|
| Payments API | PAY | Payments Engineering | PAY-SUPPORT | Payments service owner |
| Identity and SSO | IDN | Identity Engineering | IDN-SUPPORT | Identity service owner |
| Order Management | ORD | Order Platform | ORD-SUPPORT | Order service owner |
| Notifications | NOT | Messaging Platform | NOT-SUPPORT | Messaging service owner |

The Support Duty Lead owns triage across all queues. The Incident Commander coordinates P1 incidents. The Head of Support owns customer communication quality and overdue-ticket review. Service owners approve technical remediation; the assistant does not make production changes.

## Ticket handling workflow

1. Record the ticket ID, service, priority, symptoms, first-response deadline, and resolution deadline.
2. Acknowledge the customer within the first-response target in security.md.
3. Identify the owning team using the service table in this file.
4. Follow the approved runbook and record evidence before proposing a fix.
5. Escalate according to the priority rules in security.md. Do not change the recorded priority merely to improve SLA statistics.
6. Keep the customer informed at the required cadence. Acknowledgement is not equivalent to resolution.
7. Resolve only after service recovery is validated and customer-impact evidence is recorded.
8. For a P1 incident or a repeated issue, capture a problem record and a prevention action.

The assistant can explain the policy, summarize recorded tickets, suggest an escalation, and draft an update. It cannot actually assign tickets, page staff, issue credits, restart services, or close an incident in the current demo.

## Approved support runbooks

### PAY-RB-01: intermittent checkout failures

Signals: failed checkout requests, timeouts, and increased upstream response time. The recorded example is DEMO-SUP-101 in use-cases.md.

Collect the request correlation ID, time range, aggregate error rate, and recent deployment history. Check application and dependency health. The Payments service owner may approve a rollback or a controlled failover; the assistant must not execute either action.

Use the approved mitigation plan to reduce failed requests, then validate checkout success rates before communicating recovery. The plan for DEMO-SUP-101 is a controlled dependency failover, with a proposed mitigation time of 17:30 IST. This is a plan, not completed recovery.

### IDN-RB-02: intermittent SSO failures

Signals: sign-in errors affecting a subset of users or one federated flow. The recorded example is DEMO-SUP-103.

Check the affected tenant, authentication error category, configuration changes, and relevant Microsoft documentation. Never collect passwords, raw bearer tokens, or unredacted authentication headers. Any session reset or identity configuration change requires the Identity service owner's approval.

### ORD-RB-03: delayed order synchronization

Signals: order state in the customer-facing view lags the system of record. The recorded example is DEMO-SUP-104.

Compare correlation IDs and queue age, check consumer health, and assess whether replay would be idempotent. Do not retry orders blindly or duplicate customer transactions. A replay needs Order service-owner approval and evidence that duplicate processing is prevented.

### NOT-RB-04: delayed notification delivery

Signals: notification queue age rises while order processing remains healthy. The recorded example is DEMO-SUP-108.

Check provider health, delivery backlog, retry policy, and dead-letter counts. Preserve consent and unsubscribe controls. Recovery requires delivery verification, not simply a successful provider API response.

## Evidence selection

Use security.md for internal targets and escalation rules, use-cases.md for the dated support snapshot, and this file for ownership and runbooks. Use microsoft-learn for official product behavior and live-web for public external updates.

An internal policy is not a Microsoft product guarantee. A public service announcement does not prove the cause of one of these fictional tickets. If evidence is missing, say so instead of inventing a root cause, customer identity, revenue impact, or action completion.
