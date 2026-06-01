data "archive_file" "lambda_zip" {
  type        = "zip"
  source_file = "${path.module}/../src/query_handler.py"
  output_path = "${path.module}/lambda.zip"
}

resource "aws_lambda_function" "chatbot" {
  function_name = "${local.name_prefix}-chatbot"
  role          = aws_iam_role.lambda_role.arn
  handler       = "query_handler.handler"
  runtime       = "python3.12"

  filename         = data.archive_file.lambda_zip.output_path
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256

  timeout     = 30
  memory_size = 512

  environment {
    variables = {
      CHUNKS_TABLE    = aws_dynamodb_table.chunks.name
      EMBED_MODEL_ID  = var.embed_model_id
      GEN_MODEL_ID    = var.gen_model_id
      GEMINI_API_KEY  = var.gemini_api_key
      GEMINI_MODEL_ID = var.gemini_model_id
    }
  }
}
