import base64
import json
import os
import struct
import traceback
import urllib.error
import urllib.request

import boto3
from botocore.exceptions import ClientError


bedrock = boto3.client("bedrock-runtime")
dynamodb = boto3.resource("dynamodb")

CHUNKS_TABLE = os.environ["CHUNKS_TABLE"]
EMBED_MODEL_ID = os.environ.get("EMBED_MODEL_ID", "cohere.embed-multilingual-v3")
GEN_MODEL_ID = os.environ.get("GEN_MODEL_ID", "apac.amazon.nova-micro-v1:0")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL_ID = os.environ.get("GEMINI_MODEL_ID", "gemini-2.0-flash")
TOP_K = int(os.environ.get("TOP_K", "3"))
MAX_CONTEXT_CHARS = int(os.environ.get("MAX_CONTEXT_CHARS", "3500"))
MAX_OUTPUT_TOKENS = int(os.environ.get("MAX_OUTPUT_TOKENS", "700"))
MAX_UPLOAD_CHARS = int(os.environ.get("MAX_UPLOAD_CHARS", "12000"))

table = dynamodb.Table(CHUNKS_TABLE)


def handler(event, context):
    try:
        if event.get("requestContext", {}).get("http", {}).get("method") == "OPTIONS":
            return response(204, {})

        body = parse_body(event)
        question = body.get("question", "").strip()

        if not question:
            return response(400, {"error": "Missing field: question"})

        uploaded_text = normalize_uploaded_text(body.get("uploadedText", ""))
        uploaded_source = str(body.get("uploadedSource", "uploaded document")).strip()
        chunks = load_all_chunks()
        top_chunks = []

        if chunks:
            question_embedding = create_embedding(question)
            top_chunks = find_top_chunks(question_embedding, chunks, top_k=TOP_K)

        if not chunks and not uploaded_text:
            return response(200, {
                "answer": "Chua co du lieu trong knowledge base. Hay chay src/ingest.py truoc.",
                "sources": []
            })

        answer = generate_answer(question, top_chunks, uploaded_text, uploaded_source)
        sources = [
            {
                "source": chunk.get("source", "unknown"),
                "chunk_id": chunk.get("chunk_id"),
                "score": round(score, 4)
            }
            for score, chunk in top_chunks
        ]

        if uploaded_text:
            sources.insert(0, {
                "source": uploaded_source,
                "chunk_id": "uploaded",
                "score": 1
            })

        return response(200, {
            "answer": answer,
            "sources": sources
        })

    except json.JSONDecodeError:
        return response(400, {"error": "Request body must be valid JSON"})
    except ClientError as exc:
        error = exc.response.get("Error", {})
        code = error.get("Code", "ClientError")
        message = error.get("Message", str(exc))
        print(f"AWS_ERROR: {code}: {message}")

        if code in {"ThrottlingException", "TooManyRequestsException"}:
            return response(429, {
                "error": "Bedrock quota exceeded",
                "message": "Model da het quota token/request tam thoi. Hay thu lai sau hoac giam max tokens."
            })

        if code in {"AccessDeniedException", "ValidationException"}:
            return response(502, {
                "error": code,
                "message": message
            })

        return response(500, {"error": code, "message": message})
    except Exception as exc:
        print(f"ERROR: {exc}")
        print(traceback.format_exc())
        return response(500, {"error": "Internal server error", "message": str(exc)})


def parse_body(event):
    raw_body = event.get("body") or "{}"

    if event.get("isBase64Encoded"):
        raw_body = base64.b64decode(raw_body).decode("utf-8")

    body = json.loads(raw_body)
    if not isinstance(body, dict):
        raise ValueError("Request body must be a JSON object")
    return body


def normalize_uploaded_text(value):
    if not isinstance(value, str):
        return ""

    text = "\n".join(line.strip() for line in value.splitlines() if line.strip())
    return text[:MAX_UPLOAD_CHARS]


def create_embedding(text):
    if EMBED_MODEL_ID.startswith("cohere."):
        payload = {
            "texts": [text],
            "input_type": "search_query",
            "embedding_types": ["float"]
        }

        result = bedrock.invoke_model(
            modelId=EMBED_MODEL_ID,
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
        modelId=EMBED_MODEL_ID,
        body=json.dumps(payload),
        contentType="application/json",
        accept="application/json"
    )

    data = json.loads(result["body"].read())
    return data["embedding"]


def load_all_chunks():
    items = []
    result = table.scan()
    items.extend(result.get("Items", []))

    while "LastEvaluatedKey" in result:
        result = table.scan(ExclusiveStartKey=result["LastEvaluatedKey"])
        items.extend(result.get("Items", []))

    return items


