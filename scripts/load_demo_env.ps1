#Requires -Version 7.2
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z][a-z0-9-]{1,22}[a-z0-9]$')][string]$EnvironmentName
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$allowed = @(
    'AZURE_SUBSCRIPTION_ID', 'AZURE_TENANT_ID', 'AZURE_RESOURCE_GROUP', 'AZURE_LOCATION',
    'AZURE_AI_ACCOUNT_NAME', 'AZURE_AI_PROJECT_NAME', 'AZURE_AI_PROJECT_ID',
    'AZURE_AI_PROJECT_ENDPOINT', 'FOUNDRY_PROJECT_ENDPOINT', 'FOUNDRY_OPENAI_ENDPOINT',
    'AZURE_SEARCH_SERVICE_NAME', 'AZURE_SEARCH_RESOURCE_ID', 'AZURE_SEARCH_LOCATION', 'SEARCH_ENDPOINT',
    'CHAT_DEPLOYMENT', 'EMBEDDING_DEPLOYMENT', 'AZURE_AI_MODEL_DEPLOYMENT_NAME',
    'FOUNDRY_AGENT_ENDPOINT', 'FABRIC_LOCATION', 'FABRIC_CAPACITY_NAME',
    'TOOLBOX_AGENT_TOOLS_MANAGED_MCP_ENDPOINT', 'WEB_APP_NAME'
)
$values = @{}
Push-Location $root
try {
    $lines = & azd env get-values --environment $EnvironmentName
    if ($LASTEXITCODE -ne 0) { throw "Could not read azd environment '$EnvironmentName'. No shell values were changed." }
    foreach ($line in $lines) {
        if ($line -match '^([A-Z][A-Z0-9_]*)="(.*)"$') {
            if ($Matches[1] -in $allowed -or $Matches[1] -eq 'FABRIC_STATE_PATH') {
                $values[$Matches[1]] = $Matches[2]
            }
        }
    }
} finally { Pop-Location }

foreach ($required in 'AZURE_SUBSCRIPTION_ID', 'AZURE_TENANT_ID', 'AZURE_RESOURCE_GROUP', 'FABRIC_CAPACITY_NAME', 'FABRIC_LOCATION', 'SEARCH_ENDPOINT') {
    if (-not $values[$required]) { throw "azd environment is missing $required. No shell values were changed." }
}
if (-not $values.AZURE_AI_PROJECT_ENDPOINT -and $values.FOUNDRY_PROJECT_ENDPOINT) {
    $values.AZURE_AI_PROJECT_ENDPOINT = $values.FOUNDRY_PROJECT_ENDPOINT
}
if ($values.AZURE_AI_PROJECT_ENDPOINT -and $values.FOUNDRY_PROJECT_ENDPOINT -and $values.AZURE_AI_PROJECT_ENDPOINT.TrimEnd('/') -ne $values.FOUNDRY_PROJECT_ENDPOINT.TrimEnd('/')) {
    throw 'Conflicting project endpoint aliases in azd environment. No shell values were changed.'
}
$statePath = $values.FABRIC_STATE_PATH
if (-not $statePath) { $statePath = ".foundry\$EnvironmentName\support-semantic-state.json" }
if (-not [IO.Path]::IsPathRooted($statePath)) { $statePath = Join-Path $root $statePath }
$statePath = [IO.Path]::GetFullPath($statePath)
$workspaceId = $null
$agentId = $null
if (Test-Path -LiteralPath $statePath) {
    $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
    $scope = @{
        subscriptionId = 'AZURE_SUBSCRIPTION_ID'; tenantId = 'AZURE_TENANT_ID'
        resourceGroup = 'AZURE_RESOURCE_GROUP'; capacityName = 'FABRIC_CAPACITY_NAME'
        fabricLocation = 'FABRIC_LOCATION'; searchEndpoint = 'SEARCH_ENDPOINT'
    }
    foreach ($entry in $scope.GetEnumerator()) {
        $actual = [string]$state.($entry.Key)
        $expected = [string]$values[$entry.Value]
        if (-not $actual -or $actual.TrimEnd('/') -ne $expected.TrimEnd('/')) {
            throw "Fabric state does not match this environment on $($entry.Key). No shell values were changed."
        }
    }
    if ($state.workspaceId) { $workspaceId = ([guid]$state.workspaceId).ToString() }
    if ($state.dataAgentId) { $agentId = ([guid]$state.dataAgentId).ToString() }
}

# Do not evaluate .env content as PowerShell, and never import keys or delegated tokens.
foreach ($name in $allowed) {
    [Environment]::SetEnvironmentVariable($name, $values[$name], 'Process')
}
$env:AZURE_ENV_NAME = $EnvironmentName
$env:FABRIC_STATE_PATH = $statePath
[Environment]::SetEnvironmentVariable('FABRIC_WORKSPACE_ID', $workspaceId, 'Process')
[Environment]::SetEnvironmentVariable('FABRIC_DATA_AGENT_ID', $agentId, 'Process')
Write-Host "Loaded '$EnvironmentName' into this shell. Fabric state: $statePath"
if (-not $workspaceId -or -not $agentId) {
    Write-Host 'Fabric workspace/data-agent IDs are unset until the matching deployment state contains actual IDs. Reload after Fabric deployment.'
}
