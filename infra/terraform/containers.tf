locals {
  backend_url      = "https://${local.names.backend}.${azurerm_container_app_environment.main.default_domain}"
  frontend_url     = "https://${local.names.frontend}.${azurerm_container_app_environment.main.default_domain}"
  mongo_connection = "mongodb+srv://${azapi_resource.mongo.name}.mongocluster.cosmos.azure.com/?tls=true&authMechanism=MONGODB-OIDC&retrywrites=false&maxIdleTimeMS=120000"
  openai_endpoint  = azapi_resource.ai_services.output.properties.endpoints["OpenAI Language Model Instance API"]
  speech_endpoint  = azapi_resource.ai_services.output.properties.endpoint
  acs_endpoint     = "https://${azapi_resource.acs.output.properties.hostName}"
}

resource "azurerm_container_app" "backend" {
  name                         = local.names.backend
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"
  tags = merge(local.tags, {
    "azd-service-name" = "rtaudio-server"
  })

  identity {
    type         = "SystemAssigned, UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.backend.id]
  }

  registry {
    server   = azurerm_container_registry.main.login_server
    identity = azurerm_user_assigned_identity.backend.id
  }

  ingress {
    external_enabled = true
    target_port      = 8000

    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  secret {
    name  = "cards-signing-key"
    value = random_password.capability_signing_key.result
  }

  template {
    min_replicas = 1
    max_replicas = 1

    container {
      name   = "main"
      image  = "mcr.microsoft.com/azuredocs/containerapps-helloworld:latest"
      cpu    = 1.0
      memory = "2Gi"

      liveness_probe {
        path                    = "/api/v1/health"
        port                    = 8000
        transport               = "HTTP"
        initial_delay           = 15
        interval_seconds        = 30
        timeout                 = 5
        failure_count_threshold = 3
      }

      env {
        name  = "PORT"
        value = "8000"
      }
      env {
        name  = "PYTHONUNBUFFERED"
        value = "1"
      }
      env {
        name  = "AZURE_CLIENT_ID"
        value = azurerm_user_assigned_identity.backend.client_id
      }
      env {
        name  = "AZURE_TENANT_ID"
        value = data.azurerm_client_config.current.tenant_id
      }
      env {
        name  = "BASE_URL"
        value = local.backend_url
      }
      env {
        name  = "ALLOWED_ORIGINS"
        value = local.frontend_url
      }
      env {
        name  = "AGENT_SCENARIO"
        value = "midmarket_credit_cards"
      }
      env {
        name  = "MIDMARKET_CARDS_REGISTERED"
        value = "true"
      }
      env {
        name  = "MIDMARKET_CARDS_EXPOSED"
        value = "true"
      }
      env {
        name  = "MIDMARKET_CARDS_PHONE_POC"
        value = "true"
      }
      env {
        name        = "MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY"
        secret_name = "cards-signing-key"
      }
      env {
        name  = "MIDMARKET_CARDS_SEARCH_ENDPOINT"
        value = "https://${azurerm_search_service.products.name}.search.windows.net"
      }
      env {
        name  = "MIDMARKET_CARDS_SEARCH_INDEX"
        value = "midmarket-card-products-v2"
      }
      env {
        name  = "MIDMARKET_CARDS_EMBEDDING_DEPLOYMENT"
        value = azurerm_cognitive_deployment.embedding.name
      }
      env {
        name  = "MIDMARKET_CARDS_ACCOUNT_COLLECTION"
        value = "midmarket_card_accounts"
      }
      env {
        name  = "MIDMARKET_CARDS_REFERRAL_COLLECTION"
        value = "midmarket_card_referrals"
      }
      env {
        name  = "AZURE_COSMOS_CONNECTION_STRING"
        value = local.mongo_connection
      }
      env {
        name  = "AZURE_COSMOS_DATABASE_NAME"
        value = "audioagentdb"
      }
      env {
        name  = "AZURE_COSMOS_COLLECTION_NAME"
        value = "audioagentcollection"
      }
      env {
        name  = "REDIS_HOST"
        value = data.azapi_resource.redis.output.properties.hostName
      }
      env {
        name  = "REDIS_PORT"
        value = "10000"
      }
      env {
        name  = "REDIS_USER_NAME"
        value = azurerm_user_assigned_identity.backend.principal_id
      }
      env {
        name  = "REDIS_USE_CLUSTER"
        value = "true"
      }
      env {
        name  = "AZURE_OPENAI_ENDPOINT"
        value = local.openai_endpoint
      }
      env {
        name  = "AZURE_OPENAI_CHAT_DEPLOYMENT_ID"
        value = azurerm_cognitive_deployment.chat.name
      }
      env {
        name  = "AZURE_VOICELIVE_ENDPOINT"
        value = local.speech_endpoint
      }
      env {
        name  = "AZURE_VOICELIVE_MODEL"
        value = "gpt-realtime-1.5"
      }
      env {
        name  = "USE_DEFAULT_CREDENTIAL"
        value = "true"
      }
      env {
        name  = "VOICELIVE_WARMUP_ENABLED"
        value = "false"
      }
      env {
        name  = "AZURE_SPEECH_ENDPOINT"
        value = local.speech_endpoint
      }
      env {
        name  = "AZURE_SPEECH_RESOURCE_ID"
        value = azapi_resource.ai_services.id
      }
      env {
        name  = "AZURE_SPEECH_REGION"
        value = azurerm_resource_group.main.location
      }
      env {
        name  = "DEFAULT_TTS_VOICE"
        value = "en-US-AlloyTurboMultilingualNeural"
      }
      env {
        name  = "RECOGNIZED_LANGUAGE"
        value = "en-US"
      }
      env {
        name  = "ACS_ENDPOINT"
        value = local.acs_endpoint
      }
      env {
        name  = "ACS_AUTH_MODE"
        value = "entra"
      }
      env {
        name  = "ACS_AUDIENCE"
        value = azapi_resource.acs.output.properties.immutableResourceId
      }
      env {
        name  = "ACS_SOURCE_PHONE_NUMBER"
        value = var.acs_source_phone_number
      }
      env {
        name  = "ACS_STREAMING_MODE"
        value = "voice_live"
      }
      env {
        name  = "ENABLE_ACS_CALL_RECORDING"
        value = "false"
      }
      env {
        name  = "MCP_ENABLED_SERVERS"
        value = ""
      }
      env {
        name  = "POOL_SIZE_TTS"
        value = "1"
      }
      env {
        name  = "POOL_SIZE_STT"
        value = "1"
      }
      env {
        name  = "WARM_POOL_TTS_SIZE"
        value = "1"
      }
      env {
        name  = "WARM_POOL_STT_SIZE"
        value = "1"
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }

  depends_on = [
    azapi_resource.mongo_backend_user,
    azapi_resource.redis_backend_access,
    azurerm_role_assignment.backend_acr_pull,
    azurerm_role_assignment.backend_acs_owner,
    azurerm_role_assignment.backend_ai_user,
    azurerm_role_assignment.backend_search_reader,
  ]
}

resource "azurerm_container_app" "frontend" {
  name                         = local.names.frontend
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"
  tags = merge(local.tags, {
    "azd-service-name" = "midmarket-cards"
  })

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.backend.id]
  }

  registry {
    server   = azurerm_container_registry.main.login_server
    identity = azurerm_user_assigned_identity.backend.id
  }

  secret {
    name  = "cards-signing-key"
    value = random_password.capability_signing_key.result
  }

  ingress {
    external_enabled = true
    target_port      = 8080

    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  template {
    min_replicas = 1
    max_replicas = 1

    container {
      name   = "main"
      image  = "mcr.microsoft.com/azuredocs/containerapps-helloworld:latest"
      cpu    = 0.25
      memory = "0.5Gi"

      liveness_probe {
        path      = "/healthz"
        port      = 8080
        transport = "HTTP"
      }

      readiness_probe {
        path      = "/readyz"
        port      = 8080
        transport = "HTTP"
      }

      env {
        name  = "BACKEND_ORIGIN"
        value = local.backend_url
      }
      env {
        name  = "FRONTEND_ORIGIN"
        value = local.frontend_url
      }
      env {
        name        = "MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY"
        secret_name = "cards-signing-key"
      }
      env {
        name  = "PORT"
        value = "8080"
      }
      env {
        name  = "MIDMARKET_CARDS_POC_IDENTITY_ENABLED"
        value = "true"
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }

}