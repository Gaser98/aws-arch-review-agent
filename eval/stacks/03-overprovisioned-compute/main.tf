# Stack 03: Overprovisioned Compute & Storage (generic evaluation fixture)
resource "aws_instance" "analytics" {
  ami           = "ami-0c55b159cbfafe1f0"
  instance_type = "m5.8xlarge"

  root_block_device {
    volume_size = 100
    volume_type = "gp3"
    encrypted   = true
  }

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }
}

resource "aws_ebs_volume" "scratch" {
  availability_zone = "us-east-1a"
  size              = 500
  type              = "gp2"
  encrypted         = false
}

resource "aws_cloudwatch_log_group" "app_logs" {
  name = "/app/analytics-service"
}

resource "aws_s3_bucket" "archive" {
  bucket = "example-analytics-archive-bucket"
}

resource "aws_s3_bucket_public_access_block" "archive" {
  bucket                  = aws_s3_bucket.archive.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "archive" {
  bucket = aws_s3_bucket.archive.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}
