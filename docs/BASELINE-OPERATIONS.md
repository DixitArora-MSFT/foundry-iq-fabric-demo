# Historical baseline operations — October 2026

**Historical reference only; not a clean-subscription setup guide.** The original README below is preserved verbatim apart from this heading and link corrections. Its resource IDs, user-specific paths, older commands, status statements, deployment names and version pins describe the retained baseline, not a customer's environment or current health. Do not execute its cloud commands against the baseline. Use [SETUP.md](SETUP.md) for a new environment and [WORKING-BASELINE.md](WORKING-BASELINE.md) for recovery. No resources were resumed to prepare the new setup path.

# Foundry IQ hosted-agent demo

This project deploys a Microsoft Foundry hosted agent that consumes an enterprise knowledge base through MCP.

## Working baseline and recovery

The checkpoint `baseline-working-demo-2026-10-17` in the original enterprise repository preserves the previously validated demo source and fictional datasets. That tag is not included in this fresh-history public copy. See the [working-baseline checklist and recovery guide](WORKING-BASELINE.md) before adding features.

The demo was intentionally paused for cost saving on October 16, 2026: both Fabric capacities were paused, the chat app was stopped, and both agents were disabled. This is not a live availability check. Restarting, deployment, or paid validation requires explicit approval. Defender for Storage remains enabled; retained storage and protection can still incur charges.

## Architecture

```text
Foundry hosted agent (Responses protocol)
    |
    v
Foundry Toolbox
    |
    +-- Foundry IQ knowledge-base MCP
    +-- Managed web search
    +-- Code interpreter
    |
    v
Foundry IQ knowledge base
    |
    +-- Uploaded enterprise documents
    +-- Microsoft Learn MCP knowledge source
    +-- Web IQ live web knowledge source
    +-- Optional Work IQ, Fabric, Blob, and authenticated MCP sources
```

The deployed knowledge-base endpoint is:

```text
https://fiq-dixit-9494633f.search.windows.net/knowledgebases/enterprise-knowledge/mcp?api-version=2026-05-01-preview
```

## Azure scope

- Resource group: `FoundryIQDemoDixit`
- Foundry project: `foundry-iq-demo-dixit-dev`
- Hosted agent: `foundry-iq-demo-dixit`
- Foundry region: East US 2
- Search region: Central India

Search uses the serverless SKU and scales compute to zero when inactive. The hosted agent uses 0.5 CPU and 1 GiB memory. Model deployments are usage-billed at minimal capacity.

The dedicated West US 2 Fabric capacity remains running until manually paused. Active capacity incurs ongoing charges.

## Local development

Run commands from this directory:

```powershell
$env:AZURE_DEV_USER_AGENT = 'microsoft_foundry_skill'
.\src\agent-framework-agent-with-foundry-toolbox-responses\.venv\Scripts\Activate.ps1
azd ai agent run --no-client
```

In another terminal:

```powershell
azd ai agent invoke --local "Explain the security model and cite the knowledge sources."
```

## Local web chat

The browser chat calls the deployed Responses endpoint with `DefaultAzureCredential`. It preserves multi-turn context with a per-browser session ID and `previous_response_id`, renders URL citations, and makes no inference or polling request until **Send** is pressed.

The **HR Workforce Intelligence** interface keeps **Enterprise briefing** as its default mode, with HR-focused questions for headcount, departments, performance, feedback, skills, learning, and simulated risk flags. The dataset-scope cards describe the fictional fixture (5,000 employees, 50 source tables, 10 curated Live HR tables), not live KPI results. Each Live HR question is independent and uses the signed-in user's delegated Fabric retrieval path. **Enterprise briefing** retains the hosted agent's multi-turn experience for dataset context, architecture, and documentation. Selecting a suggested question chooses the appropriate mode and prepares a draft without submitting it. Switching modes or selecting **New question / New briefing** starts a fresh conversation and ignores late responses.

Sign in with `az login`, then run:

```powershell
.\src\agent-framework-agent-with-foundry-toolbox-responses\.venv\Scripts\python.exe .\chat\server.py
```

Open `http://127.0.0.1:8090`. Set `FOUNDRY_AGENT_ENDPOINT` before starting the server to target a different hosted-agent Responses endpoint.

Select **New briefing** to clear the draft and displayed conversation and start a fresh conversation context without signing out. It stops waiting for a pending browser request and ignores any late answer from the previous briefing. It does not delete backend records or guarantee that inference already started on the server is cancelled.

