resource "azapi_resource" "mongo" {
  type                      = "Microsoft.DocumentDB/mongoClusters@2025-08-01-preview"
  name                      = local.names.mongo
  parent_id                 = azurerm_resource_group.main.id
  location                  = azurerm_resource_group.main.location
  schema_validation_enabled = false
  ignore_missing_property   = true
  tags                      = local.tags

  body = {
    properties = {
      administrator = {
        userName = "pocadmin"
        password = random_password.mongo_admin.result
      }
      authConfig = {
        allowedModes = ["MicrosoftEntraID", "NativeAuth"]
      }
      backup = {}
      compute = {
        tier = "M10"
      }
      createMode = "Default"
      dataApi = {
        mode = "Disabled"
      }
      highAvailability = {
        targetMode = "Disabled"
      }
      publicNetworkAccess = "Enabled"
      serverVersion       = "8.0"
      sharding = {
        shardCount = 1
      }
      storage = {
        sizeGb = 32
        type   = "PremiumSSD"
      }
    }
  }

  lifecycle {
    ignore_changes = [
      body["properties"]["authConfig"]["allowedModes"],
      output["properties"]["authConfig"]["allowedModes"],
      output["properties"]["backup"]["earliestRestoreTime"],
      output["properties"]["clusterStatus"],
      output["properties"]["connectionString"],
      output["properties"]["infrastructureVersion"],
      output["properties"]["provisioningState"],
      output["properties"]["replica"]["replicationState"],
      output["properties"]["replica"]["role"],
      tags,
    ]
  }
}

resource "azapi_resource" "mongo_firewall" {
  type      = "Microsoft.DocumentDB/mongoClusters/firewallRules@2025-04-01-preview"
  name      = "allowAzureAndSeedClient"
  parent_id = azapi_resource.mongo.id

  body = {
    properties = {
      startIpAddress = "0.0.0.0"
      endIpAddress   = "255.255.255.255"
    }
  }
}

resource "azapi_resource" "mongo_backend_user" {
  type                      = "Microsoft.DocumentDB/mongoClusters/users@2025-08-01-preview"
  name                      = azurerm_user_assigned_identity.backend.principal_id
  parent_id                 = azapi_resource.mongo.id
  schema_validation_enabled = false
  ignore_missing_property   = true

  body = {
    properties = {
      identityProvider = {
        type = "MicrosoftEntraID"
        properties = {
          principalType = "ServicePrincipal"
        }
      }
      roles = [{
        db   = "admin"
        role = "root"
      }]
    }
  }

  lifecycle {
    ignore_changes = [body]
  }
}

resource "azapi_resource" "mongo_deployer_user" {
  type                      = "Microsoft.DocumentDB/mongoClusters/users@2025-08-01-preview"
  name                      = local.deployer_object_id
  parent_id                 = azapi_resource.mongo.id
  schema_validation_enabled = false
  ignore_missing_property   = true

  body = {
    properties = {
      identityProvider = {
        type = "MicrosoftEntraID"
        properties = {
          principalType = var.deployer_principal_type
        }
      }
      roles = [{
        db   = "admin"
        role = "root"
      }]
    }
  }

  lifecycle {
    ignore_changes = [body]
  }
}

resource "azapi_resource" "redis" {
  type                      = "Microsoft.Cache/redisEnterprise@2024-09-01-preview"
  name                      = local.names.redis
  parent_id                 = azurerm_resource_group.main.id
  location                  = azurerm_resource_group.main.location
  schema_validation_enabled = false
  ignore_missing_property   = true
  tags                      = local.tags

  body = {
    properties = {
      highAvailability  = "Disabled"
      minimumTlsVersion = "1.2"
    }
    sku = {
      name = "Balanced_B0"
    }
  }
}

resource "azapi_resource" "redis_database" {
  type      = "Microsoft.Cache/redisEnterprise/databases@2024-09-01-preview"
  name      = "default"
  parent_id = azapi_resource.redis.id

  body = {
    properties = {
      accessKeysAuthentication = "Disabled"
      clientProtocol           = "Encrypted"
      clusteringPolicy         = "OSSCluster"
      evictionPolicy           = "VolatileLRU"
      port                     = 10000
    }
  }
}

resource "azapi_resource" "redis_backend_access" {
  type      = "Microsoft.Cache/redisEnterprise/databases/accessPolicyAssignments@2024-09-01-preview"
  name      = "backendaccess"
  parent_id = azapi_resource.redis_database.id

  body = {
    properties = {
      accessPolicyName = "default"
      user = {
        objectId = azurerm_user_assigned_identity.backend.principal_id
      }
    }
  }
}

resource "azapi_resource" "redis_deployer_access" {
  type      = "Microsoft.Cache/redisEnterprise/databases/accessPolicyAssignments@2024-09-01-preview"
  name      = "deployeraccess"
  parent_id = azapi_resource.redis_database.id

  body = {
    properties = {
      accessPolicyName = "default"
      user = {
        objectId = local.deployer_object_id
      }
    }
  }
}

data "azapi_resource" "redis" {
  type      = "Microsoft.Cache/redisEnterprise@2024-09-01-preview"
  name      = azapi_resource.redis.name
  parent_id = azurerm_resource_group.main.id

  depends_on = [azapi_resource.redis_database]
}