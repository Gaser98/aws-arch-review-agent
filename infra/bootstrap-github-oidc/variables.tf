variable "aws_region" {
  description = "Region for the Terraform state bucket."
  type        = string
  default     = "us-east-1"
}

variable "github_owner" {
  description = "GitHub account that owns the repositories allowed to assume the CI role."
  type        = string
  default     = "Gaser98"
}

variable "github_repositories" {
  description = <<-EOT
    Repositories (names only, without owner) whose GitHub Actions workflows may assume the CI role.
    telecom-ops-copilot and eks-gitops-platform use this role for their CI/CD workflows.
  EOT
  type        = list(string)
  default     = ["aws-arch-review-agent", "telecom-ops-copilot", "eks-gitops-platform"]
}

variable "role_name" {
  description = "Name of the IAM role assumed by GitHub Actions through OIDC."
  type        = string
  default     = "gaser-portfolio-github-actions"
}

variable "state_bucket_prefix" {
  description = "Prefix for the shared Terraform remote-state bucket (a random suffix is appended)."
  type        = string
  default     = "gaser-portfolio-tfstate"
}

variable "service_name_prefix" {
  description = "Name prefix of the review service resources the deploy workflow manages."
  type        = string
  default     = "aws-arch-review-agent"
}

variable "api_url_parameter" {
  description = "SSM parameter where the deploy workflow publishes the service API URL for PR reviews."
  type        = string
  default     = "/gaser-portfolio/aws-arch-review-agent/api-url"
}

variable "create_oidc_provider" {
  description = "Create the GitHub Actions OIDC provider. Set to false to reuse a provider that already exists in the account."
  type        = bool
  default     = true
}

variable "github_owner_id" {
  description = "Numeric GitHub ID of github_owner, used in immutable OIDC subject claims (repo:OWNER@OWNER_ID/REPO@REPO_ID)."
  type        = string
  default     = "76227165"
}

variable "github_repository_ids" {
  description = "Numeric GitHub repository IDs keyed by repository name, used in immutable OIDC subject claims. Find with: gh api repos/OWNER/REPO --jq .id"
  type        = map(string)
  default = {
    "aws-arch-review-agent" = "1518662236"
    "telecom-ops-copilot"   = "1518662333"
    "eks-gitops-platform"   = "1518662423"
  }
}
