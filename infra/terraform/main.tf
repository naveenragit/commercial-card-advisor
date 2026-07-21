terraform {
  required_version = ">= 1.1.7, < 2.0.0"

  required_providers {
    azapi = {
      source  = "Azure/azapi"
      version = "~> 2.10"
    }
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 3.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.0"
    }
  }
}

provider "azapi" {}

provider "azuread" {}

provider "azurerm" {
  features {
    cognitive_account {
      purge_soft_delete_on_destroy = true
    }
    resource_group {
      prevent_deletion_if_contains_resources = false
    }
  }

  storage_use_azuread = true
}

data "azurerm_client_config" "current" {}

resource "random_string" "token" {
  length  = 8
  upper   = false
  special = false
}

resource "random_password" "mongo_admin" {
  length           = 24
  special          = true
  override_special = "!#$^*()-_=+"
}

resource "random_password" "capability_signing_key" {
  length  = 48
  special = false
}

locals {
  token              = random_string.token.result
  deployer_object_id = coalesce(var.deployer_object_id, data.azurerm_client_config.current.object_id)
  tags = merge({
    "azd-env-name" = var.environment_name
    project        = "Commercial Card Advisor"
    environment    = var.environment_name
    workload       = "midmarket-credit-cards"
    purpose        = "ephemeral-poc"
  }, var.tags)
  names = {
    resource_group = "rg-cards-${var.environment_name}"
    identity       = "id-cards-${var.environment_name}-${local.token}"
    registry       = "crcards${local.token}"
    environment    = "cae-cards-${var.environment_name}-${local.token}"
    backend        = "ca-cards-${local.token}"
    frontend       = "cards-${local.token}"
    ai             = "aicards${local.token}"
    acs            = "acs-cards-${var.environment_name}-${local.token}"
    event_topic    = "eg-acs-cards-${local.token}"
    search         = "srch-cards-${local.token}"
    mongo          = "mongo-cards-${local.token}"
    redis          = "rediscards${local.token}"
  }
}