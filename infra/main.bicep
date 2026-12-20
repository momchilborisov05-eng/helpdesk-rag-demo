// The help desk demo on Azure Container Apps: an identity, a Key Vault for the Claude key, and one small app.
// It joins a Container Apps environment that already exists. After this resource group is deleted, Azure keeps the vault
// with the key for 7 more days: revoke the key in Claude Console and run az keyvault purge.

@description('Container image with a fixed tag, e.g. ghcr.io/<owner>/<repository>:<commit>')
param image string

@description('Resource id of the existing Container Apps environment.')
param environmentId string

@description('Object id of the person deploying, allowed to set the key.')
param deployerObjectId string

@description('false on the first run: creates the vault, so the key can be added before the app starts.')
param deployApp bool = true

param location string = resourceGroup().location
param appName string = 'helpdesk-demo'

@description('Daily spending limit in USD, counted by the app. The limit in Claude Console is the hard stop.')
param dailyBudgetUsd string = '1.50'

@description('Questions per visitor and day.')
param perDay int = 20

// Built-in role ids.
var keyVaultSecretsUser = '4633458b-17de-408a-b874-0445c86b69e6'
var keyVaultSecretsOfficer = 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-${appName}'
  location: location
}

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: 'kv-helpdesk-${take(uniqueString(resourceGroup().id), 8)}'
  location: location
  properties: {
    tenantId: tenant().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
  }
}

resource appCanReadTheKey 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: vault
  name: guid(vault.id, identity.id, keyVaultSecretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', keyVaultSecretsUser)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource deployerCanSetTheKey 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: vault
  name: guid(vault.id, deployerObjectId, keyVaultSecretsOfficer)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', keyVaultSecretsOfficer)
    principalId: deployerObjectId
    principalType: 'User'
  }
}

resource app 'Microsoft.App/containerApps@2024-03-01' = if (deployApp) {
  name: 'ca-${appName}'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  dependsOn: [ appCanReadTheKey ]
  properties: {
    managedEnvironmentId: environmentId
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      secrets: [
        {
          name: 'anthropic-api-key'
          keyVaultUrl: '${vault.properties.vaultUri}secrets/anthropic-api-key'
          identity: identity.id
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'web'
          image: image
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'ANTHROPIC_API_KEY', secretRef: 'anthropic-api-key' }
            { name: 'HELPDESK_DAILY_BUDGET_USD', value: dailyBudgetUsd }
            { name: 'HELPDESK_PER_DAY', value: string(perDay) }
            { name: 'TRUSTED_PROXY_HOPS', value: '1' }
          ]
          probes: [
            {
              type: 'Startup'
              httpGet: { path: '/healthz', port: 8000 }
              periodSeconds: 3
              failureThreshold: 30
            }
            {
              type: 'Liveness'
              httpGet: { path: '/healthz', port: 8000 }
              periodSeconds: 30
            }
          ]
        }
      ]
      // Always one copy: no cold start for a client who opens the link, and one counter for the daily limit.
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

output appUrl string = deployApp ? 'https://${app!.properties.configuration.ingress.fqdn}' : ''
output keyVaultName string = vault.name
