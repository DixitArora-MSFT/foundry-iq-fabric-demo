#Requires -Version 7.2
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z][a-z0-9-]{1,22}[a-z0-9]$')][string]$EnvironmentName,
    [Parameter(Mandatory)][guid]$SubscriptionId,
    [Parameter(Mandatory)][guid]$TenantId,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9]+$')][string]$Location,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9]+$')][string]$SearchLocation,
    [ValidatePattern('^[a-z0-9]+$')][string]$FabricLocation = 'westus2',
    [guid]$OperatorPrincipalId,
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$hashInput = "$TenantId/$SubscriptionId/$EnvironmentName"
$suffix = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($hashInput))).Substring(0, 12).ToLowerInvariant()
$resourceGroup = "rg-fiq-$EnvironmentName-$suffix"
$accountName = "fiq-$EnvironmentName-$suffix"
$projectName = "fiq-$EnvironmentName"
$searchName = "srch-$EnvironmentName-$suffix"
$capacityName = "fcfiq$($EnvironmentName.Replace('-', ''))$suffix"
$plan = [ordered]@{
    environment = $EnvironmentName
    tenant = "$TenantId"
    subscription = "$SubscriptionId"
    resourceGroup = $resourceGroup
    foundryAccount = $accountName
    foundryProject = $projectName
    foundryLocation = $Location
    searchService = $searchName
    searchLocation = $SearchLocation
    fabricCapacity = $capacityName
    fabricLocation = $FabricLocation
    bootstrapScope = $suffix
    resources = 'Foundry S0/project, gpt-5.4-mini (50), text-embedding-3-small (10), serverless Search, scoped RBAC'
    notCreated = 'Fabric capacity/items, knowledge sources, toolbox, hosted agent, chat, Entra app'
}
$plan | ConvertTo-Json
if (-not $Apply) {
    Write-Host 'Plan only: no CLI, login, cloud, local environment, or deployment calls. Review docs\SETUP.md; pass -Apply to provision billed resources and scoped permissions.'
    return
}

function Invoke-Checked {
    param([string]$Command, [string[]]$Arguments)
    $result = & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command failed (exit $LASTEXITCODE); stopping without retry or cleanup." }
    return $result
}

foreach ($command in 'az', 'azd') {
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) {
        throw "$command is required. Install it yourself and sign in manually; see docs\SETUP.md."
    }
}

Push-Location $root
try {
    $context = (Invoke-Checked az @('account', 'show', '--output', 'json')) -join "`n" | ConvertFrom-Json
    if ($context.id -ne "$SubscriptionId" -or $context.tenantId -ne "$TenantId") {
        throw 'Azure CLI context does not match the explicit subscription and tenant. Sign in manually to the correct tenant.'
    }
    Invoke-Checked azd @('auth', 'login', '--check-status') | Out-Null
    if (-not $OperatorPrincipalId -or $OperatorPrincipalId -eq [guid]::Empty) {
        $OperatorPrincipalId = ((Invoke-Checked az @('ad', 'signed-in-user', 'show', '--query', 'id', '--output', 'tsv')) -join '').Trim()
    }
    if ($OperatorPrincipalId -eq [guid]::Empty) { throw 'A deployment user object ID is required.' }

    # Never repoint a populated azd environment belonging to another target.
    $envFile = Join-Path $root ".azure\$EnvironmentName\.env"
    if (Test-Path -LiteralPath $envFile) {
        $saved = @{}
        foreach ($line in Get-Content -LiteralPath $envFile) {
            if ($line -match '^([A-Z][A-Z0-9_]*)="(.*)"$') { $saved[$Matches[1]] = $Matches[2] }
        }
        foreach ($entry in @{
            AZURE_SUBSCRIPTION_ID = "$SubscriptionId"; AZURE_TENANT_ID = "$TenantId"
            AZURE_RESOURCE_GROUP = $resourceGroup; AZURE_LOCATION = $Location
            AZURE_SEARCH_LOCATION = $SearchLocation; FABRIC_LOCATION = $FabricLocation
        }.GetEnumerator()) {
            if ($saved[$entry.Key] -and $saved[$entry.Key] -ne $entry.Value) {
                throw "Existing azd environment conflicts on $($entry.Key). Choose a fresh environment; do not overwrite it."
            }
        }
    }

    $exists = ((Invoke-Checked az @('group', 'exists', '--name', $resourceGroup, '--subscription', "$SubscriptionId", '--output', 'tsv')) -join '').Trim()
    if ($exists -eq 'true') {
        $group = (Invoke-Checked az @('group', 'show', '--name', $resourceGroup, '--subscription', "$SubscriptionId", '--output', 'json')) -join "`n" | ConvertFrom-Json
        if ($group.tags.'demo-owner' -ne 'foundry-iq-fabric-demo' -or $group.tags.'azd-env-name' -ne $EnvironmentName -or $group.tags.'bootstrap-scope' -ne $suffix -or $group.location -ne $Location) {
            throw 'The target resource group is not owned by this exact bootstrap environment/location. Refusing to modify it.'
        }
    } elseif ($exists -eq 'false') {
        Invoke-Checked az @('group', 'create', '--name', $resourceGroup, '--location', $Location, '--subscription', "$SubscriptionId", '--tags', 'demo-owner=foundry-iq-fabric-demo', "azd-env-name=$EnvironmentName", "bootstrap-scope=$suffix", '--output', 'none') | Out-Null
    } else { throw 'Could not establish resource-group existence; refusing writes.' }

    $deployment = (Invoke-Checked az @(
        'deployment', 'group', 'create', '--name', "fiq-bootstrap-$EnvironmentName",
        '--resource-group', $resourceGroup, '--subscription', "$SubscriptionId",
        '--template-file', (Join-Path $root 'infra\bootstrap.bicep'), '--parameters',
        "environmentName=$EnvironmentName", "location=$Location", "searchLocation=$SearchLocation",
        "fabricLocation=$FabricLocation", "operatorPrincipalId=$OperatorPrincipalId",
        "accountName=$accountName", "projectName=$projectName", "searchName=$searchName",
        "fabricCapacityName=$capacityName", '--output', 'json'
    )) -join "`n" | ConvertFrom-Json
    $values = $deployment.properties.outputs.environment.value
    if (-not $values.AZURE_AI_PROJECT_ID -or -not $values.AZURE_AI_PROJECT_ENDPOINT -or -not $values.FOUNDRY_OPENAI_ENDPOINT) {
        throw 'Deployment returned incomplete Foundry outputs; inspect the ARM deployment before proceeding.'
    }

    if (-not (Test-Path -LiteralPath $envFile)) {
        Invoke-Checked azd @('env', 'new', $EnvironmentName, '--subscription', "$SubscriptionId", '--location', $Location, '--no-prompt') | Out-Null
    }
    foreach ($entry in $values.PSObject.Properties) {
        Invoke-Checked azd @('env', 'set', $entry.Name, ([string]$entry.Value), '--environment', $EnvironmentName, '--no-prompt') | Out-Null
    }
    # The existing endpoint substitution already matches; no init/scaffold overwrite is needed.
    Invoke-Checked azd @('ai', 'project', 'add', '--project-id', ([string]$values.AZURE_AI_PROJECT_ID), '--environment', $EnvironmentName, '--no-prompt') | Out-Null
    Write-Host "Infrastructure created/updated in $resourceGroup. No retrieval or model smoke requests were made."
    Write-Host "Next: . .\scripts\load_demo_env.ps1 -EnvironmentName $EnvironmentName ; follow docs\SETUP.md for KB, connections, toolbox, hosted agent, and Fabric."
} finally {
    Pop-Location
}
