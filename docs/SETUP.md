# Customer setup — a new, isolated environment

Run all PowerShell commands from the cloned repository root in **PowerShell 7.2+**. Replace `<...>` inputs; never copy historical subscription, endpoint or item IDs. This guide describes a reproducible staged path, **not an end-to-end cloud certification**. The new path was validated offline only. Region availability, quota, preview eligibility, tenant policy, consent and billed execution must be verified in your own environment.

## 1. Access, tools, identity and cost approval

1. Clone this **public repository**. Enterprise Git access is not required; Azure and Fabric sign-in and permissions are configured separately below. Do not embed tokens in clone URLs:

   ```powershell
   git clone https://github.com/DixitArora-MSFT/foundry-iq-fabric-demo.git
   Set-Location .\foundry-iq-fabric-demo
   git switch main
   ```

2. Install prerequisites yourself; scripts do **not** install tools or sign you in:

   | Tool | Requirement / installation |
   |---|---|
   | Git | [Git](https://git-scm.com/downloads); no enterprise repository permission is required |
   | PowerShell | [7.2+](https://learn.microsoft.com/powershell/scripting/install/installing-powershell) |
   | Azure CLI + Bicep | [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli); [Bicep](https://learn.microsoft.com/azure/azure-resource-manager/bicep/install). Offline validation used CLI 2.94.1 / Bicep 0.46.1. Install Bicep explicitly before provisioning; bootstrap does not install it. |
   | Azure Developer CLI | [azd](https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd) **1.40.1+**; the installed 1.40.1 help was checked for the commands below |
   | Foundry azd extensions | `microsoft.foundry`, `azure.ai.projects`, `azure.ai.agents`, `azure.ai.connections`, `azure.ai.toolboxes`; minimums in `azure.yaml`. Review/install compatible versions before starting; inspect `azd extension list --installed --output json`. |
   | Python | [Python 3.13](https://www.python.org/downloads/) for the hosted source, matching `python_3_13` in `azure.yaml`; `pip`/`venv`. Offline setup tests can use 3.11. |

3. Use a user identity in the **same Entra tenant** for Azure, Foundry and Fabric. The deployer needs resource create/update rights and separate `Microsoft.Authorization/roleAssignments/write` authority on the dedicated group; Contributor alone cannot grant RBAC. A subscription resource-group creator can create the new group, then an administrator can grant **Contributor** and **Role Based Access Control Administrator** scoped to that group. Do not request subscription Owner as a shortcut. `bootstrap.ps1` refuses a preexisting group unless its ownership tags match its printed plan (see below). The signed-in deployment **user object ID**, not a client/application ID, receives the scoped Foundry developer role. Service-principal automation is not covered by this bootstrap.
4. An administrator must enable/approve Fabric paid **F2**, Data Agents, Copilot, the relevant security groups and cross-geography processing/storage settings. [Fabric Data Agent prerequisites](https://learn.microsoft.com/fabric/data-science/concept-data-agent) and [tenant settings](https://learn.microsoft.com/fabric/admin/service-admin-portal-copilot) apply. A free/trial Fabric experience or an F2 allocation alone does not establish entitlement. The lakehouse-only route does not publish a Power BI semantic model; the optional semantic-model route needs **Pro/PPU** and extra Power BI permissions/settings. Obtain Fabric workspace/item, OneLake and Data Agent rights for each intended caller; Azure RBAC is not Fabric item authorization.
5. Check [hosted-agent region availability](https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agents), [model region/quota availability](https://learn.microsoft.com/azure/ai-foundry/openai/concepts/models), [Search regions](https://learn.microsoft.com/azure/search/search-region-support) and [Fabric availability](https://learn.microsoft.com/fabric/admin/region-availability). Choose regions explicitly: Foundry and Search need not be co-located; Fabric defaults to `westus2`. `eastus2`/`centralindia` were historical regions, not universal availability guarantees. `DisallowedForCrossGeo` requires approved tenant settings/regions, not a code bypass.
6. This path uses preview capabilities/contracts: Search management `2026-03-01-preview` (serverless/agentic plan), Search knowledge-source/retrieval `2026-05-01-preview`, and the repository's Foundry/Fabric SDK/API versions. Confirm they remain available. No automatic API upgrade/fallback is performed. Models are pinned in **both** `infra\bootstrap.bicep` and `azure.yaml`: `gpt-5.4-mini` version `2026-03-17`, GlobalStandard capacity **50**, and `text-embedding-3-small` version `1`, capacity **10**. Approve quota/region and change both declarations together if these are unavailable; capacity is a quota allocation, not a spending ceiling.

**Cost gates:** bootstrap creates usage-billed models and serverless Search (storage and successful ingestion can bill); KB setup uploads/embeds data even with no smoke query; hosted deployment can create running compute; Fabric `--apply` starts/resumes a continuously billed F2 and runs real notebook/MCP validation; optional chat uses a continuously billed **Linux B1** plan, not the historical Free plan. No automatic cost cap or pause is provided. Review Azure/Fabric budgets before each write stage.

## 2. Sign in, choose a fresh name, create Python environments

```powershell
$tenant = '<tenant-guid>'
$subscription = '<subscription-guid>'
$demoEnv = 'hr-demo-dev'       # 3–24 lowercase letters/digits/hyphens, beginning with a letter
$foundryLocation = '<approved-foundry-region>'
$searchLocation = '<approved-serverless-search-region>'
az login --tenant $tenant
if ($LASTEXITCODE -ne 0) { throw 'Azure sign-in failed' }
az account set --subscription $subscription
if ($LASTEXITCODE -ne 0) { throw 'Subscription selection failed' }
azd auth login --tenant-id $tenant
if ($LASTEXITCODE -ne 0) { throw 'azd sign-in failed' }
```

For all subsequent `azd` commands, set `$env:AZURE_DEV_USER_AGENT = 'microsoft_foundry_skill'` in the invocation shell only; do not persist it through `azd env set`, a profile, `.env`, or `azure.yaml`. To scope it strictly around a command/script:

```powershell
$oldAgent = $env:AZURE_DEV_USER_AGENT
try {
    $env:AZURE_DEV_USER_AGENT = 'microsoft_foundry_skill'
    azd version
} finally { $env:AZURE_DEV_USER_AGENT = $oldAgent }
```

Create environments before using any `.venv` paths (Windows Python launcher shown):

```powershell
py -3.13 -m venv .venv-setup
.\.venv-setup\Scripts\python.exe -m pip install -r .\requirements-setup.txt
if ($LASTEXITCODE -ne 0) { throw 'Setup dependencies failed' }
py -3.13 -m venv .\src\agent-framework-agent-with-foundry-toolbox-responses\.venv
.\src\agent-framework-agent-with-foundry-toolbox-responses\.venv\Scripts\python.exe -m pip install -e .\src\agent-framework-agent-with-foundry-toolbox-responses
if ($LASTEXITCODE -ne 0) { throw 'Hosted source dependencies failed' }
```

`requirements-setup.txt` is for setup/tests and pins **`azure-search-documents==12.2.0b1`**, whose preview Fabric Data Agent models are required (stable 12.1.0 does not provide them). It includes chat requirements. The source `pyproject.toml`/`uv.lock` describe hosted dependencies. Keep environments/caches private and out of Git. No uncreated local environment or external Downloads dataset is assumed.

## 3. Provision Foundry + Search first, then link azd

```powershell
$bootstrap = @{
    EnvironmentName = $demoEnv; SubscriptionId = $subscription; TenantId = $tenant
    Location = $foundryLocation; SearchLocation = $searchLocation; FabricLocation = 'westus2'
}
.\scripts\bootstrap.ps1 @bootstrap          # entirely offline plan; no CLI calls or files written
```

Names use a SHA-256 suffix derived from tenant + subscription + environment (not a person's username). The plan includes the exact new resource group, account, Search service and Fabric capacity name. A global-name collision fails rather than modifying another group's resources. Select another fresh environment name if necessary. The Fabric capacity is **named**, not created, at this stage.

If the deployer lacks subscription-level group creation/RBAC rights, ask an administrator to create the **exact printed group** in the selected subscription/location with tags `demo-owner=foundry-iq-fabric-demo`, `azd-env-name=<environment>` and `bootstrap-scope=<printed-bootstrapScope>`, and grant the two scoped roles from section 1. The script will reuse only that matching group. Keep it exclusive to this demo; do not add unrelated resources.

After reviewing the costs and scoped grants, execute (with the invocation-only user-agent setting described above):

```powershell
.\scripts\bootstrap.ps1 @bootstrap -Apply
if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) { throw 'Bootstrap failed; inspect before retrying' }
. .\scripts\load_demo_env.ps1 -EnvironmentName $demoEnv
```

`-Apply` verifies Azure subscription/tenant, checks azd authentication without signing in, checks group ownership/location, deploys `infra\bootstrap.bicep`, persists **nonsecret** ARM outputs into the explicitly named azd environment, and runs supported **`azd ai project add --project-id <actual-ARM-output>`**. It does not reinitialize or overwrite the scaffold. `ai-project.endpoint` in `azure.yaml` binds to the provisioned project; never remove this to accidentally create a second project. `USE_EXISTING_AI_PROJECT` is maintained by azd. Do not rerun `azd ai agent init` in this working repository.

Bootstrap grants only these application/data roles (in addition to the deployer's preexisting management rights):

| Identity | Scope | Role / purpose |
|---|---|---|
| Search system MI | Dedicated Foundry account | Cognitive Services OpenAI User: embeddings and KB planning/generation |
| Foundry project system MI | Dedicated Foundry account | Cognitive Services OpenAI User: hosted model calls |
| Foundry project system MI | Dedicated Search service | Search Index Data Reader: toolbox KB service authentication |
| Deployment user | Dedicated Foundry account | Azure AI Developer: project/agent development |
| Optional chat system MI | Dedicated project / Search | Azure AI User / Search Index Data Reader; created later |

Allow time for role propagation, then test the original operation with its real identity; an assignment is not proof of effective access. Do not broaden to subscription roles to conceal a 403. Foundry is keyless. Search permits Entra plus admin keys because `setup_knowledge.py` currently requires an admin key for source creation/upload. Keys are not passed to Foundry or deployed chat. The agent's web/code/KB definitions and disabled sensitive-content telemetry are retained.

## 4. Configure uploaded documents + Learn + Web knowledge sources

The three committed fictional HR documents in `data\knowledge` are uploaded; no confidential customer corpus is included. Uploaded files do not inherit filesystem ACLs. Their service-level reader access is not per-user document authorization. Microsoft Learn and Web sources are enabled by the existing setup utility; approve outbound public retrieval separately. **Web Knowledge Source note:** the Microsoft Data Protection Addendum does not apply to data sent to Web Knowledge Source; that data leaves the Azure compliance and Geo boundary. Do not submit confidential questions to briefing/web tools.

```powershell
try {
    $key = az search admin-key show --subscription $env:AZURE_SUBSCRIPTION_ID `
        --resource-group $env:AZURE_RESOURCE_GROUP --service-name $env:AZURE_SEARCH_SERVICE_NAME `
        --query primaryKey --output tsv
    if ($LASTEXITCODE -ne 0 -or -not $key) { throw 'Search key acquisition failed' }
    $env:SEARCH_API_KEY = ($key -join '').Trim()
    .\.venv-setup\Scripts\python.exe .\scripts\setup_knowledge.py --configure-only
    if ($LASTEXITCODE -ne 0) { throw 'Knowledge setup failed' }
} finally {
    Remove-Item Env:SEARCH_API_KEY -ErrorAction SilentlyContinue
    $key = $null
}
```

This creates `enterprise-documents`, `microsoft-learn`, `live-web` and KB `enterprise-knowledge`, waits for ingestion, and skips the **extra smoke retrieval/model request**. Embeddings/ingestion can still bill. Search starts on free semantic/agentic allowances; exceeding those requires separately approved plan changes, not silent unlimited billing. This is a new-environment setup, not an update strategy for arbitrary existing KBs: rerunning full setup rewrites its source references. After adding Fabric, use `--upload-files-only` for document-only refreshes; filename replacement is upload-first/delete-older and is still billable ingestion.

## 5. Connections, toolbox, hosted agent, actual endpoint

In the selected environment, use the invocation-only azd user-agent setting:

```powershell
azd provision --environment $demoEnv --no-prompt
if ($LASTEXITCODE -ne 0) { throw 'Project/connection provisioning failed' }
azd deploy agent-tools-managed --environment $demoEnv --no-prompt
if ($LASTEXITCODE -ne 0) { throw 'Toolbox deployment failed' }
azd deploy agent-framework-agent-with-foundry-toolbox-responses --environment $demoEnv --no-prompt
if ($LASTEXITCODE -ne 0) { throw 'Hosted agent deployment failed' }
azd ai agent show agent-framework-agent-with-foundry-toolbox-responses --environment $demoEnv --output json
```

Provision follows the existing-project linkage; Search and the KB already exist before connection/toolbox/hosted deployment. This repository does **not** declare independent azd infrastructure layers: `azd provision --service` is invalid, and service names are not layer names. Service selection above is the supported **positional** `azd deploy <service>` form.

Inspect the returned agent name/version/Responses endpoint and the project's Foundry portal deployment. Record that **actual** endpoint, including its `/protocols/openai/responses?api-version=v1` suffix, not the project URL or a historical endpoint:

```powershell
azd env set FOUNDRY_AGENT_ENDPOINT '<actual-hosted-Responses-endpoint>' --environment $demoEnv
. .\scripts\load_demo_env.ps1 -EnvironmentName $demoEnv
```

Review `azd ai project show --environment $demoEnv` and ensure `foundryiqsearch` metadata points at **this environment's** Search resource ID/location. Never manually set azd's internal `AI_PROJECT_DEPLOYMENTS`. If updating model declarations, keep the bootstrap and manifest aligned and review resulting quota changes.

## 6. Fabric Lakehouse + Data Agent and scoped state

Run the local-only preparation/plan first:

```powershell
.\.venv-setup\Scripts\python.exe .\scripts\deploy_hr_analytics.py --lakehouse-only
if ($LASTEXITCODE -ne 0) { throw 'Local HR validation failed' }
```

The corrected **50 CSVs, schemas and foreign keys** are committed in `data\fabric-hr`; no Downloads folder, private fixture copy or Power BI dashboard is required. Deployment stages CSVs to OneLake, persists 50 Delta tables (250,000 records), validates SQL metrics in a notebook and publishes a Data Agent with 10 curated tables. Selection/prompts are not RLS/OLS or an authorization boundary.

The shell helper sets absolute `FABRIC_STATE_PATH` to `.foundry\<environment>\support-semantic-state.json`. An explicit **nonsecret azd** `FABRIC_STATE_PATH` can override it, but use a different file for each environment. Python's legacy default without the helper is `.foundry\support-semantic-state.json`; never copy baseline state into a new environment. State must match subscription, tenant, group, capacity name, Fabric location and Search endpoint before IDs are accepted.

**Provisioning/validation separation:** bootstrap and KB configuration do not run inference smoke tests. Fabric's existing `--apply --lakehouse-only` command, however, includes real paid notebook and direct Data Agent MCP validation; there is no configure-only Fabric switch. Omit `--connect-iq` to defer the additional IQ retrieval test, or explicitly approve both with:

```powershell
try {
    $key = az search admin-key show --subscription $env:AZURE_SUBSCRIPTION_ID `
        --resource-group $env:AZURE_RESOURCE_GROUP --service-name $env:AZURE_SEARCH_SERVICE_NAME `
        --query primaryKey --output tsv
    if ($LASTEXITCODE -ne 0 -or -not $key) { throw 'Search key acquisition failed' }
    $env:SEARCH_API_KEY = ($key -join '').Trim()
    $token = az account get-access-token --tenant $env:AZURE_TENANT_ID `
        --resource https://search.azure.com --query accessToken --output tsv
    if ($LASTEXITCODE -ne 0 -or -not $token) { throw 'Delegated Search token acquisition failed' }
    $env:SEARCH_QUERY_SOURCE_TOKEN = ($token -join '').Trim()
    .\.venv-setup\Scripts\python.exe .\scripts\deploy_hr_analytics.py --apply --lakehouse-only --connect-iq
    if ($LASTEXITCODE -ne 0) { throw 'Fabric deployment/validation failed; inspect state and capacity billing' }
} finally {
    Remove-Item Env:SEARCH_API_KEY, Env:SEARCH_QUERY_SOURCE_TOKEN -ErrorAction SilentlyContinue
    $key = $null; $token = $null
}
. .\scripts\load_demo_env.ps1 -EnvironmentName $demoEnv
```

The source token must be the **end user's delegated Search token**, audience `https://search.azure.com`, current tenant, `user_impersonation`, and sufficient remaining lifetime (the deployer requires at least 30 minutes). It is **not** the Fabric MCP token or app MI token. If Azure CLI cannot obtain that delegated token under tenant policy, obtain consent/access through your administrator; do not borrow another identity or bypass checks. Tokens/keys stay in memory only: never `azd env set` them, put them in files/app settings, or enable debug/transcript logging while acquiring them.

Only after direct execution succeeds does `--connect-iq` create the first `fabric-support-analytics` source (or update this owned source), attach it while retaining other KB references, and require matching Fabric evidence; failed validation attempts rollback. Inspect failures rather than blindly rerunning paid stages. F2 stays active on **success or failure**. Reloading the helper imports `FABRIC_WORKSPACE_ID` and `FABRIC_DATA_AGENT_ID` from matching actual state and clears stale shell IDs when state is absent. Confirm the published item in `https://app.fabric.microsoft.com` and the source's workspace/Data Agent references. IDs are not copied from examples or trusted just because they are syntactically valid.

## 7. Optional authenticated browser chat (required for Live HR UI)

Local Enterprise briefing can run after creating/installing chat dependencies:

```powershell
.\.venv-setup\Scripts\python.exe -m pip install -r .\chat\requirements.txt
.\.venv-setup\Scripts\python.exe .\chat\server.py
```

Open `http://127.0.0.1:8090`. Requests are billed only when submitted. Local Live HR is intentionally **not** enabled by spoofing EasyAuth headers; it requires the deployed authenticated gateway. Do not expose the local stdlib server publicly.

For a new web app, first confirm `FOUNDRY_AGENT_ENDPOINT`, `FABRIC_WORKSPACE_ID` and `FABRIC_DATA_AGENT_ID` are populated from your deployment. Review `infra\chat.bicep`: it creates a Linux **B1** plan, Python 3.13 web app, managed identity, scoped roles and required nonsecret settings. It initially requires authentication with HTTP 401 and no provider, so it fails closed. It does not create an Entra application or acquire user tokens.

```powershell
if (-not $env:FOUNDRY_AGENT_ENDPOINT -or -not $env:FABRIC_WORKSPACE_ID -or -not $env:FABRIC_DATA_AGENT_ID) {
    throw 'Complete deployment and reload the matching environment first'
}
$webApp = "chat-$env:AZURE_AI_ACCOUNT_NAME" # same deterministic environment suffix
$inventory = az resource list --subscription $env:AZURE_SUBSCRIPTION_ID `
    --resource-group $env:AZURE_RESOURCE_GROUP --output json
if ($LASTEXITCODE -ne 0) { throw 'Could not verify chat resource-name ownership' }
$conflicts = @(($inventory -join "`n" | ConvertFrom-Json) | Where-Object { $_.name -in @($webApp, "plan-$webApp") })
if ($conflicts.Count) { throw 'An app/plan with this name already exists. Inspect it; initial provisioning must not overwrite it.' }
az deployment group create --name "fiq-chat-$demoEnv" --subscription $env:AZURE_SUBSCRIPTION_ID `
    --resource-group $env:AZURE_RESOURCE_GROUP --template-file .\infra\chat.bicep --parameters `
    environmentName=$demoEnv location=$env:AZURE_LOCATION webAppName=$webApp `
    foundryAccountName=$env:AZURE_AI_ACCOUNT_NAME foundryProjectName=$env:AZURE_AI_PROJECT_NAME `
    searchServiceName=$env:AZURE_SEARCH_SERVICE_NAME foundryAgentEndpoint=$env:FOUNDRY_AGENT_ENDPOINT `
    fabricWorkspaceId=$env:FABRIC_WORKSPACE_ID fabricDataAgentId=$env:FABRIC_DATA_AGENT_ID
if ($LASTEXITCODE -ne 0) { throw 'Chat infrastructure failed' }
azd env set WEB_APP_NAME $webApp --environment $demoEnv
```

### Create the single-tenant Entra application and consent, from scratch

Use the [App Service Entra setup](https://learn.microsoft.com/azure/app-service/configure-authentication-provider-aad) with a tenant administrator as needed:

1. Azure portal → this **App Service** → **Authentication** → **Add identity provider** → **Microsoft** → **Workforce (current tenant)** → **Create new app registration**, named for this app. Choose **Current tenant — Single tenant**. Never select multitenant/personal accounts. The wizard creates the application/service principal and saves its client secret in the App Service secret setting (not Git or azd). Set an owner/rotation policy; use a Key Vault reference if required by your organization.
2. Require authentication, HTTPS and the token store. After adding Microsoft, set unauthenticated requests to **HTTP 302 redirect to Microsoft** for the browser. Restrict allowed tenants to `$env:AZURE_TENANT_ID`. Under the Microsoft provider, ensure issuer `https://login.microsoftonline.com/<your-tenant-id>/v2.0`; allowed audiences contain only this application's client ID / `api://<client-id>` if used. Do **not** add the Search audience as an inbound audience: Search is the downstream token audience, not this web app.
3. Entra admin center → **App registrations** → the newly created app → **Authentication**: verify Web redirect URI `https://<your-app>.azurewebsites.net/.auth/login/aad/callback` (use the actual output hostname if Azure supplies a different one). Do not enable public-client flows or implicit grants as a token workaround. Record the nonsecret client ID for operations.
4. App registration → **API permissions** → **Add a permission** → **APIs my organization uses** → **Azure AI Search** (`https://search.azure.com`) → **Delegated permissions** → **user_impersonation**. Grant administrator consent for this tenant if required. Do not choose an application permission, Fabric token audience, or create a same-named scope on your own app in place of Search's permission. Unneeded Graph permissions can be removed after reviewing the sign-in flow; no Graph HR data access is needed by chat.
5. Configure the provider's downstream login scope. Use Azure portal **API Playground** as in [OAuth token configuration](https://learn.microsoft.com/azure/app-service/configure-authentication-oauth-tokens#configure-the-microsoft-entra-provider-to-supply-refresh-tokens): GET `subscriptions/<sub>/resourceGroups/<group>/providers/Microsoft.Web/sites/<app>/config/authsettingsV2?api-version=2024-11-01`, copy its existing **properties** into the PUT request without removing other authentication settings, and set `identityProviders.azureActiveDirectory.login.loginParameters` to:

   ```json
   ["scope=openid profile email offline_access https://search.azure.com/user_impersonation"]
   ```

   Keep `login.tokenStore.enabled=true`, `platform.enabled=true` and `globalValidation.requireAuthentication=true`. PUT the reviewed full settings back at the same path. Do not save auth responses or secrets in this repository. An administrator can use an approved ARM client instead; the authV2 CLI extension is not required for this portal procedure.
6. Entra **Enterprise applications** → this app: set **Assignment required? Yes**, assign the approved demo users/groups, and verify tenant Conditional Access requirements. Those users also need underlying Fabric workspace/Lakehouse/Data Agent permissions in Fabric. The app MI gets only Search service-reader access and Foundry invoke access from Bicep; it must **not** substitute for the user's Fabric rights or be granted administrator access to Fabric.
7. Sign out using `/.auth/logout` and sign in again after consent/scope changes. EasyAuth injects the principal ID and Search delegated access token; the gateway checks their tenant/identity/scope/expiry and sends the user token separately as `x-ms-query-source-authorization`. Do not copy tokens from `/.auth/me` into logs/issues or accept local header tokens. Confirm an entitled user succeeds and an unassigned/unentitled user is denied; consent alone does not prove authorization.

### Package and deploy only after authentication is configured

```powershell
$packageDir = Join-Path '.foundry' $demoEnv
New-Item -ItemType Directory -Path $packageDir -Force | Out-Null
$zip = Join-Path $packageDir 'chat.zip'
Compress-Archive -Path .\chat\* -DestinationPath $zip -Force
az webapp deploy --subscription $env:AZURE_SUBSCRIPTION_ID --resource-group $env:AZURE_RESOURCE_GROUP `
    --name $webApp --src-path $zip --type zip
if ($LASTEXITCODE -ne 0) { throw 'Chat deployment failed' }
```

The ZIP root contains `server.py`, `telemetry.py`, `requirements.txt` and `static\`. App Service remote build installs chat requirements; startup is `python server.py` on port 8000, not Flask/gunicorn. No ACR is needed. Do not rerun the initial chat Bicep after configuring authentication: its fail-closed auth resource would reset the provider configuration. Use reviewed code-only deployment for updates; update hashed asset URLs when changing static files.

Optional telemetry: create a dedicated Application Insights/Log Analytics resource in the same owned group through the portal; add its connection string only to the chat's `APPLICATIONINSIGHTS_CONNECTION_STRING` App Service setting. Connect the project to that App Insights resource through Foundry for hosted traces; do not manually inject the reserved variable into hosted settings. Keep content capture disabled. This bootstrap does not create telemetry resources or prove traces arrive; inspect request/dependency operation IDs after an approved request. Never log tokens/prompts/answers, or fabricate internal Fabric spans.

## 8. Offline checks and separately approved billed smoke tests

No Azure sign-in/resource call is needed for these checks after dependencies are installed:

```powershell
az bicep build --file .\infra\bootstrap.bicep --no-restore --stdout > $null
if ($LASTEXITCODE -ne 0) { throw 'Bootstrap Bicep failed' }
az bicep build --file .\infra\chat.bicep --no-restore --stdout > $null
if ($LASTEXITCODE -ne 0) { throw 'Chat Bicep failed' }
.\scripts\test_bootstrap.ps1
.\.venv-setup\Scripts\python.exe -m unittest discover -s scripts -p 'test_*.py' -q
git diff --check
```

The PowerShell tests mock all Azure/azd calls and verify offline planning, deterministic names, nonzero native-exit stopping, tenant/group guards, supported project linkage, allowlisted env import, wrong-state rejection and stale-ID clearing. Offline build/tests do **not** verify service availability, RBAC propagation, consent, model compatibility, Fabric execution or browser sign-in.

With explicit cost approval and the dedicated F2 active, submit a small bounded smoke set:

- **Enterprise briefing:** ask for Employee Count, Active Employees and High Risk Employees with definitions and private-document citations. Expect **5,000 / 2,980 / 2,000**; High Risk means synthetic High/Critical flags, not predicted departures. Check source snippets, not only fluent text.
- **Live HR browser:** sign in as an assigned, entitled user, select **HR — Fabric IQ**, ask the same counts, and require references to the **matching** workspace/Data Agent and persisted Lakehouse metrics. It must not silently return a web-only/model-only substitute. Every HR question is independent; briefing retains conversation context.
- Verify new-conversation/sign-out behavior, missing configuration errors, paused-capacity errors and a denied-user case. Compare important counts/denominators to SQL, not just citations. The fixture has 50 source tables versus ten curated agent tables.

The historical six-question evaluation passed generic checks yet missed a 50-versus-10 table scope error. It is not factual-accuracy certification. Optional `setup_router_agent.py` and `setup_agent_evals.py` are **not prerequisites**. Load this same azd environment first; the router uses its configured account/project and evaluation resolves its target from azd. Preview the router without `--apply`; `--apply --test` provisions the optional standalone router and makes a billed smoke request. Evaluation requires an explicit **actual new agent version**, never an assumed historical version `5`:

```powershell
. .\scripts\load_demo_env.ps1 -EnvironmentName $demoEnv
.\.venv-setup\Scripts\python.exe .\scripts\setup_router_agent.py
.\.venv-setup\Scripts\python.exe .\scripts\setup_agent_evals.py --agent-version <actual-version-from-agent-show>
# Only after reviewing target/model/consent/cost: add --apply --test for router,
# or --apply for evaluation (agent and judge calls are billed).
```

Router choices, savings and evaluation outcomes are not guaranteed. Inspect previews before applying; Work IQ, ontologies, production RLS, real HR feeds, dashboards and actions are out of scope.

## 9. Environment contract and troubleshooting

The selected **azd environment is the source of truth** for nonsecrets. Reload the helper after deployment or environment switches; it does not execute dotenv content. It never imports `SEARCH_API_KEY` or `SEARCH_QUERY_SOURCE_TOKEN`. It deliberately does not import Fabric IDs from arbitrary azd/sample values.

| Variables | Set by / requirement |
|---|---|
| `AZURE_SUBSCRIPTION_ID`, `AZURE_TENANT_ID`, `AZURE_RESOURCE_GROUP`, `AZURE_LOCATION` | Bootstrap explicit target/output; all runtime targets must agree |
| `AZURE_AI_ACCOUNT_NAME`, `AZURE_AI_PROJECT_NAME`, `AZURE_AI_PROJECT_ID`, `AZURE_AI_PROJECT_ENDPOINT` | Actual bootstrap ARM outputs; `FOUNDRY_PROJECT_ENDPOINT` is the same endpoint alias |
| `FOUNDRY_OPENAI_ENDPOINT` | Actual account OpenAI endpoint output |
| `SEARCH_ENDPOINT`, `AZURE_SEARCH_SERVICE_NAME`, `AZURE_SEARCH_RESOURCE_ID`, `AZURE_SEARCH_LOCATION` | New Search outputs; referenced by connection metadata/targets |
| `CHAT_DEPLOYMENT`, `EMBEDDING_DEPLOYMENT`, `AZURE_AI_MODEL_DEPLOYMENT_NAME` | Defaults `gpt-5.4-mini`, `text-embedding-3-small`, `gpt-5.4-mini`; align with both IaC/manifest declarations |
| `FABRIC_LOCATION`, `FABRIC_CAPACITY_NAME` | `westus2` default / deterministic dedicated name; only F2 in that target is permitted |
| `FABRIC_STATE_PATH` | Absolute helper-selected per-env file; optional explicit azd override; no credentials |
| `FABRIC_WORKSPACE_ID`, `FABRIC_DATA_AGENT_ID` | Actual matching deployment state, loaded into shell only after deployment |
| `FOUNDRY_AGENT_ENDPOINT` | Actual deployed hosted Responses endpoint, explicitly recorded with `azd env set` |
| `WEB_APP_NAME` | Optional new chat app name; nonsecret azd value |
| `SEARCH_API_KEY`, `SEARCH_QUERY_SOURCE_TOKEN` | Transient shell-only credentials acquired/cleared within `try/finally`; **never persisted** |

| Symptom | Action |
|---|---|
| Bootstrap refuses existing group/env | Inspect the printed target and existing ownership/scope. Choose a new environment, not `--force` or baseline IDs. A failure can leave owned billable resources; review ARM deployment state before retrying. |
| `azd ai project add` / provision cannot resolve project | Verify selected env and actual ARM output; current extensions and authenticated tenant. Do not run scaffold init or guessed provision service flags. |
| 401/403 Search/Foundry | Distinguish setup key, project/chat service MI, Search outbound MI and end-user identity. Verify audience, selected target, narrow role and propagation. Do not auto-enable keys or grant broad roles as a retry. |
| Missing delegated token / repeated sign-in | Confirm EasyAuth secret, token store, tenant-only issuer, Search delegated permission/admin consent and loginParameters; sign out/in. Never use a Fabric token as the Search user token. |
| `DisallowedForCrossGeo`, quota or unavailable model/preview | Obtain administrator-approved geography/feature/quota or adjust the new-environment plan and both model declarations. No bypass or guaranteed region fallback. |
| Wrong/legacy state, missing IDs or paused F2 | Use the correct per-env file and reload it; inspect actual scoped capacity/item state. Do not copy IDs, delete unrelated state or auto-resume to inspect. |
| Hosted deployment works, Live HR fails | Different paths/identities: hosted briefing does not forward the user's Search token. Verify Data Agent publication, Fabric user rights, source evidence and the authenticated gateway separately. |
| Chat package/runtime error | Confirm ZIP root, remote-build deployment logs, Python runtime availability, `PORT=8000`, nonsecret app settings and managed-identity roles. Auth must remain required during troubleshooting. |

Public endpoints are used with Entra/RBAC, TLS and authenticated chat; this is **not private-only infrastructure**. VNet/private endpoints, DNS, approved egress and associated capacity/tier changes require a separate reviewed architecture. Serverless Search is not a substitute for private endpoint support. The fixture is fictional and the demo is not approved for real employee decisions or regulated HR deployment.

## 10. Pause and cleanup (only your owned environment)

With the correct helper-loaded target and explicit approval:

```powershell
.\.venv-setup\Scripts\python.exe .\scripts\deploy_hr_analytics.py --pause
if ($LASTEXITCODE -ne 0) { throw 'Pause failed; inspect dedicated capacity state' }
az webapp stop --subscription $env:AZURE_SUBSCRIPTION_ID --resource-group $env:AZURE_RESOURCE_GROUP --name $env:WEB_APP_NAME
```

Stop/disable the newly deployed hosted-agent version in the Foundry portal and verify no active sessions/recurring evaluations remain; stop the optional router only if you created it. Stopping a B1 web app does **not** stop plan charges. Paused Fabric retains storage/data costs; retained Search/storage/telemetry and protection can also bill. Keep Defender enabled; do not disable subscription protections to save demo cost.

For permanent teardown, inventory exact created resources and Fabric workspace/item IDs, obtain backups/retention approval, then delete **only** those Fabric items/workspace and the dedicated capacity/group after dependency checks. Entra app registration/service principal/consent are tenant objects and require separate removal by the owner/admin. Verify actual deletion and remaining charges. **Do not rely on `azd down`**: Foundry was linked as existing and the bootstrap/Fabric/chat resources are not all azd-owned. Do not delete a group containing unrelated resources or alter the historical baseline. Preserve required nonsecret evidence privately before removing local `.azure`/per-env `.foundry` state.

Historical operations and recovery remain in [BASELINE-OPERATIONS.md](BASELINE-OPERATIONS.md) and [WORKING-BASELINE.md](WORKING-BASELINE.md); their dated live evidence is separate from this path's offline validation.