The stylesheet and script URLs in `chat/static/index.html` include the first 12 characters of each file's SHA-256 hash as a `v` query parameter. Update these values when deploying changed assets so browsers request the new files instead of reusing cached versions.

## Deployed web chat sign-in and sign-out

The Azure Web App at https://fiq-chat-dixit-9494633f.azurewebsites.net/ requires tenant-only Microsoft Entra sign-in through App Service authentication (EasyAuth).

Select **Sign out** in the top navigation to open `/.auth/logout`. EasyAuth clears the application's authentication session and handles the Microsoft Entra sign-out flow, then shows its signed-out page rather than returning to the protected chat and immediately requesting sign-in again. This route is provided by Azure App Service; it is not available in the local Python server.

## Application Insights tracing

The chat gateway and hosted agent use `fiq-insights-dixit-9494633f` in the demo resource group, backed by `fiq-logs-dixit-9494633f`. The Foundry project's `appinsights` connection enables its Traces page and supplies hosted telemetry configuration. The chat uses `APPLICATIONINSIGHTS_CONNECTION_STRING` in Web App settings; do not put its value in source control. Foundry reserves this variable, so do not manually add it to hosted-agent environment settings. The content-capture flag in `azure.yaml` stays disabled.

Chat requests and their Foundry or Foundry IQ dependencies share W3C trace context. The response's `X-Trace-ID` identifies the operation in Application Insights. Live HR records the gateway-to-IQ dependency, not fabricated internal Fabric spans. Chat tracing records operation names, durations, response status and error types, never prompts, HR answers, tokens, cookies or user identities. Hosted-agent sensitive-content capture is disabled. Local tracing is off unless the connection setting is present.

In Application Insights **Logs**, run `union requests, dependencies | where timestamp > ago(30m) | project timestamp, name, operation_Id, success, duration | order by timestamp desc`. New telemetry may take several minutes to arrive. EasyAuth remains required for the deployed chat.

## Separate Model Router prompt agent

`hr-router-prompt-demo` is a separate **Prompt** agent in the same Foundry project. It uses `hr-model-router`, model-router version `2025-11-18`, with Balanced routing restricted to four OpenAI models: `gpt-5.4-nano` (`2026-03-17`), `gpt-5.4-mini` (`2026-03-17`), `gpt-5.4` (`2026-03-05`), and `gpt-5.5` (`2026-04-24`). The Global Standard deployment allocates 10,000 tokens/minute of quota and is usage-billed. These underlying models do not require separate deployments for routing. Larger-model selections can cost more.

Agent version `1` is deployed. A live agent-reference request returned `300` for `120 + 80 + 100`; the service reported the selected model as `gpt-5.4-2026-03-05`.

This agent has **no tools**, no web search, and no access to private HR documents or Fabric data. It can explain concepts and calculate from supplied fictional figures. It is available in the Foundry portal, not as an additional mode in the web app. The existing hosted agent, toolbox, web app, and **HR -- Fabric IQ** route remain unchanged.

The setup script prints a plan without provisioning by default. To reproduce the approved standalone demo and run a billed smoke request:

```powershell
.\src\agent-framework-agent-with-foundry-toolbox-responses\.venv\Scripts\python.exe .\scripts\setup_router_agent.py --apply --test
```

The script reuses matching resources and refuses to overwrite a different configuration. To upgrade an existing deployment from the original two-model pool, run the same command with `--expand-subset`; that flag permits only this known pool expansion and refuses other configuration differences. Routing changes can take up to five minutes to take effect.

After the pool expansion, two live API conversations each selected `gpt-5.4-2026-03-05` for the initial prompt "Calculate 120 + 80 + 100. Return only the number." and `gpt-5.4-mini-2026-03-17` for the follow-up "Explain employee turnover to a new HR analyst in one short sentence." Both turns used the same agent and router, with no forced model selection.

To reproduce that comparison in the Foundry agent playground, start a new conversation and send those prompts in that order. These are observed results, not guaranteed selections: routing considers the full request, including instructions, settings, and conversation history. Inspect the response's model metadata when available; do not rely on the assistant's self-reported model name. Balanced routing does not guarantee a different model for every question, a fixed response time, or cost savings for every workload.

## One-time hosted-agent evaluation

