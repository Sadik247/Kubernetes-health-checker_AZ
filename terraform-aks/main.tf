# ---------------------------------------------------------------------------
# Short-lived AKS cluster that demonstrates NODE autoscaling (Cluster Autoscaler).
# kind on one VM cannot add machines, so this part of the project runs on AKS for
# about an hour and is then destroyed (terraform destroy). Free tier control plane.
# ---------------------------------------------------------------------------
terraform {
  required_version = ">= 1.6.0"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
  }
}

provider "azurerm" {
  features {}
  subscription_id = var.subscription_id != "" ? var.subscription_id : null
}

variable "subscription_id" {
  description = "Azure subscription ID (az account show --query id -o tsv)"
  type        = string
  default     = ""
}

variable "location" {
  type    = string
  default = "centralindia"
}

variable "node_size" {
  description = "2 vCPU / 8 GiB. 3 nodes = 6 vCPU, which fits next to the 4-vCPU lab VM in a 10-vCPU quota."
  type        = string
  default     = "Standard_B2as_v2"
}

variable "min_nodes" {
  type    = number
  default = 1
}

variable "max_nodes" {
  type    = number
  default = 3
}

locals {
  name = "k8s-hc-aks-demo"
  tags = { project = "k8s-health-checker", managedBy = "terraform", purpose = "node-autoscaling-demo" }
}

resource "azurerm_resource_group" "aks" {
  name     = "rg-${local.name}"
  location = var.location
  tags     = local.tags
}

resource "azurerm_kubernetes_cluster" "demo" {
  name                = local.name
  location            = azurerm_resource_group.aks.location
  resource_group_name = azurerm_resource_group.aks.name
  dns_prefix          = "k8shc-demo"
  sku_tier            = "Free"
  tags                = local.tags

  default_node_pool {
    name                        = "system"
    vm_size                     = var.node_size
    auto_scaling_enabled        = true
    min_count                   = var.min_nodes
    max_count                   = var.max_nodes
    node_count                  = var.min_nodes
    os_disk_size_gb             = 64
    temporary_name_for_rotation = "tmpsystem"
  }

  identity {
    type = "SystemAssigned"
  }

  network_profile {
    network_plugin      = "azure"
    network_plugin_mode = "overlay"
  }

  # Fast reactions for the demo (defaults are 10 min scale-down)
  auto_scaler_profile {
    scan_interval                    = "10s"
    scale_down_delay_after_add       = "2m"
    scale_down_unneeded              = "2m"
    scale_down_unready               = "2m"
    scale_down_utilization_threshold = "0.5"
  }

  lifecycle {
    ignore_changes = [default_node_pool[0].node_count] # owned by the autoscaler
  }
}

output "resource_group" {
  value = azurerm_resource_group.aks.name
}

output "cluster_name" {
  value = azurerm_kubernetes_cluster.demo.name
}

output "get_credentials" {
  value = "az aks get-credentials -g ${azurerm_resource_group.aks.name} -n ${azurerm_kubernetes_cluster.demo.name} --context aks-demo --overwrite-existing"
}
