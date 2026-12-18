# Working demo baseline

This is a historical record from the original enterprise repository. This public copy starts with fresh Git history; the checkpoint tag and commit IDs below are not included. Recovery commands apply only to the original repository. For a new environment, follow [SETUP.md](SETUP.md).

Checkpoint tag: **`baseline-working-demo-2026-10-17`**

Source snapshot before this documentation checkpoint: `31696ce7789ce14c534e57f17315017921bab4f4`.

This checkpoint preserves the existing application, agent code, dependency locks, deployment definitions, scripts, fictional CSVs, notebooks, metric definitions, and evaluation dataset. Only documentation was added to create the checkpoint; no application behavior or cloud configuration was changed.

Checked items below mean **previously verified**, not guaranteed to be currently available or error-free. Live HR browser validation was recorded on October 15, 2026. The cost-saving shutdown was verified on October 16, 2026 at 04:59 UTC. No services were restarted and no new live queries were run to create this checkpoint.

## Previously verified checklist

- [x] Tenant-only Microsoft Entra sign-in and the deployed web app's sign-out flow.
- [x] HR Workforce Intelligence UI with separate Enterprise briefing and HR -- Fabric IQ modes, source citations, new-conversation controls, and no question submission until the user sends it.
- [x] Live HR retrieval: signed-in user -> chat gateway -> Foundry IQ -> Fabric Data Agent -> Lakehouse, with Fabric evidence returned to the browser.
- [x] Fictional fixture `HR-DEMO-2026-10-15-v1`: 5,000 employees, 50 Lakehouse Delta tables, and 250,000 persisted rows.
- [x] Published HR Data Agent using 10 curated tables; notebook validation of 14 SQL metrics and 12 business-function groups.
- [x] Hosted agent version `5` using managed toolbox version `2`, with enterprise knowledge retrieval, managed web search, and code interpreter. The unrelated GitHub tool was removed.
- [x] Foundry IQ source configuration retaining private documents, Microsoft Learn, Web IQ, and the HR Fabric Data Agent source.
- [x] Separate Model Router prompt agent version `1`, with observed model routing across a multi-turn API conversation. Model choice and savings are not guaranteed.
- [x] One-time six-question hosted-agent evaluation completed without runtime errors; 18 built-in checks passed, with the factual-scope limitation below.
- [x] Application Insights tracing for the chat and hosted agent, with sensitive-content capture disabled. Live HR traces cover gateway-to-IQ dependencies, not every internal Fabric operation.
- [x] Private GitHub repository containing the demo source and fictional data, excluding credentials, virtual environments, and local deployment caches.

### Reference values

| Metric | Fixture baseline | Interpretation |
|---|---:|---|
| Employee Count | 5,000 | All employee master records |
| Active Employees | 2,980 | Records meeting the defined Active status |
| High Risk Employees | 2,000 | Synthetic High/Critical flags, not predicted departures |
| Completed learning enrollments | 1,019 / 5,000 (20.38%) | Enrollment completion, not the percentage of employees fully trained |

Check live answers against persisted SQL definitions and denominators, not just a fluent response or a citation. Reference values apply to this fixture version, not a future changed dataset.

### Known limitations: do not treat these as passed

- The hosted-agent evaluation answered "10 selected analytical tables" when the expected catalogue answer was "50 source tables." The built-in evaluators did not catch that scope error. The baseline is not a 100% factual-accuracy certification.
- Live HR questions are independent. Hosted-agent briefing supports conversation context, but the hosted agent is not in the verified Live HR execution path and does not forward its user's delegated Search token.
- The data is fictional and loaded from CSVs, not a live HR-system feed. Synthetic risk flags must not drive employment decisions.
- Table selection and prompt instructions are not authorization controls. Row-level security is not implemented.
- The optional Power BI semantic model is prepared locally, not deployed. No Fabric ontology or Power BI dashboard is required by the working route.
- Work IQ, combined approved-policy analysis, executive KPI charts, approved external actions, and proactive alerts are not implemented in this baseline.

## Cloud references to preserve

These identifiers are references, not credentials or a complete infrastructure backup.

| Surface | Baseline reference |
|---|---|
| Subscription | `5f7a1dd1-1003-488e-a2c0-4f70d4cd843f` |
| Resource group | `FoundryIQDemoDixit` |
| Foundry account / project | `cog-brufbdwra5n26` / `foundry-iq-demo-dixit-dev` |
| Hosted agent | `foundry-iq-demo-dixit`, version `5`; earlier versions `1` through `4` retained |
| Managed toolbox | `agent-tools-managed`, version `2` |
| Router prompt agent | `hr-router-prompt-demo`, version `1`, deployment `hr-model-router` |
| Knowledge base / Fabric source | `enterprise-knowledge` / `fabric-support-analytics` |
| Search service | `fiq-dixit-9494633f`, serverless |
| Chat web app / plan | `fiq-chat-dixit-9494633f` / `plan-fiq-chat-dixit` (F1 Free) |
| Active-demo Fabric capacity | `fcfiqdixitwest9494633f`, West US 2 F2 |
| Fabric workspace ID | `d1c0e5bc-df9f-4f63-844d-41f3622f4e4c` |
| Lakehouse ID | `c6426434-ba85-4514-874b-ea9b9c243df7` |
| Validation notebook ID | `9ad3ddf2-2c46-4ced-b46c-b89444f2cb6e` |
| Published Data Agent ID | `40e082af-5179-42b5-b681-ace09d2c40e8` |
| Evaluation ID | `eval_ca4c7b340b4b43dca7fdde1119c61bff` |
| Evaluation run ID | `evalrun_6bf8884ff99747adbcfe6e04e005308c` |

