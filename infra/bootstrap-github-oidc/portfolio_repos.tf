# Additional least-privilege permissions for the other portfolio repos that assume
# this shared CI role through GitHub OIDC. Each statement is scoped to resources
# named after the project that owns them.

variable "telecom_name_prefix" {
  description = "Name prefix of the telecom-ops-copilot resources."
  type        = string
  default     = "telecom-ops-copilot"
}

variable "eks_gitops_ecr_repository" {
  description = "ECR repository that the eks-gitops-platform CI workflow pushes images to."
  type        = string
  default     = "eks-gitops-platform/incident-triage"
}

locals {
  tc = var.telecom_name_prefix
  tc_arn = {
    s3_bucket = "arn:${local.partition}:s3:::${local.tc}-*"
    s3_object = "arn:${local.partition}:s3:::${local.tc}-*/*"
    lambda    = "arn:${local.partition}:lambda:${var.aws_region}:${local.account_id}:function:${local.tc}-*"
    logs      = "arn:${local.partition}:logs:${var.aws_region}:${local.account_id}:log-group:/aws/lambda/${local.tc}-*"
    iam_role  = "arn:${local.partition}:iam::${local.account_id}:role/${local.tc}-*"
    dynamodb  = "arn:${local.partition}:dynamodb:${var.aws_region}:${local.account_id}:table/${local.tc}-*"
    sqs       = "arn:${local.partition}:sqs:${var.aws_region}:${local.account_id}:${local.tc}-*"
    alarms    = "arn:${local.partition}:cloudwatch:${var.aws_region}:${local.account_id}:alarm:${local.tc}-*"
  }
}

