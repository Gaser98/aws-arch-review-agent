"""AWS Lambda handler for API Gateway HTTP API v2."""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import uuid
from typing import Any

import boto3

from arch_review.bedrock import DEFAULT_MODEL_ID
from arch_review.reporter import render_markdown
from arch_review.reviewer import review_stack


def _json_response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(payload),
    }


def _persist_to_s3(bucket: str, stack_name: str, report_dict: dict[str, Any], markdown: str) -> str:
    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "-", stack_name).strip("-") or "stack"
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = uuid.uuid4().hex[:8]
    prefix = f"reports/{ts}-{safe_name}-{run_id}"

    s3 = boto3.client("s3")
    s3.put_object(
        Bucket=bucket,
        Key=f"{prefix}.json",
        Body=json.dumps(report_dict, indent=2).encode("utf-8"),
        ContentType="application/json",
    )
    s3.put_object(
        Bucket=bucket,
        Key=f"{prefix}.md",
        Body=markdown.encode("utf-8"),
        ContentType="text/markdown; charset=utf-8",
    )
    return f"s3://{bucket}/{prefix}.md"


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Handle GET /health and POST /review requests from API Gateway HTTP API."""
    http_ctx = event.get("requestContext", {}).get("http", {})
    method = http_ctx.get("method", event.get("httpMethod", "POST")).upper()
    path = http_ctx.get("path", event.get("rawPath", "/review"))

    if method == "GET" and path.endswith("/health"):
        return _json_response(
            200,
            {
                "status": "ok",
                "model_id": os.environ.get("BEDROCK_MODEL_ID", DEFAULT_MODEL_ID),
                "reports_bucket": os.environ.get("REPORTS_BUCKET", ""),
            },
        )

    if method != "POST":
        return _json_response(405, {"error": f"Method {method} not allowed"})

    raw_body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raw_body = base64.b64decode(raw_body).decode("utf-8")

    try:
        body = json.loads(raw_body) if isinstance(raw_body, str) else raw_body
    except json.JSONDecodeError as exc:
        return _json_response(400, {"error": f"Invalid JSON body: {exc}"})

    files = body.get("files")
    if not isinstance(files, dict) or not files:
        return _json_response(400, {"error": "Request body must include non-empty 'files' dict of {filename: hcl_content}"})

    stack_name = str(body.get("stack_name") or "unnamed-stack")
    mode = str(body.get("mode") or "hybrid").lower()
    if mode not in ("hybrid", "static"):
        return _json_response(400, {"error": "mode must be 'hybrid' or 'static'"})

    model_id = body.get("model_id") or os.environ.get("BEDROCK_MODEL_ID", DEFAULT_MODEL_ID)

    try:
        report = review_stack(stack_name=stack_name, files=files, mode=mode, model_id=model_id)
        markdown = render_markdown(report)
        payload = report.to_dict()

        bucket = os.environ.get("REPORTS_BUCKET", "").strip()
        if bucket:
            s3_uri = _persist_to_s3(bucket, stack_name, payload, markdown)
            report.report_s3_uri = s3_uri
            payload["report_s3_uri"] = s3_uri
            markdown = render_markdown(report)

        payload["markdown_report"] = markdown
        return _json_response(200, payload)
    except Exception as exc:
        return _json_response(500, {"error": str(exc)})
