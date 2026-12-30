"""Evaluation harness for measuring static-only vs deployed hybrid AWS review accuracy, latency, and cost."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import time
import urllib.request
from pathlib import Path
from typing import Any

from arch_review.parser import load_terraform_dir
from arch_review.reviewer import review_stack


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(ordered[int(k)], 1)
    return round(ordered[f] + (ordered[c] - ordered[f]) * (k - f), 1)


def _matches_gt(finding: dict[str, Any], gt: dict[str, Any]) -> bool:
    if gt.get("rule_id") and finding.get("rule_id") == gt["rule_id"] and finding.get("resource") == gt["resource"]:
        return True
    if finding.get("resource") != gt["resource"]:
        # Allow stack-level findings if resource name appears in text
        haystack_res = f"{finding.get('title', '')} {finding.get('reason', '')} {finding.get('fix', '')}".lower()
        short_name = gt["resource"].split(".")[-1].lower()
        if finding.get("resource") != "stack" or short_name not in haystack_res:
            return False
    haystack = f"{finding.get('title', '')} {finding.get('reason', '')} {finding.get('fix', '')}".lower()
    return any(kw.lower() in haystack for kw in gt.get("keywords", []))


def _score_stack(findings: list[dict[str, Any]], gt_items: list[dict[str, Any]]) -> dict[str, Any]:
    matched_gt: set[str] = set()
    matched_finding_idx: set[int] = set()

    for gt in gt_items:
        for idx, f in enumerate(findings):
            if idx in matched_finding_idx:
                continue
            if _matches_gt(f, gt):
                matched_gt.add(gt["id"])
                matched_finding_idx.add(idx)
                break

    tp = len(matched_gt)
    fn = len(gt_items) - tp
    fp = len(findings) - len(matched_finding_idx)
    extra_findings = [
        {"resource": f.get("resource"), "severity": f.get("severity"), "title": f.get("title"), "source": f.get("source")}
        for idx, f in enumerate(findings)
        if idx not in matched_finding_idx
    ]
    missed_gt = [gt["id"] for gt in gt_items if gt["id"] not in matched_gt]
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "total_gt": len(gt_items),
        "total_predicted": len(findings),
        "missed_gt": missed_gt,
        "extra_findings": extra_findings,
    }


def _invoke_remote(api_url: str, stack_name: str, files: dict[str, str], mode: str) -> tuple[dict[str, Any], float]:
    url = api_url.rstrip("/") + "/review"
    payload = {"stack_name": stack_name, "files": files, "mode": mode}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    wall_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return data, wall_ms


def _summarize(stack_results: list[dict[str, Any]], latencies_ms: list[float]) -> dict[str, Any]:
    tp = sum(r["score"]["tp"] for r in stack_results)
    fp = sum(r["score"]["fp"] for r in stack_results)
    fn = sum(r["score"]["fn"] for r in stack_results)
    precision = round(tp / (tp + fp), 4) if (tp + fp) else 1.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) else 1.0
    f1 = round(2 * precision * recall / (precision + recall), 4) if (precision + recall) else 0.0
    in_tok = sum((r.get("usage") or {}).get("input_tokens", 0) for r in stack_results)
    out_tok = sum((r.get("usage") or {}).get("output_tokens", 0) for r in stack_results)
    total_cost = round(sum((r.get("usage") or {}).get("estimated_cost_usd", 0.0) for r in stack_results), 6)
    avg_cost = round(total_cost / len(stack_results), 6) if stack_results else 0.0

    return {
        "stacks_evaluated": len(stack_results),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "latency_p50_ms": _percentile(latencies_ms, 50),
        "latency_p95_ms": _percentile(latencies_ms, 95),
        "latency_min_ms": round(min(latencies_ms), 1) if latencies_ms else 0.0,
        "latency_max_ms": round(max(latencies_ms), 1) if latencies_ms else 0.0,
        "total_input_tokens": in_tok,
        "total_output_tokens": out_tok,
        "avg_input_tokens": round(in_tok / len(stack_results), 1) if stack_results else 0.0,
        "avg_output_tokens": round(out_tok / len(stack_results), 1) if stack_results else 0.0,
        "total_llm_cost_usd": total_cost,
        "avg_llm_cost_usd": avg_cost,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run evaluation suite against static baseline and deployed AWS API.")
    parser.add_argument("--api-url", help="Deployed API Gateway base URL. If omitted, runs local hybrid mode.")
    parser.add_argument("--out", default="eval/results/latest.json", help="Output JSON file path.")
    parser.add_argument("--save-sample-md", help="Optional path to save the Markdown report of stack 01.")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    gt_data = json.loads((repo_root / "eval/ground_truth.json").read_text(encoding="utf-8"))
    stacks_dir = repo_root / "eval/stacks"

    static_rows = []
    static_latencies = []
    hybrid_rows = []
    hybrid_latencies = []
    model_id_seen = None

    for stack_name, gt_items in gt_data["stacks"].items():
        files = load_terraform_dir(stacks_dir / stack_name)

        # 1. Static-only baseline (local)
        t0 = time.perf_counter()
        s_rep = review_stack(stack_name=stack_name, files=files, mode="static")
        s_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        s_dict = s_rep.to_dict()
        static_latencies.append(s_ms)
        static_rows.append(
            {
                "stack": stack_name,
                "wall_latency_ms": s_ms,
                "score": _score_stack(s_dict["findings"], gt_items),
            }
        )

        # 2. Hybrid mode (deployed AWS API if --api-url provided, else local Bedrock)
        if args.api_url:
            h_dict, h_ms = _invoke_remote(args.api_url, stack_name, files, "hybrid")
            if args.save_sample_md and stack_name == "01-insecure-web-app":
                md = h_dict.get("markdown_report", "")
                # Sanitize S3 bucket suffix/URI if needed? Bucket has random hex, no account ID, safe.
                Path(args.save_sample_md).write_text(md, encoding="utf-8")
        else:
            t1 = time.perf_counter()
            h_rep = review_stack(stack_name=stack_name, files=files, mode="hybrid")
            h_ms = round((time.perf_counter() - t1) * 1000.0, 1)
            h_dict = h_rep.to_dict()

        usage = h_dict.get("usage")
        if usage and not model_id_seen:
            model_id_seen = usage.get("model_id")
        hybrid_latencies.append(h_ms)
        hybrid_rows.append(
            {
                "stack": stack_name,
                "wall_latency_ms": h_ms,
                "lambda_latency_ms": h_dict.get("total_latency_ms"),
                "usage": usage,
                "pillar_scores": h_dict.get("pillar_scores"),
                "severity_counts": h_dict.get("severity_counts"),
                "s3_persisted": bool(h_dict.get("report_s3_uri")),
                "score": _score_stack(h_dict.get("findings", []), gt_items),
            }
        )

    output = {
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "execution_target": "deployed_aws_apigw_lambda_bedrock" if args.api_url else "local_bedrock",
        "bedrock_model_id": model_id_seen,
        "static_only": {
            "summary": _summarize(static_rows, static_latencies),
            "per_stack": static_rows,
        },
        "hybrid_bedrock": {
            "summary": _summarize(hybrid_rows, hybrid_latencies),
            "per_stack": hybrid_rows,
        },
    }

    out_path = repo_root / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"static_only": output["static_only"]["summary"], "hybrid_bedrock": output["hybrid_bedrock"]["summary"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
