resource "azurerm_storage_account" "function_host" {
  name                     = "stweatherfuncdevgwc"
  resource_group_name      = azurerm_resource_group.weather.name
  location                 = azurerm_resource_group.weather.location
  account_tier             = "Standard"
  account_replication_type = "LRS"

  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
}

resource "azurerm_storage_container" "deployment" {
  name               = "stweatherfuncdevgwc"
  storage_account_id = azurerm_storage_account.function_host.id
}

data "azurerm_log_analytics_workspace" "default" {
  name                = "DefaultWorkspace-44fc271a-36f4-4d7c-83d1-86aacdee80b9-DEWC"
  resource_group_name = "DefaultResourceGroup-DEWC"
}

resource "azurerm_application_insights" "weather" {
  name                = "appi-weather-dev-gwc"
  resource_group_name = azurerm_resource_group.weather.name
  location            = azurerm_resource_group.weather.location
  application_type    = "web"
  workspace_id        = data.azurerm_log_analytics_workspace.default.id

  local_authentication_enabled = false
}

resource "azurerm_service_plan" "weather" {
  name                = "ASP-rgweatherdevgwc-b47b"
  resource_group_name = azurerm_resource_group.weather.name
  location            = azurerm_resource_group.weather.location
  os_type             = "Linux"
  sku_name            = "FC1"
}

resource "azurerm_function_app_flex_consumption" "weather" {
  name                = "func-weather-dev-gwc"
  resource_group_name = azurerm_resource_group.weather.name
  location            = azurerm_resource_group.weather.location
  service_plan_id     = azurerm_service_plan.weather.id

  runtime_name    = "python"
  runtime_version = "3.13"

  storage_container_type            = "blobContainer"
  storage_container_endpoint        = "${azurerm_storage_account.function_host.primary_blob_endpoint}${azurerm_storage_container.deployment.name}"
  storage_authentication_type       = "UserAssignedIdentity"
  storage_user_assigned_identity_id = azurerm_user_assigned_identity.function_app.id

  https_only                                     = true
  webdeploy_publish_basic_authentication_enabled = false

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.function_app.id]
  }

  app_settings = {
    AZURE_CLIENT_ID                           = azurerm_user_assigned_identity.function_app.client_id
    APPLICATIONINSIGHTS_AUTHENTICATION_STRING = "ClientId=${azurerm_user_assigned_identity.function_app.client_id};Authorization=AAD"

    AzureWebJobsStorage__credential      = "managedidentity"
    AzureWebJobsStorage__clientId        = azurerm_user_assigned_identity.function_app.client_id
    AzureWebJobsStorage__blobServiceUri  = "https://${azurerm_storage_account.function_host.name}.blob.core.windows.net"
    AzureWebJobsStorage__queueServiceUri = "https://${azurerm_storage_account.function_host.name}.queue.core.windows.net"
    AzureWebJobsStorage__tableServiceUri = "https://${azurerm_storage_account.function_host.name}.table.core.windows.net"

    RAW_URL    = "abfss://raw@${azurerm_storage_account.lake.name}.dfs.core.windows.net"
    STAGE_URL  = "abfss://stage@${azurerm_storage_account.lake.name}.dfs.core.windows.net"
    TARGET_URL = "abfss://target@${azurerm_storage_account.lake.name}.dfs.core.windows.net"
  }

  site_config {
    application_insights_connection_string = azurerm_application_insights.weather.connection_string

    cors {
      allowed_origins = ["https://portal.azure.com"]
    }
  }

  tags = {
    "hidden-link: /app-insights-resource-id" = "/subscriptions/44fc271a-36f4-4d7c-83d1-86aacdee80b9/resourceGroups/rg-weather-dev-gwc/providers/microsoft.insights/components/appi-weather-dev-gwc"
  }
}

resource "azurerm_role_assignment" "function_app_host_contributor" {
  scope                = azurerm_storage_container.deployment.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.function_app.principal_id
}

resource "azurerm_role_assignment" "function_app_host_owner" {
  scope                = azurerm_storage_account.function_host.id
  role_definition_name = "Storage Blob Data Owner"
  principal_id         = azurerm_user_assigned_identity.function_app.principal_id
}

resource "azurerm_role_assignment" "function_app_monitoring" {
  scope                = azurerm_application_insights.weather.id
  role_definition_name = "Monitoring Metrics Publisher"
  principal_id         = azurerm_user_assigned_identity.function_app.principal_id
}