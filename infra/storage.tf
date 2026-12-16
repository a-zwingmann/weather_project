resource "azurerm_storage_account" "lake" {
  name                     = "stweatherdevgwc"
  resource_group_name      = azurerm_resource_group.weather.name
  location                 = azurerm_resource_group.weather.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  is_hns_enabled           = true

  allow_nested_items_to_be_public = false

  blob_properties {
    delete_retention_policy {
      days = 7
    }
    container_delete_retention_policy {
      days = 7
    }
  }
}

resource "azurerm_storage_container" "layer" {
  for_each           = toset(["raw", "stage", "target"])
  name               = each.key
  storage_account_id = azurerm_storage_account.lake.id
}