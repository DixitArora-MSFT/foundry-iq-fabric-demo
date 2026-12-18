#Requires -Version 7.2
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$bootstrap = Join-Path $PSScriptRoot 'bootstrap.ps1'
$loader = Join-Path $PSScriptRoot 'load_demo_env.ps1'
$subscription = '00000000-0000-0000-0000-000000000001'
$tenant = '00000000-0000-0000-0000-000000000002'
$name = "offline-$([guid]::NewGuid().ToString('N').Substring(0, 12))"
$fixtureDir = Join-Path $root ".foundry\$name"
$originalEnvironment = @{}
foreach ($item in Get-ChildItem Env:) { $originalEnvironment[$item.Name] = $item.Value }
$oldExit = $global:LASTEXITCODE
$global:FiqBootstrapTest = @{ Calls = [Collections.Generic.List[string]]::new(); Mode = 'no-calls'; EnvLines = @() }

function Assert([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw "FAILED: $Message" }
}
function Assert-Throws([scriptblock]$Action, [string]$Expected) {
    $failure = $null
    try { & $Action | Out-Null } catch { $failure = $_.Exception.Message; if (-not $failure.Contains($Expected)) { Write-Host $_.ScriptStackTrace } }
    Assert ($failure -and $failure.Contains($Expected)) "Expected failure containing '$Expected'; got '$failure'"
}
function az {
    $global:LASTEXITCODE = 0
    $command = $args -join ' '
    $global:FiqBootstrapTest.Calls.Add("az $command")
    if ($global:FiqBootstrapTest.Mode -eq 'no-calls') { throw 'Unexpected cloud CLI call' }
    if ($command -like 'account show*') {
        if ($global:FiqBootstrapTest.Mode -eq 'native-failure') { $global:LASTEXITCODE = 7; return }
        $actualTenant = if ($global:FiqBootstrapTest.Mode -eq 'wrong-tenant') { $subscription } else { $tenant }
        return (@{id=$subscription;tenantId=$actualTenant} | ConvertTo-Json -Compress)
    }
    if ($command -like 'ad signed-in-user*') { return '00000000-0000-0000-0000-000000000003' }
    if ($command -like 'group exists*') { return $(if ($global:FiqBootstrapTest.Mode -eq 'unowned-group') { 'true' } else { 'false' }) }
    if ($command -like 'group show*') { return '{"tags":{},"location":"eastus2"}' }
    if ($command -like 'group create*') { return }
    if ($command -like 'deployment group create*') {
        return (@{properties=@{outputs=@{environment=@{value=@{
            AZURE_AI_PROJECT_ID='/subscriptions/example/resourceGroups/example/providers/Microsoft.CognitiveServices/accounts/example/projects/example'
            AZURE_AI_PROJECT_ENDPOINT='https://example.services.ai.azure.com/api/projects/example'
            FOUNDRY_OPENAI_ENDPOINT='https://example.openai.azure.com'
        }}}}} | ConvertTo-Json -Depth 8 -Compress)
    }
    throw "Unexpected az command: $command"
}
function azd {
    $global:LASTEXITCODE = 0
    $command = $args -join ' '
    $global:FiqBootstrapTest.Calls.Add("azd $command")
    if ($global:FiqBootstrapTest.Mode -eq 'no-calls') { throw 'Unexpected azd call' }
    if ($command -like 'env get-values*') { return $global:FiqBootstrapTest.EnvLines }
    if ($command -eq 'auth login --check-status') { return }
    if ($command -like 'env new*' -or $command -like 'env set*' -or $command -like 'ai project add*') { return }
    throw "Unexpected azd command: $command"
}