The live project retained five hosted-agent versions and one router version at shutdown. Local azd deployment state still names an older hosted version; do not mistake that value for the verified version `5`, or blindly redeploy to recover.

### Last verified operational state

- [x] West US 2 and old Central India Fabric capacities paused.
- [x] Chat web app stopped; its plan remains Free.
- [x] Hosted and router agents disabled; all 26 retained hosted sessions idle, with no active compute.
- [x] No recurring evaluation rules, Search indexers, or Application Insights availability tests configured.
- [x] Defender for Storage restored to its original enabled, subscription-inherited settings at the user's request. Azure recreated its managed Event Grid notification hook during restoration.
- [x] Core demo resources and HR data preserved. Retained storage, Defender protection, and prior/deferred charges can still cost money.

This is a dated operational record, not a current health probe. Older local deployment cache fields, including `capacityPaused`, can predate shutdown. Check cloud state read-only before any future operation; do not restart resources merely to inspect the baseline.

## Safe development and recovery

### Before implementing a feature

1. Preserve any current uncommitted work. Create a separate `feature/<name>` branch; never move or delete the baseline tag.
2. Define what must keep working using the checklist above. Run relevant local checks first; cloud tests require approval and incur charges.
3. Before any cloud mutation, save the affected configuration and version references privately. Obtain a suitable backup before changing data, schemas, or permissions. Prefer separate Fabric items and new agent versions rather than overwriting baseline items.
4. Keep credentials and tokens out of Git. Preserve the local `.azure` and `.foundry` state privately; they are intentionally not part of this tag.
5. Record the result and any limitations in a separate entry in the change log below. Preserve the original baseline checklist. Promote only after acceptance checks pass, and create a new, uniquely named milestone tag for that verified state.

### Recover the exact source without overwriting current work

From this repository in PowerShell:

```powershell
git fetch origin --tags
git worktree add -b recovery/working-demo-2026-10-17 '..\foundry-iq-demo-baseline-2026-10-17' baseline-working-demo-2026-10-17
```

This creates a separate folder and recovery branch at the checkpoint. It leaves the current branch and uncommitted work alone. If that folder or branch already exists, inspect and reuse it or choose a new name; do not remove existing work.

To remove a failed feature from the shared main branch, identify its exact commits and use a reviewed `git revert` on a recovery branch, followed by a pull request. Do not force-push or use `git reset --hard`.

**Git recovery is not cloud recovery.** It does not restore Lakehouse contents, app settings, permissions, source definitions, or a running endpoint's version. Compare affected cloud settings with the recorded pre-change snapshot and restore only the approved changes. The local rollback logic in deployment scripts is not a general cloud backup.

### When a live demonstration is explicitly approved

1. Confirm the intended tenant, subscription, resource group, and retained versions. Inspect state first; do not provision replacements.
2. Resume only the dedicated West US 2 Fabric capacity. Leave the old Central India capacity paused.
3. Enable the retained hosted agent; enable the router only if that separate demonstration is needed. Start the existing chat app. Inspect the hosted endpoint's version selection and retain or restore version `5` for this baseline.
4. Sign in and check Live HR headcount, definitions, and Fabric evidence. Separately check a cited Enterprise briefing. Compare important numbers against trusted SQL; do not ignore the known evaluation mismatch.
5. After the demo, stop the app, disable the enabled agents, and pause West US 2 Fabric again. Keep Defender protection enabled unless the user explicitly decides otherwise.

Paid tests, resume operations, and cloud configuration changes are not automatically authorized by this checklist.

## Change log

| Date | Checkpoint / change | Evidence and status |
|---|---|---|
| 2026-10-15 | HR fixture and Live HR integration | Recorded successful Fabric, delegated IQ retrieval, and browser validation; six-question agent evaluation completed with the scope limitation recorded above. |
| 2026-10-16 | Cost-saving shutdown | Both Fabric capacities paused, chat stopped, agents disabled; Defender restored and its managed hook recreated. |
| 2026-10-17 | `baseline-working-demo-2026-10-17` | Source and documentation checkpoint; no application changes, new live tests, or cloud writes. |
| 2026-12-18 | Portable from-scratch deployment (feature branch) | Added guarded bootstrap and optional chat infrastructure, environment-scoped configuration/state, self-contained fictional HR preparation, first-time IQ source creation with rollback, and complete setup/consent instructions. All 133 offline Python regressions and mocked PowerShell bootstrap/loader checks passed; both new Bicep templates compiled. Original baseline tag and live resources remain unchanged. No cloud deployment, tenant eligibility/consent verification, service resume, or billed model tests performed. |
