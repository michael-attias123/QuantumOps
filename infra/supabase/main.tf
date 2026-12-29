# The state database: one Supabase project on the free plan (P5, ARCHITECTURE §11).
# Token: SUPABASE_ACCESS_TOKEN from the shared Vault, set by infra/scripts/tofu.sh.

variable "state_passphrase" {
  description = "Passphrase that encrypts OpenTofu state and plans (shared with infra/oci)."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.state_passphrase) >= 16
    error_message = "state_passphrase must be at least 16 characters."
  }
}

variable "organization_id" {
  description = "Slug of the Supabase organization, from its dashboard URL (/org/<slug>). It must be on the Free plan."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9-]+$", var.organization_id))
    error_message = "organization_id is the slug after /org/ in the dashboard URL."
  }
}

variable "region" {
  description = "Where the data lives. It can't be changed later: another region means a new, empty project."
  type        = string
  default     = "eu-central-1"

  validation {
    condition     = startswith(var.region, "eu-")
    error_message = "Pick a European region: they are the closest ones Supabase offers to the cluster in Jerusalem."
  }
}

provider "supabase" {}

# The `postgres` admin password. It exists only in the encrypted state until Vault takes the admin login over.
resource "random_password" "database" {
  length  = 40
  special = false # it goes into connection URLs
}

# `nano` is the Free plan's size. Paid plans can't create it, so this fails instead of costing money.
resource "supabase_project" "this" {
  name              = "quantumops"
  organization_id   = var.organization_id
  region            = var.region
  instance_size     = "nano"
  database_password = random_password.database.result

  lifecycle {
    prevent_destroy = true
  }
}

resource "supabase_settings" "this" {
  project_ref     = supabase_project.this.id
  ssl_enforcement = true

  # The Data API must never serve the `qops` schema. Only Postgres logins from Vault reach the state tables.
  api = jsonencode({
    db_schema            = "public"
    db_extra_search_path = "public"
    max_rows             = 1
  })
}

output "project_ref" {
  description = "The project's ID: part of the pooler username (<role>.<project_ref>) and of the storage URL."
  value       = supabase_project.this.id
}

output "s3_endpoint" {
  description = "S3 endpoint of the project's storage."
  value       = "https://${supabase_project.this.id}.storage.supabase.co/storage/v1/s3"
}
