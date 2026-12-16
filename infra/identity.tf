resource "azurerm_user_assigned_identity" "github" {
  location            = azurerm_resource_group.weather.location
  name                = "id-weather-github-dev-gwc"
  resource_group_name = azurerm_resource_group.weather.name
}

resource "azurerm_user_assigned_identity" "function_app" {
  location            = azurerm_resource_group.weather.location
  name                = "id-weather-dev-gwc"
  resource_group_name = azurerm_resource_group.weather.name
}

resource "azurerm_role_assignment" "function_app_lake" {
  scope                = azurerm_storage_account.lake.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.function_app.principal_id
}

resource "azurerm_role_assignment" "github_rg" {
  scope                = azurerm_resource_group.weather.id
  role_definition_name = "Contributor"
  principal_id         = azurerm_user_assigned_identity.github.principal_id
}

resource "azurerm_federated_identity_credential" "github" {
  audience                  = ["api://AzureADTokenExchange"]
  issuer                    = "https://token.actions.githubusercontent.com"
  name                      = "github-weather-dev"
  subject                   = "repo:a-zwingmann@242947470/weather_project@1458865019:environment:dev"
  user_assigned_identity_id = azurerm_user_assigned_identity.github.id
}