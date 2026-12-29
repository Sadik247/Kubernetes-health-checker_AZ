variable "subscription_id" {
  description = "Azure subscription ID (az account show --query id -o tsv). Leave empty to use ARM_SUBSCRIPTION_ID."
  type        = string
  default     = ""
}

variable "location" {
  description = "Azure region for the lab VM"
  type        = string
  default     = "centralindia"
}

variable "owner" {
  description = "Tag value identifying who owns these resources"
  type        = string
  default     = "sadik"
}

variable "vm_size" {
  description = <<-EOT
    VM size. Standard_B4as_v2 = 4 vCPU / 16 GiB (AMD, burstable): enough for a 3-node kind
    cluster + Prometheus stack + GratitudeApp. If your subscription has no quota for it, try
    Standard_B4ms (4 vCPU / 16 GiB) or Standard_D4as_v5 (4 vCPU / 16 GiB).
  EOT
  type        = string
  default     = "Standard_B4as_v2"
}

variable "admin_username" {
  description = "Linux admin user on the VM"
  type        = string
  default     = "azureuser"
}

variable "os_disk_gb" {
  description = "OS disk size (StandardSSD_LRS)"
  type        = number
  default     = 64
}

variable "vnet_cidr" {
  description = "Address space for the lab VNet (one subnet is carved from it)"
  type        = string
  default     = "10.50.0.0/16"
}

variable "allowed_cidr" {
  description = "CIDR allowed to reach SSH / web ports. Leave empty to auto-detect your current public IP (/32)."
  type        = string
  default     = ""
}

variable "auto_shutdown_time" {
  description = "Daily auto-shutdown (deallocate) time, HHMM in India Standard Time. Empty string disables it."
  type        = string
  default     = "2300"
}

variable "budget_email" {
  description = "If set, creates a monthly subscription budget that emails this address at 80% and 100%"
  type        = string
  default     = ""
}

variable "budget_limit" {
  description = "Monthly budget amount in the subscription's billing currency"
  type        = number
  default     = 20
}
