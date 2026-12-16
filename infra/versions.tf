terraform {
  required_providers {
    azurerm = {
      source = "hashicorp/azurerm"
      version = "~> 5.0"
    }
  }

  backend "azurerm" {
    resource_group_name  = "rg-terraform-state"
    storage_account_name = "sttfstatedevgwca1"
    container_name       = "tfstate"
    key                  = "weather-dev.tfstate"
    use_azuread_auth     = true
  }
}