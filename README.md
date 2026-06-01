# AWS RAG Chatbot với Terraform

Đây là đồ án xây dựng **chatbot RAG chạy trên AWS**, sử dụng **Terraform** để tạo hạ tầng, **DynamoDB** để lưu các đoạn tài liệu đã được embedding, **API Gateway + AWS Lambda** làm backend serverless, **Amazon Bedrock Cohere Embed Multilingual v3** để tạo embedding và **Gemini 2.5 Flash** để sinh câu trả lời.

## Tính năng hiện có

- Tạo hạ tầng AWS tự động bằng Terraform.
- Backend serverless sử dụng API Gateway HTTP API và AWS Lambda Python.
- Lưu các đoạn tài liệu đã được chia nhỏ vào DynamoDB.
- Tạo embedding bằng Amazon Bedrock với model Cohere Embed Multilingual v3.
- Sinh câu trả lời bằng Gemini API, mặc định dùng model `gemini-2.5-flash`.
- Hỗ trợ ingest tài liệu `.txt`, `.md`, `.pdf` vào knowledge base.
- Cung cấp giao diện web tĩnh có chức năng chat.
- Hỗ trợ upload tạm thời file PDF/TXT/MD trên UI để hỏi ngay mà không cần ingest vào DynamoDB.
- Hiển thị nguồn tài liệu và điểm similarity score trong câu trả lời.
- Tạo S3 static website bucket để deploy giao diện web.
- Tạo AWS Budget để cảnh báo chi phí sử dụng.

## Kiến trúc hệ thống

```text
Browser UI
  |
  v
API Gateway HTTP API
  |
  v
AWS Lambda
  |
  +--> Bedrock Cohere Embed Multilingual v3
  +--> DynamoDB chunks table
  +--> Gemini API generateContent
  |
  v
Answer + sources
```

Luồng ingest tài liệu vào knowledge base:

```text
docs/*.txt|*.md|*.pdf
  |
  v
src/ingest.py
  |
  +--> Bedrock Cohere embedding
  +--> DynamoDB table rag-chatbot-chunks
```

Luồng upload tạm thời trên UI:

```text
PDF/TXT/MD uploaded in browser
  |
  v
Browser extracts text
  |
  v
Lambda receives uploadedText + question
  |
  v
Gemini answers with temporary file context
```

## Cấu trúc thư mục

```text
.
├── docs/                 # Tài liệu local dùng để ingest
├── src/
│   ├── ingest.py         # Chia nhỏ tài liệu và đẩy vector vào DynamoDB
│   └── query_handler.py  # Lambda handler cho API chat
├── terraform/
│   ├── apigateway.tf
│   ├── budget.tf
│   ├── dynamodb.tf
│   ├── iam.tf
│   ├── lambda.tf
│   ├── main.tf
│   ├── outputs.tf
│   ├── s3.tf
│   ├── variables.tf
│   └── web.tf
└── web/
    └── index.html        # Giao diện chat tĩnh
```

## Điều kiện cần có

Trước khi triển khai, cần chuẩn bị:

- AWS account đã cấu hình AWS CLI.
- Terraform đã được cài trên máy.
- Python 3.11 trở lên.
- Google Gemini API key.
- Quyền truy cập Amazon Bedrock model Cohere Embed Multilingual v3 tại region `ap-southeast-1`.

Kiểm tra AWS CLI:

```powershell
aws sts get-caller-identity
```

Nếu lệnh trên trả về thông tin account, user và ARN thì AWS CLI đã được cấu hình thành công.

## Cấu hình Terraform

Tạo file `terraform/terraform.tfvars`:

```hcl
project_name         = "rag-chatbot"
aws_region           = "ap-southeast-1"
budget_email         = "your-email@example.com"
monthly_budget_limit = 5
embed_model_id       = "cohere.embed-multilingual-v3"
gen_model_id         = "apac.amazon.nova-micro-v1:0"
gemini_model_id      = "gemini-2.5-flash"
```

Không nên ghi Gemini API key trực tiếp vào file `.tfvars`. Thay vào đó, hãy cấu hình bằng biến môi trường:

```powershell
$env:TF_VAR_gemini_api_key = "YOUR_GEMINI_API_KEY"
```

Cách này giúp hạn chế việc lộ secret khi commit code lên GitHub.

## Triển khai hạ tầng AWS

Chạy các lệnh sau:

```powershell
cd terraform
terraform init
terraform fmt
terraform validate
terraform apply
```

Sau khi `terraform apply` hoàn tất, Terraform sẽ in ra các output quan trọng:

- `chat_endpoint`: endpoint API dùng để gửi câu hỏi cho chatbot.
- `documents_bucket`: S3 bucket dùng để lưu tài liệu gốc.
- `web_url`: URL giao diện web tĩnh.
- `chunks_table`: DynamoDB table dùng để lưu các đoạn tài liệu đã chunk.

## Ingest tài liệu vào knowledge base

Đặt các file tài liệu vào thư mục `docs/`.

Các định dạng được hỗ trợ:

- `.txt`
- `.md`
- `.pdf`

Nếu sử dụng file PDF, cần cài thêm thư viện `pypdf`:

```powershell
python -m pip install pypdf
```

Chạy ingest:

```powershell
cd D:\chatbot-aws
python src\ingest.py .\docs --table rag-chatbot-chunks
```

