output "api_endpoint" {
  description = "Base URL of the deployed HTTP API."
  value       = aws_apigatewayv2_stage.default.invoke_url
}

output "lambda_function_name" {
  description = "Name of the reviewer Lambda function."
  value       = aws_lambda_function.reviewer.function_name
}

output "reports_bucket_name" {
  description = "S3 bucket storing JSON and Markdown review reports."
  value       = aws_s3_bucket.reports.bucket
}
