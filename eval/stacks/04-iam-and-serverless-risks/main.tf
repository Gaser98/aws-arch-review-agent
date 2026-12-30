# Stack 04: IAM & Serverless Risks (generic evaluation fixture)
resource "aws_iam_role" "worker" {
  name = "event-worker-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "worker_admin" {
  name = "worker-admin-policy"
  role = aws_iam_role.worker.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "*"
      Resource = "*"
    }]
  })
}

resource "aws_sqs_queue" "events" {
  name = "order-events-queue"
}

resource "aws_lambda_function" "processor" {
  function_name = "order-event-processor"
  role          = aws_iam_role.worker.arn
  handler       = "index.handler"
  runtime       = "python3.12"
  filename      = "worker.zip"
}

resource "aws_apigatewayv2_api" "ingest" {
  name          = "events-ingest-api"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_stage" "prod" {
  api_id      = aws_apigatewayv2_api.ingest.id
  name        = "prod"
  auto_deploy = true
}
