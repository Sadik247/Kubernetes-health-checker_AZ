output "resource_group" {
  value = azurerm_resource_group.lab.name
}

output "vm_name" {
  value = azurerm_linux_virtual_machine.vm.name
}

output "admin_username" {
  value = var.admin_username
}

output "public_ip" {
  value = azurerm_public_ip.vm.ip_address
}

output "allowed_cidr" {
  value = local.allowed_cidr
}

output "ssh_command" {
  value = "ssh -i terraform/${local.name}.pem ${var.admin_username}@${azurerm_public_ip.vm.ip_address}"
}

output "urls" {
  value = {
    gratitude_app = "http://${azurerm_public_ip.vm.ip_address}"
    grafana       = "http://${azurerm_public_ip.vm.ip_address}:30300"
    prometheus    = "http://${azurerm_public_ip.vm.ip_address}:30090"
    alertmanager  = "http://${azurerm_public_ip.vm.ip_address}:30093"
  }
}
