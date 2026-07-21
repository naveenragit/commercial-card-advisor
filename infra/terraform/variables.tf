variable "environment_name" {
  description = "Azure Developer CLI environment name."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9-]{1,24}$", var.environment_name))
    error_message = "environment_name must contain 1-24 lowercase letters, numbers, or hyphens."
  }
}

variable "location" {
  description = "Azure region for the commercial-card resources and managed Voice Live model."
  type        = string

  validation {
    condition = contains([
      "eastus2",
      "southeastasia",
      "swedencentral",
      "westus2",
    ], lower(var.location))
    error_message = "location must support the managed gpt-realtime-1.5 Voice Live model: eastus2, southeastasia, swedencentral, or westus2."
  }
}

variable "acs_data_location" {
  description = "Azure Communication Services data residency location."
  type        = string
  default     = "United States"
}

variable "acs_source_phone_number" {
  description = "Existing ACS number in E.164 format; may be empty until postdeploy."
  type        = string
  default     = ""

  validation {
    condition     = var.acs_source_phone_number == "" || can(regex("^\\+[1-9][0-9]{9,14}$", var.acs_source_phone_number))
    error_message = "acs_source_phone_number must be empty or a valid E.164 number."
  }
}

variable "deployer_object_id" {
  description = "Optional object ID for the principal that provisions and seeds the application."
  type        = string
  default     = null
}

variable "deployer_principal_type" {
  description = "Azure principal type used for deployer role assignments."
  type        = string
  default     = "User"

  validation {
    condition     = contains(["User", "ServicePrincipal"], var.deployer_principal_type)
    error_message = "deployer_principal_type must be User or ServicePrincipal."
  }
}

variable "tags" {
  description = "Additional tags merged into Commercial Card Advisor resources."
  type        = map(string)
  default     = {}
}

variable "chat_model_capacity" {
  description = "Capacity for the gpt-4o deployment."
  type        = number
  default     = 10
}

variable "embedding_model_capacity" {
  description = "Capacity for the text-embedding-3-large deployment."
  type        = number
  default     = 10
}