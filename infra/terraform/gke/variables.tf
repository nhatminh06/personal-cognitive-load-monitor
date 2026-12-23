variable "project_id" {
  description = "GCP project ID."
  type        = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id)) && !startswith(var.project_id, "your-")
    error_message = "project_id must be an explicit non-placeholder GCP project ID."
  }
}

variable "region" {
  description = "GCP region for regional resources and the default regional GKE cluster."
  type        = string
  default     = "us-central1"
  validation {
    condition     = var.region == "us-central1"
    error_message = "M10 is scoped only to the owner-reviewed us-central1 planning region."
  }
}

variable "cluster_topology" {
  description = "Keep the existing regional cluster by default; zonal is a separate course-only profile."
  type        = string
  default     = "regional"
  validation {
    condition     = contains(["regional", "zonal"], var.cluster_topology)
    error_message = "cluster_topology must be regional or zonal."
  }
}

variable "cluster_zone" {
  description = "Location used only by the zonal course profile."
  type        = string
  default     = "us-central1-a"
  validation {
    condition     = var.cluster_zone == "us-central1-a"
    error_message = "The course zonal profile is limited to us-central1-a."
  }
}

variable "cluster_name" {
  description = "Name of the GKE cluster."
  type        = string
  default     = "cognitive-load-gke"
}

variable "node_locations" {
  description = "Two zones used by the regional node pool; keep this bounded for the demo."
  type        = list(string)
  default     = ["us-central1-a", "us-central1-b"]
  validation {
    condition = length(var.node_locations) == 2 && length(distinct(var.node_locations)) == 2 && alltrue([
      for zone in var.node_locations : can(regex("^us-central1-[a-z]$", zone))
    ])
    error_message = "Provide exactly two distinct zones in the selected region."
  }
}

variable "nodes_per_zone" {
  description = "Fixed nodes in each node location."
  type        = number
  default     = 1
  validation {
    condition     = var.nodes_per_zone >= 1 && floor(var.nodes_per_zone) == var.nodes_per_zone
    error_message = "nodes_per_zone must be a positive whole number."
  }
}

variable "machine_type" {
  description = "GKE node machine type."
  type        = string
  default     = "e2-standard-4"
  validation {
    condition     = var.machine_type == "e2-standard-4"
    error_message = "The reviewed deployment permits only e2-standard-4 nodes."
  }
}

variable "nodes_ipv4_cidr" {
  type        = string
  description = "Primary node subnet CIDR."
  default     = "10.10.0.0/20"
}

variable "pods_ipv4_cidr" {
  type        = string
  description = "Secondary pod CIDR."
  default     = "10.20.0.0/16"
}

variable "services_ipv4_cidr" {
  type        = string
  description = "Secondary service CIDR."
  default     = "10.30.0.0/20"
}

variable "control_plane_ipv4_cidr" {
  type        = string
  description = "Private GKE control-plane CIDR."
  default     = "172.16.0.0/28"
}

variable "model_retention_seconds" {
  type        = number
  description = "Minimum retention for MLflow artifacts and approved model evidence."
  default     = 2592000
}

variable "noncurrent_version_retention_days" {
  type        = number
  description = "Days to retain noncurrent object versions after retention permits deletion."
  default     = 45
}

variable "billing_account_id" {
  type        = string
  description = "Owner-approved billing account for mandatory pre-deployment budget alerts."
  sensitive   = true
}

variable "project_number" {
  type        = string
  description = "Numeric GCP project number used to scope the optional budget."
  validation {
    condition     = can(regex("^[0-9]+$", var.project_number))
    error_message = "project_number must be numeric so the mandatory budget is project-scoped."
  }
}

variable "monthly_budget_usd" {
  type        = number
  description = "Demo budget alert amount; alerts do not cap spend."
  default     = 15
}

variable "budget_notification_channel_ids" {
  type        = list(string)
  description = "Owner-approved Cloud Monitoring email notification channel resource names for budget alerts."

  validation {
    condition = length(var.budget_notification_channel_ids) > 0 && length(var.budget_notification_channel_ids) <= 5 && alltrue([
      for channel in var.budget_notification_channel_ids :
      can(regex("^projects/([0-9]+|[a-z][a-z0-9-]{4,28}[a-z0-9])/notificationChannels/[0-9]+$", channel))
    ])
    error_message = "Provide at least one full Monitoring email notification channel resource name; do not put email addresses in Terraform."
  }
}

variable "github_repository" {
  description = "GitHub repo allowed to assume the deployer identity, as \"owner/repo\" (e.g. \"nhatminh06/personal-cognitive-load-monitor\")."
  type        = string
}

variable "master_authorized_networks" {
  description = "Fixed external operator/VPN IPv4 /32 addresses allowed to reach the public GKE control-plane endpoint. In-cluster deployment uses the internal endpoint."
  type = list(object({
    cidr_block   = string
    display_name = string
  }))

  validation {
    condition = length(var.master_authorized_networks) > 0 && alltrue([
      for network in var.master_authorized_networks :
      can(cidrnetmask(network.cidr_block)) && can(regex("^[0-9.]+/32$", network.cidr_block))
    ])
    error_message = "Provide only fixed IPv4 /32 control-plane CIDRs; unrestricted or dynamic ranges are forbidden."
  }
}

