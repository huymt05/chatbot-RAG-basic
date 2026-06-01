import argparse
import base64
import hashlib
import json
import pathlib
import struct
import time

import boto3
from botocore.exceptions import ClientError


DEFAULT_REGION = "ap-southeast-1"
DEFAULT_EMBED_MODEL_ID = "cohere.embed-multilingual-v3"
SUPPORTED_EXTENSIONS = {".txt", ".md", ".pdf"}


def main():
    args = parse_args()
    validate_args(args)

    bedrock = boto3.client("bedrock-runtime", region_name=args.region)
    dynamodb = boto3.resource("dynamodb", region_name=args.region)
    table = dynamodb.Table(args.table)

    files = collect_files(args.input_path)

    if not files:
        print("Khong tim thay file .txt, .md hoac .pdf nao.")
        return

    total_chunks = 0

    for file_path in files:
        text = read_text(file_path)
        chunks = split_text(text, chunk_size=args.chunk_size, overlap=args.overlap)

        print(f"Ingest: {file_path} -> {len(chunks)} chunks")

        for index, chunk_text in enumerate(chunks):
            try:
                embedding = create_embedding(
                    bedrock=bedrock,
                    model_id=args.embed_model_id,
                    text=chunk_text
                )

                item = {
                    "chunk_id": make_chunk_id(file_path, index, chunk_text),
                    "doc_id": file_path.stem,
                    "source": str(file_path),
                    "chunk_index": index,
                    "text": chunk_text,
                    "embedding_model_id": args.embed_model_id,
                    "embedding_b64": encode_vector(embedding)
                }

                table.put_item(Item=item)
                total_chunks += 1
            except ClientError as exc:
                error = exc.response.get("Error", {})
                code = error.get("Code", "ClientError")
                message = error.get("Message", str(exc))
                raise RuntimeError(
                    f"Bedrock/DynamoDB error while ingesting {file_path} chunk {index}: "
                    f"{code}: {message}"
                ) from exc

            if args.sleep > 0:
                time.sleep(args.sleep)

    print(f"Done. Uploaded {total_chunks} chunks to DynamoDB table: {args.table}")


def parse_args():
    parser = argparse.ArgumentParser(description="Ingest documents into DynamoDB for RAG chatbot")

    parser.add_argument(
        "input_path",
        help="Duong dan file hoac thu muc chua tai lieu .txt/.md/.pdf"
    )

    parser.add_argument(
        "--table",
        required=True,
        help="Ten DynamoDB table, vi du: rag-chatbot-chunks"
    )

    parser.add_argument(
        "--region",
        default=DEFAULT_REGION,
        help="AWS region"
    )

    parser.add_argument(
        "--embed-model-id",
        default=DEFAULT_EMBED_MODEL_ID,
        help="Bedrock embedding model ID"
    )

    parser.add_argument(
        "--chunk-size",
        type=int,
        default=800,
        help="So ky tu moi chunk"
    )

    parser.add_argument(
        "--overlap",
        type=int,
        default=200,
        help="So ky tu lap lai giua cac chunk"
    )

    parser.add_argument(
        "--sleep",
        type=float,
        default=0.1,
        help="Thoi gian nghi giua moi request Bedrock"
    )

    return parser.parse_args()


def validate_args(args):
    if args.chunk_size <= 0:
        raise ValueError("--chunk-size must be greater than 0")

    if args.overlap < 0:
        raise ValueError("--overlap must be greater than or equal to 0")

    if args.overlap >= args.chunk_size:
        raise ValueError("--overlap must be smaller than --chunk-size")


def collect_files(input_path):
    path = pathlib.Path(input_path)

    if path.is_file():
        return [path] if path.suffix.lower() in SUPPORTED_EXTENSIONS else []

    return sorted(
        item
        for item in path.rglob("*")
        if item.is_file() and item.suffix.lower() in SUPPORTED_EXTENSIONS
    )


def read_text(file_path):
    suffix = file_path.suffix.lower()

    if suffix in {".txt", ".md"}:
        return file_path.read_text(encoding="utf-8")

    if suffix == ".pdf":
        return read_pdf_text(file_path)

    raise ValueError(f"Unsupported file type: {file_path}")


def read_pdf_text(file_path):
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "Can cai thu vien pypdf de doc PDF. Chay: python -m pip install pypdf"
        ) from exc

    reader = PdfReader(str(file_path))
    pages = []

    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        text = text.strip()

        if text:
            pages.append(f"[Page {page_number}]\n{text}")

    if not pages:
        raise ValueError(
            f"Khong doc duoc text tu PDF: {file_path}. "
            "Neu PDF la file scan/anh, can OCR truoc."
        )

    return "\n\n".join(pages)


def split_text(text, chunk_size, overlap):
    text = normalize_text(text)

    if len(text) <= chunk_size:
        return [text]

    chunks = []
    start = 0

    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end].strip()

        if chunk:
            chunks.append(chunk)

        start = end - overlap

        if start < 0:
            start = 0

    return chunks


def normalize_text(text):
    lines = [line.strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    return "\n".join(lines)


def create_embedding(bedrock, model_id, text):
    if model_id.startswith("cohere."):
        payload = {
            "texts": [text],
            "input_type": "search_document",
            "embedding_types": ["float"]
        }

        result = bedrock.invoke_model(
            modelId=model_id,
            body=json.dumps(payload),
            contentType="application/json",
            accept="application/json"
        )

        data = json.loads(result["body"].read())
        return extract_cohere_embedding(data)

    payload = {
        "inputText": text,
        "dimensions": 256,
        "normalize": True
    }

    result = bedrock.invoke_model(
        modelId=model_id,
        body=json.dumps(payload),
        contentType="application/json",
        accept="application/json"
    )

    data = json.loads(result["body"].read())
    return data["embedding"]


def extract_cohere_embedding(data):
    embeddings = data.get("embeddings")

    if isinstance(embeddings, dict):
        return embeddings["float"][0]

    if isinstance(embeddings, list):
        return embeddings[0]

    raise ValueError("Unexpected Cohere embedding response format")


def encode_vector(vector):
    raw = struct.pack(f"{len(vector)}f", *vector)
    return base64.b64encode(raw).decode("utf-8")


def make_chunk_id(file_path, index, text):
    raw = f"{file_path}:{index}:{text}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    return digest


if __name__ == "__main__":
    main()