def find_top_chunks(question_embedding, chunks, top_k):
    scored = []

    for chunk in chunks:
        if "embedding_b64" not in chunk:
            continue

        embedding = decode_vector(chunk["embedding_b64"])
        if len(question_embedding) != len(embedding):
            print(
                "SKIP_DIMENSION_MISMATCH: "
                f"question={len(question_embedding)} chunk={len(embedding)} "
                f"chunk_id={chunk.get('chunk_id')}"
            )
            continue

        score = cosine_similarity(question_embedding, embedding)
        scored.append((score, chunk))

    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[:top_k]


def decode_vector(value):
    raw = base64.b64decode(value)
    count = len(raw) // 4
    return list(struct.unpack(f"{count}f", raw))


def cosine_similarity(a, b):
    dot_product = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5

    if norm_a == 0 or norm_b == 0:
        return 0

    return dot_product / (norm_a * norm_b)


def generate_answer(question, top_chunks, uploaded_text="", uploaded_source="uploaded document"):
    if not top_chunks and not uploaded_text:
        return "Toi khong tim thay doan tai lieu phu hop de tra loi cau hoi nay."

    context_parts = []

    if uploaded_text:
        context_parts.append(f"[Uploaded] Source: {uploaded_source}\n{uploaded_text}")

    context_parts.extend(
        f"[{index + 1}] Source: {chunk.get('source', 'unknown')}\n{chunk.get('text', '')}"
        for index, (_, chunk) in enumerate(top_chunks)
    )

    context_text = "\n\n".join(context_parts)
    context_text = context_text[:MAX_CONTEXT_CHARS]

    prompt = f"""
Ban la chatbot RAG tra loi bang tieng Viet.

Quy tac:
- Chi su dung thong tin trong CONTEXT.
- Neu CONTEXT khong co cau tra loi, hay noi: "Toi khong tim thay thong tin nay trong tai lieu."
- Tra loi dung muc do chi tiet ma nguoi dung yeu cau.
- Neu nguoi dung yeu cau "chi tiet", hay tra loi thanh nhieu y ro rang, co giai thich ngan cho tung y.
- Neu cau hoi yeu cau tom tat, hay dua ra phan tom tat va cac diem chinh.
- Neu co the, trich dan nguon bang dang [1], [2] hoac [Uploaded].

CONTEXT:
{context_text}

QUESTION:
{question}
""".strip()

    if GEMINI_API_KEY:
        return generate_answer_with_gemini(prompt)

    return generate_answer_with_bedrock(prompt)


def generate_answer_with_bedrock(prompt):
    result = bedrock.converse(
        modelId=GEN_MODEL_ID,
        messages=[
            {
                "role": "user",
                "content": [{"text": prompt}]
            }
        ],
        inferenceConfig={
            "maxTokens": MAX_OUTPUT_TOKENS,
            "temperature": 0.2
        }
    )

    return result["output"]["message"]["content"][0]["text"]


def generate_answer_with_gemini(prompt):
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL_ID}:generateContent?key={GEMINI_API_KEY}"
    )
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": prompt}]
            }
        ],
        "generationConfig": {
            "maxOutputTokens": MAX_OUTPUT_TOKENS,
            "temperature": 0.2
        }
    }

    request = urllib.request.Request(
        url=url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=25) as result:
            data = json.loads(result.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8")
        print(f"GEMINI_HTTP_ERROR: {exc.code}: {error_body}")
        raise RuntimeError(f"Gemini API error {exc.code}: {error_body}") from exc

    candidates = data.get("candidates") or []
    if not candidates:
        raise ValueError(f"Gemini returned no candidates: {json.dumps(data)[:1000]}")

    parts = candidates[0].get("content", {}).get("parts", [])
    text_parts = [part.get("text", "") for part in parts if part.get("text")]
    answer = "\n".join(text_parts).strip()

    if not answer:
        raise ValueError(f"Gemini returned an empty answer: {json.dumps(data)[:1000]}")

    return answer


def extract_cohere_embedding(data):
    embeddings = data.get("embeddings")

    if isinstance(embeddings, dict):
        return embeddings["float"][0]

    if isinstance(embeddings, list):
        return embeddings[0]

    raise ValueError("Unexpected Cohere embedding response format")


def response(status_code, payload):
    return {
        "statusCode": status_code,
        "headers": {
            "content-type": "application/json",
            "access-control-allow-origin": "*",
            "access-control-allow-headers": "content-type",
            "access-control-allow-methods": "OPTIONS,POST"
        },
        "body": json.dumps(payload, ensure_ascii=False)
    }