try {
    $parameters = @{EnvironmentName=$name;SubscriptionId=$subscription;TenantId=$tenant;Location='eastus2';SearchLocation='centralindia'}
    $first = & $bootstrap @parameters | ConvertFrom-Json
    $second = & $bootstrap @parameters | ConvertFrom-Json
    Assert ($global:FiqBootstrapTest.Calls.Count -eq 0) 'Plan must not call any CLI'
    Assert ($first.resourceGroup -eq $second.resourceGroup) 'Names must be deterministic'
    $other = & $bootstrap @parameters -FabricLocation westus3 | ConvertFrom-Json
    Assert ($first.fabricCapacity -eq $other.fabricCapacity) 'Naming seed must not depend on region'

    foreach ($case in @{'native-failure'='exit 7';'wrong-tenant'='does not match';'unowned-group'='not owned'}.GetEnumerator()) {
        $global:FiqBootstrapTest.Mode = $case.Key
        $global:FiqBootstrapTest.Calls.Clear()
        Assert-Throws { & $bootstrap @parameters -Apply } $case.Value
        Assert (-not ($global:FiqBootstrapTest.Calls | Where-Object { $_ -like 'az deployment*' })) 'Guard failure must prevent deployment'
    }
    $global:FiqBootstrapTest.Mode = 'success'
    $global:FiqBootstrapTest.Calls.Clear()
    & $bootstrap @parameters -Apply | Out-Null
    Assert ([bool]($global:FiqBootstrapTest.Calls | Where-Object { $_ -like 'azd ai project add --project-id*' })) 'Must link supported existing-project command'
    Assert (-not ($global:FiqBootstrapTest.Calls | Where-Object { $_ -match '(agent init|deploy|login|extension install)' -and $_ -notlike 'az deployment group create*' -and $_ -ne 'azd auth login --check-status' })) 'Bootstrap must not deploy apps, initialize scaffolds, sign in, or install'

    New-Item -ItemType Directory -Path $fixtureDir -Force | Out-Null
    $statePath = Join-Path $fixtureDir 'support-semantic-state.json'
    $state = [ordered]@{
        subscriptionId=$subscription;tenantId=$tenant;resourceGroup='rg-offline';capacityName='fcoffline'
        fabricLocation='westus2';searchEndpoint='https://offline.search.windows.net'
        workspaceId='00000000-0000-0000-0000-000000000004';dataAgentId='00000000-0000-0000-0000-000000000005'
    }
    $state | ConvertTo-Json | Set-Content -LiteralPath $statePath
    $global:FiqBootstrapTest.EnvLines = @(
        "AZURE_SUBSCRIPTION_ID=`"$subscription`"", "AZURE_TENANT_ID=`"$tenant`"",
        'AZURE_RESOURCE_GROUP="rg-offline"', 'FABRIC_CAPACITY_NAME="fcoffline"',
        'FABRIC_LOCATION="westus2"', 'SEARCH_ENDPOINT="https://offline.search.windows.net"',
        'SEARCH_API_KEY="do-not-import"', 'SEARCH_QUERY_SOURCE_TOKEN="do-not-import"',
        'FOUNDRY_AGENT_ENDPOINT="$(throw unsafe-evaluation)"'
    )
    $env:SEARCH_API_KEY = 'shell-only'
    $env:SEARCH_QUERY_SOURCE_TOKEN = 'shell-token-only'
    & $loader -EnvironmentName $name
    Assert ($env:FABRIC_STATE_PATH -eq $statePath) 'State path must be absolute and environment-specific'
    Assert ($env:FABRIC_WORKSPACE_ID -eq $state.workspaceId -and $env:FABRIC_DATA_AGENT_ID -eq $state.dataAgentId) 'Load actual state IDs'
    Assert ($env:SEARCH_API_KEY -eq 'shell-only' -and $env:SEARCH_QUERY_SOURCE_TOKEN -eq 'shell-token-only') 'Never import or alter transient credentials'
    Assert ($env:FOUNDRY_AGENT_ENDPOINT -eq '$(throw unsafe-evaluation)') 'Do not execute env content'

    $state.tenantId = $subscription
    $state | ConvertTo-Json | Set-Content -LiteralPath $statePath
    $env:AZURE_RESOURCE_GROUP = 'sentinel'
    Assert-Throws { & $loader -EnvironmentName $name } 'does not match'
    Assert ($env:AZURE_RESOURCE_GROUP -eq 'sentinel') 'Mismatched state must not partially change environment'
    Remove-Item -LiteralPath $statePath
    & $loader -EnvironmentName $name
    Assert (-not $env:FABRIC_WORKSPACE_ID -and -not $env:FABRIC_DATA_AGENT_ID) 'A new environment must clear stale Fabric IDs'
    Write-Host 'PASS: offline plan, deterministic naming, native failure, target/ownership guards, existing-project linkage, safe env loading, state binding, stale-ID clearing.'
} finally {
    if (Test-Path -LiteralPath $fixtureDir) { Remove-Item -LiteralPath $fixtureDir -Recurse -Force }
    foreach ($item in Get-ChildItem Env:) {
        if (-not $originalEnvironment.ContainsKey($item.Name)) { [Environment]::SetEnvironmentVariable($item.Name, $null, 'Process') }
    }
    foreach ($entry in $originalEnvironment.GetEnumerator()) { [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, 'Process') }
    $global:LASTEXITCODE = $oldExit
    Remove-Variable FiqBootstrapTest -Scope Global
}
