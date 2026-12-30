# Stack 05: Well-Architected Baseline (generic clean reference fixture)
resource "aws_vpc" "core" {
  cidr_block = "10.2.0.0/16"
}

resource "aws_flow_log" "core" {
  vpc_id       = aws_vpc.core.id
  traffic_type = "ALL"
}

resource "aws_subnet" "private_a" {
  vpc_id            = aws_vpc.core.id
  cidr_block        = "10.2.10.0/24"
  availability_zone = "us-east-1a"
}

resource "aws_subnet" "private_b" {
  vpc_id            = aws_vpc.core.id
  cidr_block        = "10.2.11.0/24"
  availability_zone = "us-east-1b"
}

resource "aws_s3_bucket" "data" {
  bucket = "example-well-architected-data"
}

resource "aws_s3_bucket_public_access_block" "data" {
  bucket                  = aws_s3_bucket.data.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "data" {
  bucket = aws_s3_bucket.data.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "data" {
  bucket = aws_s3_bucket.data.id
  rule {
    id     = "archive-to-glacier"
    status = "Enabled"
    transition {
      days          = 90
      storage_class = "GLACIER"
    }
  }
}

resource "aws_db_instance" "primary" {
  identifier                  = "core-postgres"
  engine                      = "postgres"
  engine_version              = "16.3"
  instance_class              = "db.t4g.medium"
  allocated_storage           = 100
  username                    = "appuser"
  manage_master_user_password = true
  publicly_accessible         = false
  storage_encrypted           = true
  multi_az                    = true
  backup_retention_period     = 14
  deletion_protection         = true
}

resource "aws_cloudwatch_log_group" "service" {
  name              = "/aws/lambda/core-worker"
  retention_in_days = 30
}

resource "aws_sqs_queue" "dlq" {
  name              = "core-worker-dlq"
  kms_master_key_id = "alias/aws/sqs"
}

resource "aws_iam_role" "worker" {
  name = "core-worker-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "worker_least_priv" {
  name = "core-worker-least-priv"
  role = aws_iam_role.worker.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["sqs:SendMessage", "logs:PutLogEvents"]
      Resource = aws_sqs_queue.dlq.arn
    }]
  })
}

resource "aws_lambda_function" "worker" {
  function_name = "core-worker"
  role          = aws_iam_role.worker.arn
  handler       = "index.handler"
  runtime       = "python3.12"
  architectures = ["arm64"]
  filename      = "worker.zip"

  dead_letter_config {
    target_arn = aws_sqs_queue.dlq.arn
  }

  tracing_config {
    mode = "Active"
  }
}