`scripts\setup_agent_evals.py` sets up a six-question HR smoke evaluation for the existing hosted agent, explicitly pinned to cloud version `5`. It resolves the project and agent name from azd, rather than changing the older version recorded in the local deployment environment. The approved judge is the existing `gpt-5.4-mini` deployment. The script verifies and pins the built-in Relevance, Task Adherence, and Intent Resolution evaluator versions from the project catalog.

The fictional test cases cover arithmetic, turnover calculations, supplied-context comparison, cited private HR documentation, missing policy evidence, and synthetic risk-flag limitations. The reviewed input and per-case expected behavior are in `data\evaluation\hr-smoke-v1.jsonl`. Expected behavior supports manual review; these built-in evaluators are a baseline, not a comprehensive factual-accuracy or HR safety certification. Task Adherence receives the full generated output items, including tool interactions.

```powershell
# Preview only; no cloud evaluation is created.
.\src\agent-framework-agent-with-foundry-toolbox-responses\.venv\Scripts\python.exe .\scripts\setup_agent_evals.py --agent-version 5

# Read the cloud target, judge deployment and evaluator catalog.
.\src\agent-framework-agent-with-foundry-toolbox-responses\.venv\Scripts\python.exe .\scripts\setup_agent_evals.py --inspect --agent-version 5

# Create or resume the approved one-time run. Agent and judge calls are billed.
.\src\agent-framework-agent-with-foundry-toolbox-responses\.venv\Scripts\python.exe .\scripts\setup_agent_evals.py --apply --agent-version 5
```

Open **Evaluations** in the Foundry project's left menu and look for `foundry-iq-demo-dixit-hr-smoke-v1`. This is a batch evaluation, not a recurring configuration in the agent's **Automatic Evaluation** page. No automatic schedule is enabled, and the agent, tools, router and web app are not modified.

The selected agent root's `.foundry` folder caches the dataset, complete evaluator definitions, evaluation configuration, run IDs and downloaded per-item results. Rerunning the same command resumes that run instead of deliberately creating another billed run. Configuration changes are rejected rather than silently overwriting existing evaluation lineage. Failed or unscored items remain visible in the saved summary; a completed run does not mean every check passed.

The first run completed all six questions with no runtime errors. All 18 built-in checks passed, but manual review flagged one expected-answer mismatch: `private-hr-catalogue` reported the 10 selected analytical tables instead of the fixture's 50 source tables. The generic evaluators did not catch that scope error. The per-case `expected_behavior` is retained for review but is not scored by these built-ins. An additional accuracy evaluation was declined; no extra evaluator, agent fix, or recurring evaluation was enabled.

## Provision the knowledge base

The setup utility uses transient Search credentials supplied through environment variables. Keys are never written to project files.

```powershell
$env:SEARCH_ENDPOINT = 'https://fiq-dixit-9494633f.search.windows.net'
$env:SEARCH_API_KEY = az search admin-key show `
  --service-name fiq-dixit-9494633f `
  --resource-group FoundryIQDemoDixit `
  --query primaryKey -o tsv
$env:FOUNDRY_OPENAI_ENDPOINT = 'https://cog-brufbdwra5n26.openai.azure.com'
$env:CHAT_DEPLOYMENT = 'gpt-5.4-mini'
$env:EMBEDDING_DEPLOYMENT = 'text-embedding-3-small'
.\.venv-setup\Scripts\python.exe .\scripts\setup_knowledge.py
Remove-Item Env:SEARCH_API_KEY
```

### Refresh the three private HR files

`data\knowledge\architecture.md`, `security.md`, and `use-cases.md` now describe `HR-DEMO-2026-10-15-v1`: 5,000 fictional employees and 50 CSV tables containing 250,000 records. The files provide the HR data catalogue, metric definitions, proposed demo safeguards, locally computed summaries, and questions. They do not contain a complete employee-level CSV dump or claim real HR policies. Previous support documents are retained in `data\support-archive` for reproducibility and are not uploaded.

For an existing deployment, refresh only the files. Do not rerun the full setup just to update content: that path rewrites the knowledge-base source list and runs an additional retrieval test.

```powershell
$env:SEARCH_ENDPOINT = 'https://fiq-dixit-9494633f.search.windows.net'
$env:SEARCH_API_KEY = az search admin-key show `
  --service-name fiq-dixit-9494633f `
  --resource-group FoundryIQDemoDixit `
  --query primaryKey -o tsv
try {
  .\.venv-setup\Scripts\python.exe .\scripts\setup_knowledge.py --upload-files-only
  if ($LASTEXITCODE -ne 0) { throw 'Private knowledge refresh failed.' }
} finally {
  Remove-Item Env:SEARCH_API_KEY
}
```

