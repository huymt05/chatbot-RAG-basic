variable "project_name" {
  description = "Project name prefix"
  type        = string
  default     = "rag-chatbot"
}

variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "ap-southeast-1"
}

variable "budget_email" {
  description = "Email nhan canh bao chi phi AWS"
  type        = string
}

variable "monthly_budget_limit" {
  description = "Gioi han budget USD moi thang"
  type        = number
  default     = 5
}

variable "embed_model_id" {
  description = "Bedrock embedding model ID"
  type        = string
  default     = "cohere.embed-multilingual-v3"
}


variable "gen_model_id" {
  description = "Bedrock generation model ID"
  type        = string
  default     = "amazon.nova-micro-v1:0"
}

variable "gemini_api_key" {
  description = "Google Gemini API key. Leave empty to use Bedrock generation."
  type        = string
  default     = ""
  sensitive   = true
}

variable "gemini_model_id" {
  description = "Gemini model ID for answer generation."
  type        = string
  default     = "gemini-2.0-flash"
}
