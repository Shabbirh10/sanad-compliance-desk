// Azure Container Apps deployment for Sanad.
//
// Prerequisites:
//   1. Azure Database for PostgreSQL Flexible Server with the `vector` extension.
//   2. Two images pushed to a registry (backend + frontend).
//   3. Build the frontend with --build-arg NEXT_PUBLIC_API_BASE_URL=<backend FQDN>.
//
// Deploy from the repository root:
//   az deployment group create \
//     --resource-group rg-sanad \
//     --template-file deploy/azure-container-apps.bicep \
//     --parameters backendImage=... frontendImage=... ...
//
// See README.md → Deployment → Azure for the full sequence.

targetScope = 'resourceGroup'

@description('Azure region for all resources.')
param location string = resourceGroup().location

@description('Short name prefix; must be globally unique for the registry.')
param prefix string = 'sanad'

@description('Fully qualified backend image, e.g. myregistry.azurecr.io/sanad-backend:1.0.0')
param backendImage string

@description('Fully qualified frontend image, e.g. myregistry.azurecr.io/sanad-frontend:1.0.0')
param frontendImage string

@description('Container registry login server.')
param registryServer string

@description('Container registry username.')
param registryUsername string

@secure()
@description('Container registry password or token.')
param registryPassword string

@secure()
@description('PostgreSQL DSN for the application, e.g. postgresql+psycopg://user:pass@host:5432/sanad?sslmode=require')
param databaseUrl string

@secure()
@description('LLM API key; leave empty to run the offline extractive fallback.')
param llmApiKey string = ''

@description('OpenAI-compatible provider: deepseek | openai | gemini | vllm.')
param llmProvider string = 'deepseek'

@description('OpenAI-compatible base URL.')
param llmBaseUrl string = 'https://api.deepseek.com/v1'

@description('Chat model name.')
param llmModel string = 'deepseek-chat'

@description('Browser origin allowed to call the API, e.g. https://frontend.example.com')
param corsOrigins string

@description('Public backend URL used by the pre-built frontend bundle.')
param frontendApiBaseUrl string

@description('Optional Langfuse keys. Leave empty to disable tracing.')
@secure()
param langfusePublicKey string = ''

@secure()
param langfuseSecretKey string = ''

param tags object = {
  project: 'sanad'
  workload: 'bilingual-compliance'
}

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-logs'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${prefix}-env'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

resource backend 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-backend'
  location: location
  tags: tags
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      registries: [
        {
          server: registryServer
          username: registryUsername
          passwordSecretRef: 'registry-password'
        }
      ]
      secrets: [
        { name: 'registry-password', value: registryPassword }
        { name: 'database-url', value: databaseUrl }
        { name: 'llm-api-key', value: llmApiKey }
        { name: 'langfuse-public', value: langfusePublicKey }
        { name: 'langfuse-secret', value: langfuseSecretKey }
      ]
    }
    template: {
      containers: [
        {
          name: 'backend'
          image: backendImage
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
          env: [
            { name: 'APP_ENV', value: 'production' }
            { name: 'DATA_DIR', value: '/data' }
            { name: 'DATABASE_URL', secretRef: 'database-url' }
            { name: 'CHECKPOINT_BACKEND', value: 'postgres' }
            { name: 'CHECKPOINT_DB_URL', secretRef: 'database-url' }
            { name: 'VECTOR_BACKEND', value: 'postgres' }
            { name: 'EMBEDDING_PROVIDER', value: 'auto' }
            { name: 'RERANKER_PROVIDER', value: 'auto' }
            { name: 'OCR_ENABLED', value: 'true' }
            { name: 'OCR_ENGINE', value: 'tesseract' }
            { name: 'LLM_PROVIDER', value: llmProvider }
            { name: 'LLM_BASE_URL', value: llmBaseUrl }
            { name: 'LLM_MODEL', value: llmModel }
            { name: 'LLM_API_KEY', secretRef: 'llm-api-key' }
            { name: 'CORS_ORIGINS', value: corsOrigins }
            { name: 'LANGFUSE_PUBLIC_KEY', secretRef: 'langfuse-public' }
            { name: 'LANGFUSE_SECRET_KEY', secretRef: 'langfuse-secret' }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: { path: '/health', port: 8000, scheme: 'HTTP' }
              initialDelaySeconds: 25
              periodSeconds: 30
              failureThreshold: 3
            }
            {
              type: 'Readiness'
              httpGet: { path: '/health', port: 8000, scheme: 'HTTP' }
              initialDelaySeconds: 10
              periodSeconds: 10
              failureThreshold: 3
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 3
      }
    }
  }
}

resource frontend 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-frontend'
  location: location
  tags: tags
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 3000
        transport: 'auto'
        allowInsecure: false
      }
      registries: [
        {
          server: registryServer
          username: registryUsername
          passwordSecretRef: 'registry-password'
        }
      ]
      secrets: [
        { name: 'registry-password', value: registryPassword }
      ]
    }
    template: {
      containers: [
        {
          name: 'frontend'
          image: frontendImage
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            { name: 'NODE_ENV', value: 'production' }
            { name: 'NEXT_PUBLIC_API_BASE_URL', value: frontendApiBaseUrl }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: { path: '/', port: 3000, scheme: 'HTTP' }
              initialDelaySeconds: 20
              periodSeconds: 30
              failureThreshold: 3
            }
            {
              type: 'Readiness'
              httpGet: { path: '/', port: 3000, scheme: 'HTTP' }
              initialDelaySeconds: 10
              periodSeconds: 10
              failureThreshold: 3
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 2
      }
    }
  }
}

output backendUrl string = 'https://${backend.properties.configuration.ingress.fqdn}'
output frontendUrl string = 'https://${frontend.properties.configuration.ingress.fqdn}'
