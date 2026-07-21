resource "azapi_resource" "ai_services" {
  type                      = "Microsoft.CognitiveServices/accounts@2025-06-01"
  name                      = local.names.ai
  parent_id                 = azurerm_resource_group.main.id
  location                  = azurerm_resource_group.main.location
  schema_validation_enabled = false
  ignore_missing_property   = true
  tags                      = local.tags

  body = {
    kind = "AIServices"
    sku = {
      name = "S0"
    }
    identity = {
      type = "SystemAssigned"
    }
    properties = {
      allowProjectManagement        = false
      customSubDomainName           = local.names.ai
      disableLocalAuth              = true
      publicNetworkAccess           = "Enabled"
      restrictOutboundNetworkAccess = false
    }
  }

  response_export_values = [
    "properties.endpoint",
    "properties.endpoints",
  ]
}

resource "azurerm_cognitive_deployment" "chat" {
  name                 = "gpt-4o"
  cognitive_account_id = azapi_resource.ai_services.id

  model {
    format  = "OpenAI"
    name    = "gpt-4o"
    version = "2024-11-20"
  }

  sku {
    name     = "DataZoneStandard"
    capacity = var.chat_model_capacity
  }
}

resource "azurerm_cognitive_deployment" "embedding" {
  name                 = "text-embedding-3-large"
  cognitive_account_id = azapi_resource.ai_services.id

  model {
    format  = "OpenAI"
    name    = "text-embedding-3-large"
    version = "1"
  }

  sku {
    name     = "GlobalStandard"
    capacity = var.embedding_model_capacity
  }
}

resource "azurerm_role_assignment" "backend_ai_user" {
  scope                = azapi_resource.ai_services.id
  role_definition_name = "Cognitive Services User"
  principal_id         = azurerm_user_assigned_identity.backend.principal_id
}

resource "azurerm_role_assignment" "deployer_ai_user" {
  scope                = azapi_resource.ai_services.id
  role_definition_name = "Cognitive Services User"
  principal_id         = local.deployer_object_id
  principal_type       = var.deployer_principal_type
}

resource "azurerm_search_service" "products" {
  name                          = local.names.search
  resource_group_name           = azurerm_resource_group.main.name
  location                      = azurerm_resource_group.main.location
  sku                           = "basic"
  replica_count                 = 1
  partition_count               = 1
  public_network_access_enabled = true
  local_authentication_enabled  = false
  semantic_search_sku           = "free"
  tags                          = local.tags
}

resource "azurerm_role_assignment" "backend_search_reader" {
  scope                = azurerm_search_service.products.id
  role_definition_name = "Search Index Data Reader"
  principal_id         = azurerm_user_assigned_identity.backend.principal_id
}

resource "azurerm_role_assignment" "deployer_search_service_contributor" {
  scope                = azurerm_search_service.products.id
  role_definition_name = "Search Service Contributor"
  principal_id         = local.deployer_object_id
  principal_type       = var.deployer_principal_type
}

resource "azurerm_role_assignment" "deployer_search_data_contributor" {
  scope                = azurerm_search_service.products.id
  role_definition_name = "Search Index Data Contributor"
  principal_id         = local.deployer_object_id
  principal_type       = var.deployer_principal_type
}