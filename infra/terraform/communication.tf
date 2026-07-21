resource "azapi_resource" "acs" {
  type                      = "Microsoft.Communication/communicationServices@2025-05-01-preview"
  name                      = local.names.acs
  parent_id                 = azurerm_resource_group.main.id
  location                  = "global"
  schema_validation_enabled = false
  ignore_missing_property   = true
  tags                      = local.tags

  identity {
    type = "SystemAssigned"
  }

  body = {
    properties = {
      dataLocation        = var.acs_data_location
      disableLocalAuth    = true
      publicNetworkAccess = "Enabled"
    }
  }

  response_export_values = [
    "identity.principalId",
    "properties.hostName",
    "properties.immutableResourceId",
  ]

  lifecycle {
    ignore_changes = [identity, tags]
  }
}

resource "azurerm_role_assignment" "backend_acs_owner" {
  scope                = azapi_resource.acs.id
  role_definition_name = "Communication and Email Service Owner"
  principal_id         = azurerm_user_assigned_identity.backend.principal_id
}

resource "azurerm_role_assignment" "deployer_acs_owner" {
  scope                = azapi_resource.acs.id
  role_definition_name = "Communication and Email Service Owner"
  principal_id         = local.deployer_object_id
  principal_type       = var.deployer_principal_type
}

resource "azurerm_eventgrid_system_topic" "acs" {
  name                = local.names.event_topic
  resource_group_name = azurerm_resource_group.main.name
  location            = "global"
  source_resource_id  = azapi_resource.acs.id
  topic_type          = "Microsoft.Communication.CommunicationServices"
  tags                = local.tags
}