Có thể chỉ định rõ region và model embedding:

```powershell
python src\ingest.py .\docs `
  --table rag-chatbot-chunks `
  --region ap-southeast-1 `
  --embed-model-id cohere.embed-multilingual-v3
```

Nếu cần lưu trữ tài liệu gốc trên S3, có thể upload bằng lệnh:

```powershell
aws s3 sync .\docs s3://rag-chatbot-docs-ACCOUNT_ID/docs --region ap-southeast-1
```

Trong đó `ACCOUNT_ID` cần được thay bằng AWS Account ID thực tế.

## Kiểm tra API

Gửi thử một câu hỏi đến API:

```powershell
$body = @{
  question = "Tài liệu này nói về nội dung gì?"
} | ConvertTo-Json

Invoke-RestMethod `
  -Uri "YOUR_CHAT_ENDPOINT" `
  -Method Post `
  -ContentType "application/json" `
  -Body $body
```

Thay `YOUR_CHAT_ENDPOINT` bằng output `chat_endpoint` sau khi deploy Terraform.

## Chạy giao diện web ở local

```powershell
cd web
python -m http.server 5500
```

Mở trình duyệt tại địa chỉ:

```text
http://localhost:5500
```

## Deploy giao diện web lên S3

Giao diện web được upload lên S3 thông qua resource `aws_s3_object.web_index` trong Terraform.

Mỗi lần chỉnh sửa file `web/index.html`, chạy lại:

```powershell
cd terraform
terraform apply
```

Sau đó lấy URL giao diện bằng lệnh:

```powershell
terraform output web_url
```

## Upload PDF trực tiếp trên UI

Giao diện web có khu vực upload tạm thời:

- Kéo thả file PDF/TXT/MD vào sidebar.
- Trình duyệt đọc nội dung text từ file.
- Khi người dùng đặt câu hỏi, nội dung file được gửi kèm request lên Lambda.
- File upload tạm thời **không được lưu vào DynamoDB**.

Nếu muốn tài liệu được lưu lâu dài trong knowledge base, cần chạy script `src/ingest.py`.

## Biến môi trường của Lambda

Lambda sử dụng các biến môi trường sau:

| Biến | Ý nghĩa |
| --- | --- |
| `CHUNKS_TABLE` | Tên DynamoDB table lưu các đoạn tài liệu |
| `EMBED_MODEL_ID` | Model embedding trên Bedrock |
| `GEN_MODEL_ID` | Model Bedrock dùng làm phương án fallback |
| `GEMINI_API_KEY` | API key của Gemini |
| `GEMINI_MODEL_ID` | ID model Gemini |
| `TOP_K` | Số lượng chunks được lấy từ DynamoDB |
| `MAX_CONTEXT_CHARS` | Giới hạn độ dài context từ knowledge base |
| `MAX_UPLOAD_CHARS` | Giới hạn độ dài text upload tạm thời |
| `MAX_OUTPUT_TOKENS` | Giới hạn số token đầu ra của model |

## Lưu ý chi phí

Project này được thiết kế theo hướng chi phí thấp:

- Lambda, API Gateway, DynamoDB và S3 phù hợp cho demo/free tier nếu tần suất sử dụng thấp.
- Bedrock embedding tính phí theo lượng sử dụng.
- Gemini API tính phí hoặc giới hạn quota theo Google account/API key.
- AWS Budget được tạo để cảnh báo khi chi phí vượt ngưỡng cấu hình.

Khi không còn sử dụng, nên xóa toàn bộ tài nguyên để tránh phát sinh chi phí:

```powershell
cd terraform
terraform destroy
```

## Bảo mật

Không commit các file hoặc thông tin sau lên GitHub:

- `terraform.tfstate`
- `terraform.tfvars` nếu có chứa email riêng hoặc secret
- `lambda.zip`
- `__pycache__/`
- Gemini API key
- Tài liệu riêng trong thư mục `docs/`

Nên lưu secret bằng biến môi trường. Nếu triển khai production, nên sử dụng AWS Secrets Manager hoặc giải pháp quản lý secret tương đương.

## Hạn chế hiện tại

- DynamoDB hiện đang scan toàn bộ chunks, phù hợp cho demo nhỏ nhưng không phù hợp với dữ liệu lớn.
- PDF dạng scan ảnh chưa đọc được nếu chưa có OCR.
- Upload PDF trên UI chỉ đóng vai trò context tạm thời, chưa tự động ingest vào DynamoDB.
- S3 static website đang dùng HTTP endpoint. Nếu cần HTTPS hoặc custom domain, nên bổ sung CloudFront.

## Hướng phát triển

Một số hướng có thể mở rộng trong tương lai:

- Thay cơ chế scan DynamoDB bằng vector database chuyên dụng như OpenSearch Serverless, Aurora PostgreSQL pgvector hoặc Pinecone.
- Thêm đăng nhập người dùng bằng Amazon Cognito.
- Lưu lịch sử hội thoại theo từng user.
- Tự động ingest tài liệu khi upload vào S3 bằng S3 Event + Lambda.
- Thêm CloudFront để hỗ trợ HTTPS cho giao diện web.
- Thêm đánh giá chất lượng câu trả lời dựa trên bộ câu hỏi kiểm thử.
- Hiển thị rõ đoạn trích nguồn được dùng để sinh câu trả lời.
