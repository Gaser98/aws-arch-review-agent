output "github_actions_role_arn" {
  description = "Set as the GitHub repository variable AWS_ROLE_ARN (do not commit)."
  value       = aws_iam_role.github_actions.arn
}

output "oidc_provider_arn" {
  description = "GitHub Actions OIDC provider in use."
  value       = local.oidc_provider_arn
}

output "tf_state_bucket" {
  description = "Set as the GitHub repository variable TF_STATE_BUCKET (do not commit)."
  value       = aws_s3_bucket.tfstate.bucket
}

output "trusted_subjects" {
  description = "OIDC subject patterns allowed to assume the role."
  value = flatten([
    for repo in var.github_repositories : [
      "repo:${var.github_owner}/${repo}:*",
      "repo:${var.github_owner}@${var.github_owner_id}/${repo}@${var.github_repository_ids[repo]}:*",
    ]
  ])
}
