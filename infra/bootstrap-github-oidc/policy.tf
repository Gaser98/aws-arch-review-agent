locals {
  svc = var.service_name_prefix
  svc_arn = {
    s3_bucket = "arn:${local.partition}:s3:::${local.svc}-*"
    s3_object = "arn:${local.partition}:s3:::${local.svc}-*/*"
    lambda    = "arn:${local.partition}:lambda:${var.aws_region}:${local.account_id}:function:${local.svc}-*"
    logs      = "arn:${local.partition}:logs:${var.aws_region}:${local.account_id}:log-group:*${local.svc}-*"
    iam_role  = "arn:${local.partition}:iam::${local.account_id}:role/${local.svc}-*"
    ssm_param = "arn:${local.partition}:ssm:${var.aws_region}:${local.account_id}:parameter${var.api_url_parameter}"
  }
}

# Least privilege for the aws-arch-review-agent workflows:
#  - deploy/destroy the review service (resources named aws-arch-review-agent-*)
#  - read/write only this project's key in the shared state bucket
#  - publish/read the API URL in SSM Parameter Store
#  - invoke Nova Pro on Bedrock (fallback hybrid review)
data "aws_iam_policy_document" "ci" {
  statement {
    sid       = "StateBucketList"
    effect    = "Allow"
    actions   = ["s3:ListBucket", "s3:GetBucketLocation", "s3:GetBucketVersioning"]
    resources = [aws_s3_bucket.tfstate.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["aws-arch-review-agent/*"]
    }
  }

  statement {
    sid       = "StateObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.tfstate.arn}/aws-arch-review-agent/*"]
  }

  statement {
    sid    = "ServiceBuckets"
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
      "s3:ListTagsForResource", "s3:TagResource", "s3:UntagResource",
    ]
    resources = [local.svc_arn.s3_bucket]
  }

  statement {
    sid       = "ServiceBucketObjects"
    effect    = "Allow"
    actions   = ["s3:DeleteObject", "s3:DeleteObjectVersion", "s3:ListBucketVersions"]
    resources = [local.svc_arn.s3_bucket, local.svc_arn.s3_object]
  }

  statement {
    sid    = "ServiceLambda"
    effect = "Allow"
    actions = [
      "lambda:CreateFunction", "lambda:DeleteFunction", "lambda:GetFunction",
      "lambda:GetFunctionConfiguration", "lambda:GetFunctionCodeSigningConfig",
      "lambda:UpdateFunctionCode", "lambda:UpdateFunctionConfiguration",
      "lambda:AddPermission", "lambda:RemovePermission", "lambda:GetPolicy",
      "lambda:ListVersionsByFunction", "lambda:ListTags", "lambda:TagResource", "lambda:UntagResource",
    ]
    resources = [local.svc_arn.lambda]
  }

  statement {
    sid    = "ServiceLogGroups"
    effect = "Allow"
    actions = [
      "logs:CreateLogGroup", "logs:DeleteLogGroup", "logs:PutRetentionPolicy", "logs:DeleteRetentionPolicy",
      "logs:TagResource", "logs:UntagResource", "logs:ListTagsForResource",
      "logs:TagLogGroup", "logs:UntagLogGroup", "logs:ListTagsLogGroup",
      "logs:AssociateKmsKey", "logs:DisassociateKmsKey",
    ]
    resources = [local.svc_arn.logs, "${local.svc_arn.logs}:*"]
  }

  # API Gateway access logging configures a CloudWatch Logs delivery on the caller's behalf.
  statement {
    sid    = "ApiAccessLogDelivery"
    effect = "Allow"
    actions = [
      "logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery",
      "logs:DeleteLogDelivery", "logs:ListLogDeliveries", "logs:PutResourcePolicy",
      "logs:DescribeResourcePolicies",
    ]
    resources = ["*"]
  }

  statement {
    sid       = "DescribeLogGroups"
    effect    = "Allow"
    actions   = ["logs:DescribeLogGroups"]
    resources = ["*"]
  }

  statement {
    sid    = "ServiceLambdaRole"
    effect = "Allow"
    actions = [
      "iam:CreateRole", "iam:DeleteRole", "iam:GetRole", "iam:TagRole", "iam:UntagRole",
      "iam:ListRoleTags", "iam:UpdateRole", "iam:UpdateAssumeRolePolicy",
      "iam:PutRolePolicy", "iam:GetRolePolicy", "iam:DeleteRolePolicy", "iam:ListRolePolicies",
      "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole", "iam:PassRole",
    ]
    resources = [local.svc_arn.iam_role]
  }

  # API Gateway HTTP API IDs are generated, so they cannot be named in advance.
  statement {
    sid       = "ServiceHttpApi"
    effect    = "Allow"
    actions   = ["apigateway:GET", "apigateway:POST", "apigateway:PUT", "apigateway:PATCH", "apigateway:DELETE", "apigateway:TagResource", "apigateway:UntagResource"]
    resources = ["arn:${local.partition}:apigateway:${var.aws_region}::/apis", "arn:${local.partition}:apigateway:${var.aws_region}::/apis/*", "arn:${local.partition}:apigateway:${var.aws_region}::/tags/*"]
  }

  statement {
    sid       = "ApiUrlParameter"
    effect    = "Allow"
    actions   = ["ssm:PutParameter", "ssm:GetParameter", "ssm:DeleteParameter", "ssm:AddTagsToResource", "ssm:ListTagsForResource"]
    resources = [local.svc_arn.ssm_param]
  }

  statement {
    sid     = "BedrockNovaPro"
    effect  = "Allow"
    actions = ["bedrock:InvokeModel"]
    resources = [
      "arn:${local.partition}:bedrock:*::foundation-model/amazon.nova-pro-v1:0",
      "arn:${local.partition}:bedrock:*:${local.account_id}:inference-profile/us.amazon.nova-pro-v1:0",
    ]
  }
}

resource "aws_iam_role_policy" "ci" {
  name   = "${var.role_name}-portfolio-ci"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.ci.json
}
