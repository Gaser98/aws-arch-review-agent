"""Tests for AWS Lambda HTTP API handler (offline, no AWS calls)."""

import json
from pathlib import Path

from arch_review.handler import lambda_handler

STACKS = Path(__file__).resolve().parent.parent / "eval/stacks"


def test_health_route():
    event = {"requestContext": {"http": {"method": "GET", "path": "/health"}}}
    resp = lambda_handler(event, None)
    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["status"] == "ok"


def test_review_route_static_mode(monkeypatch):
    monkeypatch.delenv("REPORTS_BUCKET", raising=False)
    tf_content = (STACKS / "01-insecure-web-app/main.tf").read_text(encoding="utf-8")
    event = {
        "requestContext": {"http": {"method": "POST", "path": "/review"}},
        "body": json.dumps({"stack_name": "test-stack", "files": {"main.tf": tf_content}, "mode": "static"}),
    }
    resp = lambda_handler(event, None)
    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["severity_counts"]["CRITICAL"] >= 1
    assert "markdown_report" in body


def test_review_route_validation():
    event = {"requestContext": {"http": {"method": "POST", "path": "/review"}}, "body": "{}"}
    resp = lambda_handler(event, None)
    assert resp["statusCode"] == 400
