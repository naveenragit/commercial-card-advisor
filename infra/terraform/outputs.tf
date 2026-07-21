output "AZURE_RESOURCE_GROUP" {
  value = azurerm_resource_group.main.name
}

output "AZURE_LOCATION" {
  value = azurerm_resource_group.main.location
}

output "MIDMARKET_CARDS_REGISTERED" {
  value = true
}

output "MIDMARKET_CARDS_EXPOSED" {
  value = true
}

output "AZURE_CONTAINER_REGISTRY_ENDPOINT" {
  value = azurerm_container_registry.main.login_server
}

output "BACKEND_CONTAINER_APP_NAME" {
  value = azurerm_container_app.backend.name
}

output "BACKEND_CONTAINER_APP_URL" {
  value = local.backend_url
}

output "FRONTEND_CONTAINER_APP_NAME" {
  value = azurerm_container_app.frontend.name
}

output "FRONTEND_CONTAINER_APP_URL" {
  value = local.frontend_url
}

output "AZURE_OPENAI_ENDPOINT" {
  value = local.openai_endpoint
}

output "AZURE_VOICELIVE_ENDPOINT" {
  value = local.speech_endpoint
}

output "AZURE_VOICELIVE_MODEL" {
  value = "gpt-realtime-1.5"
}

output "ACS_ENDPOINT" {
  value = local.acs_endpoint
}

output "ACS_RESOURCE_ID" {
  value = azapi_resource.acs.id
}

output "ACS_EVENTGRID_SYSTEM_TOPIC" {
  value = azurerm_eventgrid_system_topic.acs.name
}

output "ACS_SOURCE_PHONE_NUMBER" {
  value = var.acs_source_phone_number
}

output "AZURE_COSMOS_CONNECTION_STRING" {
  value     = local.mongo_connection
  sensitive = true
}

output "AZURE_COSMOS_DATABASE_NAME" {
  value = "audioagentdb"
}

output "MIDMARKET_CARDS_SEARCH_ENDPOINT" {
  value = "https://${azurerm_search_service.products.name}.search.windows.net"
}

output "MIDMARKET_CARDS_SEARCH_INDEX" {
  value = "midmarket-card-products-v2"
}

output "MIDMARKET_CARDS_EMBEDDING_DEPLOYMENT" {
  value = azurerm_cognitive_deployment.embedding.name
}

output "BACKEND_UAI_CLIENT_ID" {
  value = azurerm_user_assigned_identity.backend.client_id
}

output "BACKEND_UAI_PRINCIPAL_ID" {
  value = azurerm_user_assigned_identity.backend.principal_id
}

output "REDIS_HOSTNAME" {
  value = data.azapi_resource.redis.output.properties.hostName
}

output "REDIS_PORT" {
  value = 10000
}