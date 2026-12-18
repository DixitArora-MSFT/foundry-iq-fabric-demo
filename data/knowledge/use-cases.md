# Fictional HR analytics facts and demonstration questions

Dataset version: HR-DEMO-2026-10-15-v1. All people and records are fictional. These figures are computed locally from the corrected supplied CSV fixture; they are not results from a deployed Fabric model.

## Recorded dataset totals

50 CSV tables contain 5,000 records each, totaling 250,000 records. There are 5,000 distinct employee master IDs. Candidates are separate recruitment records, not additional employees.

## Employee measures

| Measure | Locally computed value |
|---|---:|
| Employee Count | 5,000 |
| Active Employees | 2,980 |
| Terminated Employees | 1,056 |
| High Risk Employees | 2,000 |
| High Risk % | 0.4000 |
| Average Engagement Score | 69.8564 |
| Survey Responses | 5,000 |
| Reviewed Employees | 2,005 |
| Average Performance Rating | 3.5418 |
| Learning Enrollments | 5,000 |
| Completed Learning Enrollments | 1,019 |
| Learning Completion % | 0.2038 |
| Recorded Skills | 5,000 |
| Active FTE | 2,634.4000 |

Ratios are stored as fractions: multiply High Risk % and Learning Completion % by 100 when displaying percentages. Definitions and denominators are in security.md.

## Employee counts by business function

Join Employees.position_id -> Positions.position_id -> Departments.department_id. Risk flags join through employee_id; they are not observed departures.

| Business function | Employee Count | Active Employees | High Risk Employees |
|---|---:|---:|---:|
| Customer Success | 418 | 250 | 168 |
| Data & Analytics | 391 | 232 | 155 |
| Engineering | 389 | 222 | 145 |
| Finance | 412 | 233 | 170 |
| Human Resources | 406 | 250 | 161 |
| Legal | 442 | 254 | 175 |
| Marketing | 435 | 273 | 174 |
| Operations | 450 | 255 | 176 |
| Procurement | 412 | 262 | 168 |
| Product | 413 | 239 | 177 |
| Sales | 423 | 268 | 156 |
| Security | 409 | 242 | 175 |

## Questions for the private-file demonstration

- How many employee records are supplied, how many have Active status, and what is the synthetic high-risk count? Cite the HR files and definitions.
- Compare employee counts and synthetic risk flags across business functions. Explain why this does not establish an actual attrition rate.
- Summarize engagement, completed performance reviews and learning completion, showing each denominator.
- Which HR topics require restricted access before adding employee-level answers?
- Can this data prove someone will leave or justify an employment decision? No: it contains fictional flags, not validated predictions.

## Fabric demonstration

The verified Fabric path is corrected CSVs -> 50 Lakehouse Delta tables -> published Fabric Data Agent querying 10 curated SQL tables -> Foundry IQ -> Live HR chat using the signed-in user's Search token. The notebook verified 250,000 persisted rows, 14 SQL metrics and 12 business-function groups. Actual MCP, delegated IQ retrieval and browser answers with Fabric citations succeeded. No Power BI semantic model or dashboard is used by this route.

Use live Fabric for numerical queries only while capacity is active, and cite table/query evidence; use these files for definitions and demonstration rules. Do not invent complete employment histories, current real employee details, financial losses, causal explanations or executed HR actions. Public Microsoft Learn/Web IQ queries must remain generic and contain no employee data. Work IQ is not integrated.
