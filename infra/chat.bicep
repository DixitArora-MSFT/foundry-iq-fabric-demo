targetScope = 'resourceGroup'

param environmentName string
param location string
param webAppName string
param foundryAccountName string
param foundryProjectName string
param searchServiceName string
param foundryAgentEndpoint string
param fabricWorkspaceId string
param fabricDataAgentId string

var tags = {
  'azd-env-name': environmentName
  'demo-owner': 'foundry-iq-fabric-demo'
}

resource account 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = { name: foundryAccountName }
resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' existing = {
  parent: account
  name: foundryProjectName
}
resource search 'Microsoft.Search/searchServices@2026-03-01-preview' existing = { name: searchServiceName }

resource plan 'Microsoft.Web/serverfarms@2024-11-01' = {
  name: 'plan-${webAppName}'
  location: location
  kind: 'linux'
  sku: { name: 'B1', tier: 'Basic', capacity: 1 }
  tags: tags
  properties: { reserved: true }
}

resource app 'Microsoft.Web/sites@2024-11-01' = {
  name: webAppName
  location: location
  kind: 'app,linux'
  identity: { type: 'SystemAssigned' }
  tags: tags
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    publicNetworkAccess: 'Enabled'
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.13'
      appCommandLine: 'python server.py'
      alwaysOn: false
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appSettings: [
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
        { name: 'PORT', value: '8000' }
        { name: 'AZURE_TENANT_ID', value: tenant().tenantId }
        { name: 'FOUNDRY_AGENT_ENDPOINT', value: foundryAgentEndpoint }
        { name: 'SEARCH_ENDPOINT', value: 'https://${searchServiceName}.search.windows.net' }
        { name: 'FABRIC_WORKSPACE_ID', value: fabricWorkspaceId }
        { name: 'FABRIC_DATA_AGENT_ID', value: fabricDataAgentId }
        { name: 'OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT', value: 'false' }
      ]
    }
  }
}

// Fail closed before any code upload or identity-provider configuration.
resource authentication 'Microsoft.Web/sites/config@2024-11-01' = {
  parent: app
  name: 'authsettingsV2'
  properties: {
    platform: { enabled: true }
    globalValidation: {
      requireAuthentication: true
      unauthenticatedClientAction: 'Return401'
    }
    httpSettings: { requireHttps: true }
    login: { tokenStore: { enabled: true } }
  }
}

resource chatToFoundry 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: project
  name: guid(project.id, app.id, 'ai-user')
  properties: {
    principalId: app.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '53ca6127-db72-4b80-b1b0-d745d6d5456d')
  }
}

resource chatToSearch 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: search
  name: guid(search.id, app.id, 'reader')
  properties: {
    principalId: app.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '1407120a-92aa-4202-b7e9-c0e197c71c8f')
  }
}

output webAppName string = app.name
output webAppUrl string = 'https://${app.properties.defaultHostName}'
output managedIdentityPrincipalId string = app.identity.principalId