This mode uploads to the existing `enterprise-documents` source without recreating it, changing the knowledge base, or calling chat/retrieval models. With the current API, reusing a filename creates another file rather than replacing it, so the utility uploads successfully before deleting older file IDs with that same name. Files with other names are preserved. File ingestion and embedding generation can still incur charges; verify the new snippets in `enterprise-documents-index` before the presentation.

Start a **New briefing** and ask: "Using the fictional HR dataset, give Employee Count, Active Employees, and High Risk Employees. Explain the definitions and cite the private HR files." Expected values are **5,000**, **2,980**, and **2,000** respectively. The high-risk count includes deterministic High/Critical flags, not proven departures or validated predictions.

## Optional enterprise sources

The active `agent-tools-managed` toolbox contains three tools: **web search**, **code interpreter**, and **enterprise-knowledge** (the Foundry IQ MCP connection). The unrelated GitHub REST API specification MCP tool has been removed from the current configuration. Historical toolbox and agent versions are retained; their contents do not define the current version's tool inventory.

Foundry IQ retains the private uploaded files, Microsoft Learn MCP, native Web IQ, and the verified HR Fabric Data Agent source. The separate `foundrymcpconn` project connection is registered but is not included in the active toolbox. Registering a connection does not automatically expose it to an agent. Live HR continues to query Foundry IQ directly and is unaffected by the toolbox cleanup.

These integrations require tenant-specific resources before they can be activated:

| Source | Required input |
|---|---|
| Work IQ | Tenant-admin provisioning/consent, approved billing setup, and delegated user access |
| Fabric data agent | Fabric-enabled tenant, licensed caller, F2 capacity, workspace ID, data-agent ID, and caller access |
| Blob continuous ingestion | Reachable Blob endpoint and Search managed-identity reader access |
| Authenticated MCP | Server URL, audience or project connection, and approval policy |

Add optional sources to the Foundry IQ knowledge base rather than changing the hosted agent. The agent continues calling the same `knowledge_base_retrieve` MCP tool.

### Fabric status

The existing Central India F2 capacity, workspace, Lakehouse, published Data Agent, and `fabric-support-analytics` knowledge source have been created. MCP initialization and tool discovery succeeded, but the last executed question failed with `DisallowedForCrossGeo`. The Central India capacity is paused. Pausing stops active capacity billing but does not remove stored data or necessarily eliminate storage and deferred usage charges.

The West US 2 **HR Lakehouse-only route is deployed and verified**, including 50 Delta tables (250,000 rows), 14 notebook SQL metric checks, 12 business-function groups, actual Data Agent MCP execution, delegated IQ retrieval and Live HR browser answers with Fabric citations. Expected headline counts are **5,000 employees, 2,980 active and 2,000 synthetic high-risk**. The existing `fabric-support-analytics` source now references the HR Data Agent; all four knowledge-base source references are retained. The old Central India capacity remains paused.

The optional Power BI semantic model remains **prepared locally, not deployed**; publishing it still requires Pro/PPU. No license was purchased. The working Lakehouse route does not require that model.

### Live HR browser mode

Sign out and sign in again after the authentication update, accept requested Search access, select **HR -- Fabric IQ**, and enter a question or choose an HR suggestion before submitting. This is the Live HR path (`mode: hr`); the shorter display label does not change retrieval behavior. It queries IQ directly with the signed-in user's Search token, separate managed-identity service authentication, and verified Fabric references. It does not send HR questions to public web tools or silently replace failed retrieval with a model-only answer. Each question is independent; **Enterprise briefing** remains the default, and its hosted-agent multi-turn behavior is unchanged.

The chat app requests only Search's delegated `user_impersonation` permission; EasyAuth's token store is enabled and tenant-only authentication remains required. Its managed identity has **Search Index Data Reader** scoped only to this Search service. Underlying user workspace/item permissions remain required; table selection and instructions do not implement row-level security.

**Fabric remains active for live HR queries until manually paused.** Automatic pausing is disabled. A manually paused capacity produces an explicit error, not a fresh numerical answer. Deployment uses the same existing Web App and no ACR.

### Locally prepared HR Lakehouse and semantic model

