variable "aws_region" {
  description = "AWS region for deploying the review service and invoking Bedrock."
  type        = string
  default     = "us-east-1"
}

variable "project_tag" {
  description = "Project tag applied to all AWS resources."
  type        = string
  default     = "aws-arch-review-agent"
}

variable "owner_tag" {
  description = "Owner tag applied to all AWS resources."
  type        = string
  default     = "gaser-portfolio"
}

variable "bedrock_model_id" {
  description = "Bedrock foundation model or inference profile ID."
  type        = string
  default     = "us.amazon.nova-pro-v1:0"
}

variable "lambda_zip_path" {
  description = "Path to the built Lambda deployment package zip."
  type        = string
  default     = "lambda_package.zip"
}
