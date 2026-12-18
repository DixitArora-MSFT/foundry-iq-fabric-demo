# Fictional HR analytics demo architecture

Dataset version: HR-DEMO-2026-10-15-v1. All employees, candidates and HR records are fictional.

## Data and architecture

The supplied SuccessFactors-inspired CSV fixture contains 50 tables, 250,000 rows and 5,000 employee master records. It is not a live SAP or HR-system connection.

The three uploaded private files explain the data, definitions and demonstration rules. Foundry IQ retrieves them through enterprise-documents. Microsoft Learn and live-web remain separate sources for public guidance; employee content must not be sent to them.

The verified Fabric path is corrected CSVs -> 50 Lakehouse Delta tables -> published Fabric Data Agent querying 10 curated SQL tables -> Foundry IQ -> Live HR chat using the signed-in user's Search token. The notebook verified 250,000 persisted rows, 14 SQL metrics and 12 business-function groups. Actual MCP, delegated IQ retrieval and browser answers with Fabric citations succeeded. No Power BI semantic model or dashboard is used by this route.

## Employee analytics model

The 10 model tables are locations, employees, positions, departments, performance_reviews, survey_responses, learning_enrollments, attrition_risk_scores, employee_skills, learning_courses. Departments filter Positions, Positions filter Employees, and Locations filter Employees. Employees filter reviews, surveys, enrollments, synthetic risk scores and skills. Courses filter enrollments. Relationships are many-to-one with one-direction filtering. Manager self-links and overlapping location paths are intentionally not active relationships.

The remaining 40 Lakehouse tables are not exposed through this focused model. Salary, payroll and confidential employee-relations cases are excluded from its analytical surface. That exclusion and agent instructions are not security controls on the Lakehouse itself.

## Table inventory

| Lakehouse table | Records | In focused semantic model |
|---|---:|---|
| legal_entities | 5,000 | No |
| business_units | 5,000 | No |
| divisions | 5,000 | No |
| departments | 5,000 | Yes |
| cost_centers | 5,000 | No |
| locations | 5,000 | Yes |
| job_families | 5,000 | No |
| job_roles | 5,000 | No |
| positions | 5,000 | Yes |
| employees | 5,000 | Yes |
| employment_history | 5,000 | No |
| compensation_history | 5,000 | No |
| benefits_enrollments | 5,000 | No |
| leave_requests | 5,000 | No |
| attendance_records | 5,000 | No |
| work_schedules | 5,000 | No |
| performance_cycles | 5,000 | No |
| performance_reviews | 5,000 | Yes |
| performance_goals | 5,000 | No |
| competency_ratings | 5,000 | No |
| feedback_entries | 5,000 | No |
| engagement_surveys | 5,000 | No |
| survey_responses | 5,000 | Yes |
| sentiment_analyses | 5,000 | No |
| recognition_awards | 5,000 | No |
| one_on_one_meetings | 5,000 | No |
| learning_courses | 5,000 | Yes |
| learning_enrollments | 5,000 | Yes |
| employee_skills | 5,000 | Yes |
| skill_assessments | 5,000 | No |
| skill_gaps | 5,000 | No |
| career_aspirations | 5,000 | No |
| development_plans | 5,000 | No |
| succession_plans | 5,000 | No |
| talent_pools | 5,000 | No |
| talent_pool_memberships | 5,000 | No |
| attrition_risk_scores | 5,000 | Yes |
| retention_recommendations | 5,000 | No |
| employee_relations_cases | 5,000 | No |
| grievances | 5,000 | No |
| exit_interviews | 5,000 | No |
| recruitment_requisitions | 5,000 | No |
| candidates | 5,000 | No |
| job_applications | 5,000 | No |
| offers | 5,000 | No |
| onboarding_tasks | 5,000 | No |
| payroll_results | 5,000 | No |
| workforce_plans | 5,000 | No |
| headcount_snapshots | 5,000 | No |
| hr_actions | 5,000 | No |

## Deployment and authentication status

The published HR Data Agent and IQ source use the dedicated West US 2 F2 workspace. The old Central India capacity remains paused. Live HR is a separate, independently queried chat mode using EasyAuth's delegated Search token and managed identity for service authentication. Existing hosted-agent briefing behavior is unchanged. Users must sign in again to grant requested Search access. Fabric must be active for every live query. The dedicated West US 2 capacity is left running until manually paused; automatic pausing and the deployment spending check are disabled. A paused capacity cannot answer fresh HR questions. The optional 10-table Power BI semantic model remains local-only and still requires Pro/PPU for publication.