data "aws_iam_policy_document" "telecom" {
  statement {
    sid       = "TelecomStateBucketList"
    effect    = "Allow"
    actions   = ["s3:ListBucket", "s3:GetBucketLocation", "s3:GetBucketVersioning"]
    resources = [aws_s3_bucket.tfstate.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["${local.tc}/*"]
    }
  }

  statement {
    sid       = "TelecomStateObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.tfstate.arn}/${local.tc}/*"]
  }

  statement {
    sid    = "TelecomBuckets"
    effect = "Allow"
    actions = [
      "s3:CreateBucket", "s3:DeleteBucket", "s3:ListBucket", "s3:ListBucketVersions",
      "s3:GetBucketLocation", "s3:GetBucketTagging", "s3:PutBucketTagging",
      "s3:GetBucketPolicy", "s3:PutBucketPolicy", "s3:DeleteBucketPolicy",
      "s3:GetBucketPublicAccessBlock", "s3:PutBucketPublicAccessBlock",
      "s3:GetEncryptionConfiguration", "s3:PutEncryptionConfiguration",
      "s3:GetLifecycleConfiguration", "s3:PutLifecycleConfiguration",
      "s3:GetBucketVersioning", "s3:PutBucketVersioning",
      "s3:GetBucketAcl", "s3:GetBucketCORS", "s3:GetBucketWebsite", "s3:GetBucketLogging",
      "s3:GetBucketObjectLockConfiguration", "s3:GetBucketRequestPayment",
      "s3:GetAccelerateConfiguration", "s3:GetReplicationConfiguration",
      "s3:GetBucketOwnershipControls", "s3:PutBucketOwnershipControls",
      "s3:GetBucketNotification", "s3:PutBucketNotification",
      "s3:ListTagsForResource", "s3:TagResource", "s3:UntagResource",
    ]
    resources = [local.tc_arn.s3_bucket]
  }

  statement {
    sid       = "TelecomBucketObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:DeleteObjectVersion", "s3:ListBucketVersions"]
    resources = [local.tc_arn.s3_bucket, local.tc_arn.s3_object]
  }

  statement {
    sid    = "TelecomLambda"
    effect = "Allow"
    actions = [
      "lambda:CreateFunction", "lambda:DeleteFunction", "lambda:GetFunction",
      "lambda:GetFunctionConfiguration", "lambda:GetFunctionCodeSigningConfig",
      "lambda:UpdateFunctionCode", "lambda:UpdateFunctionConfiguration",
      "lambda:AddPermission", "lambda:RemovePermission", "lambda:GetPolicy",
      "lambda:ListVersionsByFunction", "lambda:ListTags", "lambda:TagResource", "lambda:UntagResource",
      "lambda:GetFunctionConcurrency", "lambda:GetFunctionEventInvokeConfig",
      "lambda:GetRuntimeManagementConfig", "lambda:GetFunctionRecursionConfig",
    ]
    resources = [local.tc_arn.lambda]
  }

  # Event source mapping IDs are generated UUIDs, so they cannot be named in advance.
  statement {
    sid    = "TelecomEventSourceMappings"
    effect = "Allow"
    actions = [
      "lambda:CreateEventSourceMapping", "lambda:DeleteEventSourceMapping",
      "lambda:GetEventSourceMapping", "lambda:UpdateEventSourceMapping",
      "lambda:ListEventSourceMappings", "lambda:ListTags", "lambda:TagResource", "lambda:UntagResource",
    ]
    resources = ["*"]
  }

  statement {
    sid       = "TelecomLeftoverCheck"
    effect    = "Allow"
    actions   = ["tag:GetResources"]
    resources = ["*"]
  }

  statement {
    sid    = "TelecomLogGroups"
    effect = "Allow"
    actions = [
      "logs:CreateLogGroup", "logs:DeleteLogGroup", "logs:PutRetentionPolicy", "logs:DeleteRetentionPolicy",
      "logs:TagResource", "logs:UntagResource", "logs:ListTagsForResource",
      "logs:TagLogGroup", "logs:UntagLogGroup", "logs:ListTagsLogGroup",
    ]
    resources = [local.tc_arn.logs, "${local.tc_arn.logs}:*"]
  }

  statement {
    sid    = "TelecomLambdaRole"
    effect = "Allow"
    actions = [
      "iam:CreateRole", "iam:DeleteRole", "iam:GetRole", "iam:TagRole", "iam:UntagRole",
      "iam:ListRoleTags", "iam:UpdateRole", "iam:UpdateAssumeRolePolicy",
      "iam:PutRolePolicy", "iam:GetRolePolicy", "iam:DeleteRolePolicy", "iam:ListRolePolicies",
      "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole", "iam:PassRole",
    ]
    resources = [local.tc_arn.iam_role]
  }

  statement {
    sid    = "TelecomTables"
    effect = "Allow"
    actions = [
      "dynamodb:CreateTable", "dynamodb:DeleteTable", "dynamodb:DescribeTable", "dynamodb:UpdateTable",
      "dynamodb:DescribeContinuousBackups", "dynamodb:UpdateContinuousBackups",
      "dynamodb:DescribeTimeToLive", "dynamodb:UpdateTimeToLive",
      "dynamodb:ListTagsOfResource", "dynamodb:TagResource", "dynamodb:UntagResource",
      "dynamodb:DescribeKinesisStreamingDestination", "dynamodb:DescribeContributorInsights",
    ]
    resources = [local.tc_arn.dynamodb, "${local.tc_arn.dynamodb}/*"]
  }

  statement {
    sid    = "TelecomQueues"
    effect = "Allow"
    actions = [
      "sqs:CreateQueue", "sqs:DeleteQueue", "sqs:GetQueueAttributes", "sqs:SetQueueAttributes",
      "sqs:GetQueueUrl", "sqs:ListQueueTags", "sqs:TagQueue", "sqs:UntagQueue",
    ]
    resources = [local.tc_arn.sqs]
  }

  statement {
    sid    = "TelecomAlarms"
    effect = "Allow"
    actions = [
      "cloudwatch:PutMetricAlarm", "cloudwatch:DeleteAlarms", "cloudwatch:DescribeAlarms",
      "cloudwatch:ListTagsForResource", "cloudwatch:TagResource", "cloudwatch:UntagResource",
    ]
    resources = [local.tc_arn.alarms]
  }

  statement {
    sid       = "TelecomHttpApi"
    effect    = "Allow"
    actions   = ["apigateway:GET", "apigateway:POST", "apigateway:PUT", "apigateway:PATCH", "apigateway:DELETE", "apigateway:TagResource", "apigateway:UntagResource"]
    resources = ["arn:${local.partition}:apigateway:${var.aws_region}::/apis", "arn:${local.partition}:apigateway:${var.aws_region}::/apis/*", "arn:${local.partition}:apigateway:${var.aws_region}::/tags/*"]
  }
}

resource "aws_iam_role_policy" "telecom" {
  name   = "${var.role_name}-telecom-ops-copilot"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.telecom.json
}

# eks-gitops-platform CI only builds and pushes the incident-triage image.
data "aws_iam_policy_document" "eks_gitops" {
  statement {
    sid       = "EcrLogin"
    effect    = "Allow"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid    = "EcrPushIncidentTriage"
    effect = "Allow"
    actions = [
      "ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage",
      "ecr:PutImage", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload",
      "ecr:DescribeRepositories",
    ]
    resources = ["arn:${local.partition}:ecr:${var.aws_region}:${local.account_id}:repository/${var.eks_gitops_ecr_repository}"]
  }
}

resource "aws_iam_role_policy" "eks_gitops" {
  name   = "${var.role_name}-eks-gitops-platform"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.eks_gitops.json
}
