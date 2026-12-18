# Fictional HR analytics definitions and demo safeguards

Dataset version: HR-DEMO-2026-10-15-v1. This is fictional demo data, not real employee information or an organization's approved HR policy.

## Interpretation

Use Employee Count for distinct employee_id records. Active Employees includes status Active only, not On Leave or Terminated. Terminated Employees is a supplied status count, not a time-period attrition rate. Active FTE sums linked position FTE for Active employees.

High Risk Employees counts distinct employee_id values whose supplied risk_probability is at least 0.60, including High and Critical flags. High Risk % divides that count by all recorded employees. These scores are deterministic synthetic flags, not trained or validated predictions. They do not prove anyone intends to leave and must not drive adverse employment decisions.

Average Engagement Score averages recorded engagement_score values on a 0-100 scale. Survey Responses counts records; it is not a response rate. Average Performance Rating uses only Completed reviews and their 1-5 ratings. Reviewed Employees is the distinct completed-review employee count.

Learning Completion % is Completed enrollment rows divided by all enrollment rows, including withdrawn records. Recorded Skills is a record count, not a complete employee skills inventory. The supplied enps_score values are an index from -100 to 100, not individual 0-10 responses; standard eNPS must not be calculated from them.

## Proposed demonstration access rules

For a leadership demonstration, prefer aggregated answers and synthetic employee IDs rather than names, emails or dates of birth. Only explicitly authorized HR users should see employee-level details. Compensation, payroll, grievances and employee-relations information require separate restricted access if added later.

These are proposed demo rules, not enacted security policies. Enforce real access with Entra identities, workspace/item permissions and tested row/object-level security where required. This model does not implement RLS/OLS, and tenant-only chat sign-in does not establish per-employee authorization.

Never send employee records or employee-specific questions to public web/search tools. Use generic public queries for documentation. Do not infer protected characteristics or causal explanations from synthetic scores. Do not claim an HR action, promotion, pay change, termination or retention intervention was performed.

## Data quality and limits

The local copy repairs country/currency placeholders, recorded date ordering, offer/application references, leave calendar durations, payroll arithmetic, workforce-plan arithmetic and learning completion-state consistency. Original Downloads files remain unchanged. quality-report.json records correction counts and source hashes.

This is a demo fixture, not a fully reconciled HR ledger. Each supplied employee-linked fact table generally has one record per employee rather than a complete event history. There are 5,000 rows even in organization lookup tables. Statuses, exit interviews, headcount snapshots and historical events do not form a validated point-in-time workforce history. Do not calculate historical attrition or financial business impacts from it.

Never sum multiple currencies together without approved conversion rates and a stated period. Source DATE fields are dates, not observed timezone-aware timestamps; Fabric uses midnight UTC solely for date serialization. The fixture version is 15 October 2026, not a claim that every record describes that day's workforce.
