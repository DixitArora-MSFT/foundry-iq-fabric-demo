targetScope = 'resourceGroup'

@minLength(3)
@maxLength(24)
param environmentName string
param location string
param searchLocation string
param fabricLocation string = 'westus2'
@description('Object ID of the signed-in deployment user, not an application client ID.')
param operatorPrincipalId string
param accountName string
param projectName string
param searchName string
param fabricCapacityName string

var tags = {
  'azd-env-name': environmentName
  'demo-owner': 'foundry-iq-fabric-demo'
}
var openAiUser = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd')
var searchReader = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '1407120a-92aa-4202-b7e9-c0e197c71c8f')

resource account 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: accountName
  location: location
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  tags: tags
  properties: {
    allowProjectManagement: true
    customSubDomainName: accountName
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: account
  name: projectName
  location: location
  identity: { type: 'SystemAssigned' }
  tags: tags
  properties: {
    displayName: projectName
    description: 'Dedicated fictional HR and enterprise knowledge demo.'
  }
}

// Match azure.yaml. These models are owned by this bootstrap, not a shared account.
resource chatModel 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: account
  name: 'gpt-5.4-mini'
  sku: { name: 'GlobalStandard', capacity: 50 }
  properties: {
    model: { format: 'OpenAI', name: 'gpt-5.4-mini', version: '2026-03-17' }
  }
}

resource embeddingModel 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: account
  name: 'text-embedding-3-small'
  sku: { name: 'GlobalStandard', capacity: 10 }
  properties: {
    model: { format: 'OpenAI', name: 'text-embedding-3-small', version: '1' }
  }
}

resource search 'Microsoft.Search/searchServices@2026-03-01-preview' = {
  name: searchName
  location: searchLocation
  sku: { name: 'serverless' }
  identity: { type: 'SystemAssigned' }
  tags: tags
  properties: {
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: false
    authOptions: { aadOrApiKey: { aadAuthFailureMode: 'http401WithBearerChallenge' } }
    semanticSearch: 'free'
    knowledgeRetrieval: 'free'
  }
}

resource searchToModels 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: account
  name: guid(account.id, search.id, openAiUser)
  properties: {
    principalId: search.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: openAiUser
  }
}

resource projectToModels 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: account
  name: guid(account.id, project.id, openAiUser)
  properties: {
    principalId: project.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: openAiUser
  }
}

resource projectToSearch 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: search
  name: guid(search.id, project.id, searchReader)
  properties: {
    principalId: project.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: searchReader
  }
}

resource operatorToFoundry 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: account
  name: guid(account.id, operatorPrincipalId, 'developer')
  properties: {
    principalId: operatorPrincipalId
    principalType: 'User'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '64702f94-c441-49e6-a78b-ef80e0188fee')
  }
}

output environment object = {
  AZURE_SUBSCRIPTION_ID: subscription().subscriptionId
  AZURE_TENANT_ID: tenant().tenantId
  AZURE_RESOURCE_GROUP: resourceGroup().name
  AZURE_LOCATION: location
  AZURE_AI_ACCOUNT_NAME: account.name
  AZURE_AI_PROJECT_NAME: project.name
  AZURE_AI_PROJECT_ID: project.id
  AZURE_AI_PROJECT_ENDPOINT: project.properties.endpoints['AI Foundry API']
  FOUNDRY_PROJECT_ENDPOINT: project.properties.endpoints['AI Foundry API']
  FOUNDRY_OPENAI_ENDPOINT: account.properties.endpoints['OpenAI Language Model Instance API']
  AZURE_SEARCH_SERVICE_NAME: search.name
  AZURE_SEARCH_RESOURCE_ID: search.id
  AZURE_SEARCH_LOCATION: searchLocation
  SEARCH_ENDPOINT: 'https://${search.name}.search.windows.net'
  CHAT_DEPLOYMENT: chatModel.name
  AZURE_AI_MODEL_DEPLOYMENT_NAME: chatModel.name
  EMBEDDING_DEPLOYMENT: embeddingModel.name
  FABRIC_LOCATION: fabricLocation
  FABRIC_CAPACITY_NAME: fabricCapacityName
}
