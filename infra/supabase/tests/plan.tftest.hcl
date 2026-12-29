# Offline checks with a mocked provider (runs in CI, no token needed).

mock_provider "supabase" {
  mock_resource "supabase_project" {
    defaults = {
      id = "abcdefghijklmnopqrst"
    }
  }
}

variables {
  state_passphrase = "test-passphrase-not-secret"
  organization_id  = "test-org"
}

run "stays_on_the_free_size" {
  command = plan

  assert {
    condition     = supabase_project.this.instance_size == "nano"
    error_message = "Only `nano` is free."
  }
}

run "one_project_in_europe" {
  command = plan

  assert {
    condition     = supabase_project.this.name == "quantumops" && supabase_project.this.region == "eu-central-1"
    error_message = "The project is `quantumops` in Frankfurt. Changing the region would replace it, with its data."
  }
  assert {
    condition     = random_password.database.length >= 32
    error_message = "The admin password must be long and generated."
  }
}

run "data_api_does_not_serve_the_state" {
  command = plan

  assert {
    condition     = !strcontains(supabase_settings.this.api, "qops") && supabase_settings.this.ssl_enforcement
    error_message = "The Data API must not expose the qops schema, and connections must use TLS."
  }
}

run "rejects_a_region_outside_europe" {
  command = plan
  variables {
    region = "us-east-1"
  }
  expect_failures = [var.region]
}
