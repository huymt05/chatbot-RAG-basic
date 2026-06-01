resource "aws_dynamodb_table" "chunks" {
  name           = "${local.name_prefix}-chunks"
  billing_mode   = "PROVISIONED"
  read_capacity  = 1
  write_capacity = 1
  hash_key       = "chunk_id"

  attribute {
    name = "chunk_id"
    type = "S"
  }

  tags = {
    Project = local.name_prefix
  }
}