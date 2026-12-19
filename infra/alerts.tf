resource "azurerm_monitor_action_group" "weather" {
  name                = "ag-weather-dev"
  resource_group_name = azurerm_resource_group.weather.name
  location            = azurerm_resource_group.weather.location
  short_name          = "ag-weather"

  email_receiver {
    name          = "email-anne_-EmailAction-"
    email_address = var.alert_email
  }
}

resource "azurerm_monitor_scheduled_query_rules_alert_v2" "run_failed" {
  name                 = "alert-weather-run-failed"
  display_name         = "alert-weather-run-failed"
  resource_group_name  = azurerm_resource_group.weather.name
  location             = azurerm_resource_group.weather.location
  scopes               = [azurerm_application_insights.weather.id]
  severity             = 1
  evaluation_frequency = "PT1H"
  window_duration      = "PT1H"

  criteria {
    query                   = <<-QUERY
      requests
      | where operation_Name == "weather_pipeline_timer"
      | where success == false
    QUERY
    time_aggregation_method = "Count"
    operator                = "GreaterThan"
    threshold               = 0
    failing_periods {
      minimum_failing_periods_to_trigger_alert = 1
      number_of_evaluation_periods             = 1
    }
  }

  action {
    action_groups = [azurerm_monitor_action_group.weather.id]
    email_subject = "Az Func Alert: alert-weather-run-failed"
  }
}

resource "azurerm_monitor_scheduled_query_rules_alert_v2" "no_run" {
  name                      = "alert-weather-no-run"
  display_name              = "alert-weather-no-run"
  resource_group_name       = azurerm_resource_group.weather.name
  location                  = azurerm_resource_group.weather.location
  scopes                    = [azurerm_application_insights.weather.id]
  severity                  = 0
  evaluation_frequency      = "PT1H"
  window_duration           = "PT1H"
  query_time_range_override = "P2D"

  criteria {
    query                   = <<-QUERY
      requests
      | where timestamp > ago(25h)
      | where operation_Name == "weather_pipeline_timer" and success == true
      | summarize runs = count()
      | where runs == 0
    QUERY
    time_aggregation_method = "Count"
    operator                = "GreaterThan"
    threshold               = 0
    failing_periods {
      minimum_failing_periods_to_trigger_alert = 1
      number_of_evaluation_periods             = 1
    }
  }

  action {
    action_groups = [azurerm_monitor_action_group.weather.id]
  }
}