The approved first route is **Lakehouse -> Fabric Data Agent -> Foundry IQ**, without a Power BI semantic model. Use `--lakehouse-only` with the HR deployer. This mode retains the tenant, subscription, cost, quota and Fabric access guards, but does not require a Pro publishing entitlement or call Power BI APIs. The optional semantic-model route still requires Pro/PPU.

```powershell
.\.venv-setup\Scripts\python.exe .\scripts\deploy_hr_analytics.py --apply --lakehouse-only
```

Lakehouse-only mode stages all 50 CSVs, persists and checks 50 Delta tables, and validates all 14 SQL metric definitions and 12 business-function groups over persisted data in the notebook. The Data Agent selects the same 10 curated tables, with published SQL examples; table selection is not a security boundary. Templates are in `lakehouse-data-agent.payload.template.json`, `LoadAndValidateHR.ipynb`, `validate-metrics.sql` and `validate-function-metrics.sql`. Live MCP execution must succeed before `--connect-iq` changes the existing IQ source. Fabric tenant/Copilot settings and delegated user authentication remain separate prerequisites. Deployments do not automatically pause the dedicated F2, even on failure; chat authentication is not changed by this flag.

```text
Corrected HR CSVs -> 50 Lakehouse tables -> 10-table Power BI semantic model
                                               |
                                               v
                                      Fabric Data Agent
                                               |
                                               v
                             Foundry IQ -> Hosted agent -> Chat
```

No Power BI dashboard is required. `scripts\build_hr_analytics.py` generates the local assets in `data\fabric-hr`, without changing the original Downloads dataset:

| Asset | Contents |
|---|---|
| `csv\` and `schemas.json` | Corrected copies of all 50 tables, 5,000 rows each, with explicit Fabric types |
| Semantic-model payload template | Direct Lake model with ten tables, nine single-direction relationships and 14 DAX measures |
| `LoadCorrectedHR.ipynb` | Small PySpark notebook reading staged OneLake CSVs, checking conversions and persisting all 50 Delta tables |
| Semantic-model and Data Agent payload templates | Connection placeholders plus matching draft/published Data Agent configuration |
| Expected metrics and DAX validation queries | Global totals and business-function results to verify measures and relationship filtering |
| `quality-report.json` | Original CSV SHA-256 hashes, correction counts and explicit remaining limitations |

The focused model includes Employees, Positions, Departments, Locations, PerformanceReviews, SurveyResponses, LearningEnrollments, AttritionRiskScores, EmployeeSkills, and LearningCourses. It provides employee/Active/Terminated counts, Active FTE, synthetic high-risk count/percentage, engagement, completed-review metrics, learning completion, and recorded skills. Salary, payroll and employee-relations cases are not in this model; their Lakehouse tables still require appropriately restricted workspace/item access. Model exclusions and instructions are not authorization controls.

Corrections cover malformed country/currency codes, specified date ordering, offer/application references, leave calendar durations, payroll and workforce-plan arithmetic, and learning completion-state consistency. These repairs do not establish a fully reconciled HR ledger. Most fact tables have one record per employee rather than complete histories; organization lookup tables also have 5,000 rows. Do not compute historical attrition rates, standard eNPS, causal explanations or cross-currency financial totals from this fixture. The model does not implement row/object-level security, and synthetic risk flags must not drive employment decisions.

Current locally computed facts: Employee Count **5,000**, Active Employees **2,980**, High Risk Employees **2,000 (40%)**, average engagement **69.8564/100**, completed reviews **2,005**, average completed-review rating **3.5418/5**, completed learning **1,019/5,000 (20.38%)**, and Active FTE **2,634.4**. These are local fixture results, not live Fabric execution results.

Regenerate and check the assets without Azure sign-in or cloud calls:

```powershell
.\.venv-setup\Scripts\python.exe .\scripts\build_hr_analytics.py --update-knowledge
.\.venv-setup\Scripts\python.exe .\scripts\deploy_hr_analytics.py
.\.venv-setup\Scripts\python.exe -m unittest discover -s scripts -p 'test_*.py'
```

The builder accepts `--source` and `--output-dir`. Only `--update-knowledge` rewrites the three local HR documents; it does not upload them. The deployer is local-only by default. Local tests verify corrections, source preservation, fixture totals, model relationships, notebook compilation and mocked deployment behavior. They do not prove that Fabric accepts the HR model or executes its DAX. Previous support assets/scripts remain reproducible against the archived support documents and are not the current HR deployment path.

### Future deployment after licensing and access approval

`scripts\deploy_hr_analytics.py` reuses the existing guarded REST deployment helpers. Only `--apply` makes paid provisioning and publishing requests. Before starting capacity, it checks the expected tenant/subscription, available West US 2 quota, and API access. Pro/PPU is checked only for the optional semantic-model path, not `--lakehouse-only`. No spending-ceiling check or Cost Management query is performed.

The caller needs ARM capacity write/suspend permissions, Graph access to their user profile (and license details for semantic-model publication), and Fabric workspace/item/job permissions. The optional semantic-model path also needs Power BI dataset read/write access, appropriate read/Build permissions and the Power BI Execute Queries tenant setting. The tenant must allow Fabric Data Agents/Copilot and the applicable geography settings. West US 2 is not a substitute for these permissions or tenant approval. The script does not buy licenses, grant consent, change tenant policies, or create an ACR.

After these requirements are resolved, the deployment command is:

```powershell
az login
az account set --subscription 5f7a1dd1-1003-488e-a2c0-4f70d4cd843f
.\.venv-setup\Scripts\python.exe .\scripts\deploy_hr_analytics.py --apply
```

It creates, resumes or reuses only the dedicated `fcfiqdixitwest9494633f` **West US 2 F2** in `FoundryIQDemoDixit`, creates the HR workspace and Lakehouse, stages and verifies all 50 corrected CSVs through OneLake using delegated Storage access, executes the notebook, synchronizes model-table SQL metadata, refreshes the optional model, compares its global and per-business-function DAX results, and executes a real HR Data Agent MCP question. Recognized items and an already-active capacity are reused without suspending or resuming them. Ambiguous names, unrelated items, a wrong capacity region/SKU, or a transitioning capacity cause a clear failure rather than an overwrite.

The run has a 30-minute work deadline, but capacity is left active on both success and failure. There is no automatic suspension after the run, a timeout or a validation error. Nonsecret item IDs and validation status are saved in ignored `.foundry\support-semantic-state.json`; credentials are never written there. Foundry IQ source rollback remains enabled if retrieval validation fails. Running capacity continues to incur charges until manually paused.

Manual suspension remains available:

```powershell
.\.venv-setup\Scripts\python.exe .\scripts\deploy_hr_analytics.py --pause
```

This pause action works independently of semantic-model publishing licensing and affects only the dedicated West US 2 capacity. It does not resume or change the existing Central India capacity.

### Optional Foundry IQ validation and remaining chat authentication

Add `--connect-iq` to `--apply` only when delegated Search access is approved. Supply transient `SEARCH_API_KEY` for standard service authentication and `SEARCH_QUERY_SOURCE_TOKEN` for the end user; clear both environment variables afterward. The query-source token must have **Azure AI Search audience** (`https://search.azure.com/.default` scope), the demo tenant, delegated access, and at least 30 minutes remaining. It is **not** the Fabric access token used for direct MCP calls.

