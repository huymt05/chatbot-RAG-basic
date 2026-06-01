output "api_url" {
  description = "HTTP API endpoint"
  value       = aws_apigatewayv2_api.http_api.api_endpoint
}

output "chat_endpoint" {
  description = "Chat endpoint"
  value       = "${aws_apigatewayv2_api.http_api.api_endpoint}/chat"
}

output "documents_bucket" {
  description = "S3 bucket for documents"
  value       = aws_s3_bucket.documents.bucket
}

output "web_bucket" {
  description = "S3 bucket for static web UI"
  value       = aws_s3_bucket.web.bucket
}

output "web_url" {
  description = "Static website URL"
  value       = "http://${aws_s3_bucket_website_configuration.web.website_endpoint}"
}

output "chunks_table" {
  description = "DynamoDB chunks table"
  value       = aws_dynamodb_table.chunks.name
}

output "lambda_function_name" {
  description = "Lambda function name"
  value       = aws_lambda_function.chatbot.function_name
}
