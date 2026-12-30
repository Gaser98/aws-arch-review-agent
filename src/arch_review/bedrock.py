"""AWS Bedrock Converse client for grounded Well-Architected architectural reasoning."""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any

import boto3

from arch_review.models import CostEstimate, Finding, LLMUsage, PILLARS, ParsedStack

DEFAULT_MODEL_ID = "us.amazon.nova-pro-v1:0"

# Published us-east-1 on-demand USD per 1M tokens (input, output)
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "us.anthropic.claude-haiku-4-5-20251001-v1:0": (1.00, 5.00),
    "global.anthropic.claude-haiku-4-5-20251001-v1:0": (1.00, 5.00),
    "us.amazon.nova-pro-v1:0": (0.80, 3.20),
    "us.amazon.nova-lite-v1:0": (0.06, 0.24),
    "us.amazon.nova-micro-v1:0": (0.035, 0.14),
}

SYSTEM_PROMPT = """You are a principal AWS Solutions Architect conducting a focused, grounded AWS Well-Architected Framework review of a Terraform stack.

Rules you MUST follow:
1. Be strictly grounded in the provided Terraform files and parsed resources. NEVER invent resource names or claim a missing attribute if it is already configured in the files.
2. Deterministic static checks have ALREADY been executed and are provided to you. Do NOT duplicate any static finding already listed.
3. Only add genuinely material architectural or cross-resource findings that the static rules missed, specifically checking for:
   - S3 buckets missing an aws_s3_bucket_lifecycle_configuration resource (attach to the aws_s3_bucket.<name> resource)
   - Lambda functions missing tracing_config (AWS X-Ray) (attach to the aws_lambda_function.<name> resource)
   - API Gateway stages (aws_apigatewayv2_stage.<name>) missing access_log_settings or default_route_settings throttling
   - Standalone production EC2 instances missing Auto Scaling or load balancing
4. Verify every claim against the Terraform code first: do NOT recommend Graviton/arm64 if architectures = ["arm64"] or a Graviton instance class (t4g/m7g/r6g) is already configured; do NOT suggest rightsizing t3/t4g small or medium instances; do NOT repeat any issue already listed in Already-Detected Static Findings.
5. If the stack already implements encryption, public access blocks, S3 lifecycle rules, Multi-AZ RDS with backups and deletion protection, least-privilege IAM, log retention, VPC Flow Logs, DLQ, and X-Ray tracing, return an empty additional_findings list ([]) rather than inventing nitpicks.
5. Every finding must map to one of the 6 AWS Well-Architected pillars:
   - Operational Excellence
   - Security
   - Reliability
   - Performance Efficiency
   - Cost Optimization
   - Sustainability
6. Output ONLY valid JSON (no markdown fences, no commentary outside JSON) with this exact structure:
{
  "executive_summary": "2-3 sentence consulting-grade summary of architecture posture and top priorities.",
  "pillar_scores": {
    "Operational Excellence": 0-100,
    "Security": 0-100,
    "Reliability": 0-100,
    "Performance Efficiency": 0-100,
    "Cost Optimization": 0-100,
    "Sustainability": 0-100
  },
  "additional_findings": [
    {
      "id": "LLM-001",
      "pillar": "Cost Optimization",
      "severity": "CRITICAL|HIGH|MEDIUM|LOW",
      "title": "Short specific title",
      "resource": "exact aws_type.name from stack or stack",
      "file": "filename.tf",
      "reason": "Concrete technical reason tied to this Terraform config",
      "fix": "Actionable Terraform/AWS remediation"
    }
  ],
  "cost_notes": ["2-3 concise cost observations grounded in these resources"],
  "risk_notes": ["2-3 concise operational/security/availability risk notes"]
}"""


def estimate_token_cost(model_id: str, input_tokens: int, output_tokens: int) -> float:
    in_rate, out_rate = MODEL_PRICING_PER_1M.get(model_id, (1.00, 5.00))
    return round((input_tokens / 1_000_000) * in_rate + (output_tokens / 1_000_000) * out_rate, 6)


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def invoke_bedrock_review(
    stack_name: str,
    stack: ParsedStack,
    static_findings: list[Finding],
    cost_estimate: CostEstimate,
    model_id: str | None = None,
    region: str | None = None,
) -> tuple[dict[str, Any], LLMUsage]:
    """Call AWS Bedrock Converse API to produce grounded architectural analysis."""
    chosen_model = model_id or os.environ.get("BEDROCK_MODEL_ID", DEFAULT_MODEL_ID)
    chosen_region = region or os.environ.get("AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-east-1"))

    client = boto3.client("bedrock-runtime", region_name=chosen_region)

    tf_bundle = []
    for fname, content in sorted(stack.files.items()):
        tf_bundle.append(f"--- FILE: {fname} ---\n{content.strip()}")
    tf_text = "\n\n".join(tf_bundle)
    if len(tf_text) > 28_000:
        tf_text = tf_text[:28_000] + "\n... [truncated]"

    resource_list = [f"{r.address} ({r.file})" for r in stack.resources]
    static_summary = [
        {
            "rule_id": f.rule_id,
            "pillar": f.pillar,
            "severity": f.severity,
            "resource": f.resource,
            "title": f.title,
        }
        for f in static_findings
    ]

    user_prompt = (
        f"Stack Name: {stack_name}\n"
        f"Parsed Resources ({len(resource_list)}): {json.dumps(resource_list)}\n"
        f"Deterministic Cost Estimate: ${cost_estimate.monthly_usd_low}-${cost_estimate.monthly_usd_high}/month "
        f"({json.dumps(cost_estimate.line_items)})\n"
        f"Already-Detected Static Findings ({len(static_summary)}):\n{json.dumps(static_summary, indent=2)}\n\n"
        f"Terraform Source Files:\n{tf_text}\n\n"
        "Return the JSON review now."
    )

    t0 = time.perf_counter()
    response = client.converse(
        modelId=chosen_model,
        system=[{"text": SYSTEM_PROMPT}],
        messages=[{"role": "user", "content": [{"text": user_prompt}]}],
        inferenceConfig={"maxTokens": 2048, "temperature": 0.1},
    )
    latency_ms = (time.perf_counter() - t0) * 1000.0

    usage_raw = response.get("usage", {})
    in_tok = int(usage_raw.get("inputTokens", 0))
    out_tok = int(usage_raw.get("outputTokens", 0))
    cost_usd = estimate_token_cost(chosen_model, in_tok, out_tok)

    text_blocks = response.get("output", {}).get("message", {}).get("content", [])
    raw_text = "".join(b.get("text", "") for b in text_blocks if "text" in b)
    parsed = _extract_json(raw_text)

    # Normalize pillar scores
    scores = parsed.get("pillar_scores", {})
    normalized_scores = {}
    for p in PILLARS:
        val = scores.get(p, 75)
        try:
            normalized_scores[p] = max(0, min(100, int(val)))
        except (TypeError, ValueError):
            normalized_scores[p] = 75
    parsed["pillar_scores"] = normalized_scores

    usage = LLMUsage(
        model_id=chosen_model,
        input_tokens=in_tok,
        output_tokens=out_tok,
        estimated_cost_usd=cost_usd,
        latency_ms=round(latency_ms, 1),
    )
    return parsed, usage