Only after analytics and Data Agent execution succeed does this mode repoint the existing `fabric-support-analytics` source. It preserves the knowledge base's four source references, verifies matching Fabric evidence through delegated retrieval, and attempts to restore the previous source if validation fails. It does not reconfigure the hosted agent or deploy chat changes. F2 remains active for further queries until manually paused.

The deployed Web App passes the signed-in user's Search token to IQ **only in Live HR mode**, separately from managed-identity service authentication. Hosted-agent briefing mode does not forward this token. Live HR has been verified against the Lakehouse, not a Power BI semantic model. Fabric must be active during the demonstration.

For independent source configuration, `scripts\setup_fabric_knowledge.py --configure-only` skips retrieval and requires no query-source token; `--question "..."` changes its validation question. Configuration/discovery alone is not evidence of successful execution.

Work IQ remains separate and is not integrated into the chat; its administrator provisioning, consent, delegated access, and billing prerequisites are unresolved.

References: [Fabric semantic-model definitions](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/semantic-model-definition), [Data Agent definitions](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/data-agent-definition), [Data Agent MCP](https://learn.microsoft.com/en-us/fabric/data-science/data-agent-mcp-server), and [Foundry IQ Fabric token flow](https://learn.microsoft.com/en-us/azure/search/agentic-knowledge-source-how-to-fabric-data-agent#enforce-permissions-at-query-time).

## Deploy and operate

```powershell
azd deploy --all --no-prompt
azd ai agent show --output json
azd ai agent invoke "Explain the architecture and include citations."
azd ai agent monitor
```

Delete the project resources when the demonstration is complete:

```powershell
azd down
```
