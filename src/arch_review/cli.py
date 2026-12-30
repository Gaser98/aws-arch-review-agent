"""CLI for running AWS Well-Architected reviews locally or against the deployed AWS API."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from arch_review.parser import load_terraform_dir
from arch_review.reporter import render_markdown
from arch_review.reviewer import review_stack

_SEV_RANK = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


def _call_remote(api_url: str, stack_name: str, files: dict[str, str], mode: str, model_id: str | None) -> dict:
    url = api_url.rstrip("/") + "/review"
    payload = {"stack_name": stack_name, "files": files, "mode": mode}
    if model_id:
        payload["model_id"] = model_id
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Remote API returned HTTP {exc.code}: {detail}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="arch-review",
        description="Run an AWS Well-Architected review on a Terraform directory.",
    )
    parser.add_argument("path", help="Path to directory containing .tf files")
    parser.add_argument("--stack-name", help="Stack name for report header (defaults to folder name)")
    parser.add_argument(
        "--mode",
        choices=["hybrid", "static", "remote"],
        default="hybrid",
        help="Execution mode: local hybrid (static + Bedrock), static-only, or remote AWS API",
    )
    parser.add_argument("--api-url", help="Base URL of deployed API Gateway (required for --mode remote)")
    parser.add_argument("--remote-mode", choices=["hybrid", "static"], default="hybrid", help="Review mode when using --mode remote")
    parser.add_argument("--model-id", help="Override Bedrock model ID")
    parser.add_argument("--format", choices=["markdown", "json"], default="markdown", help="Output format")
    parser.add_argument("--output", help="Write report output to a file path")
    parser.add_argument(
        "--fail-on",
        choices=["NONE", "CRITICAL", "HIGH", "MEDIUM", "LOW"],
        default="NONE",
        help="Exit non-zero if any finding meets or exceeds this severity",
    )
    args = parser.parse_args(argv)

    tf_dir = Path(args.path)
    files = load_terraform_dir(tf_dir)
    if not files:
        print(f"Error: no .tf files found in {tf_dir}", file=sys.stderr)
        return 2

    stack_name = args.stack_name or tf_dir.resolve().name

    if args.mode == "remote":
        if not args.api_url:
            print("Error: --api-url is required when --mode remote", file=sys.stderr)
            return 2
        data = _call_remote(args.api_url, stack_name, files, args.remote_mode, args.model_id)
        out_text = json.dumps(data, indent=2) if args.format == "json" else data.get("markdown_report", "")
        findings = data.get("findings", [])
    else:
        report = review_stack(stack_name=stack_name, files=files, mode=args.mode, model_id=args.model_id)
        out_text = json.dumps(report.to_dict(), indent=2) if args.format == "json" else render_markdown(report)
        findings = [f.to_dict() for f in report.findings]

    if args.output:
        Path(args.output).write_text(out_text, encoding="utf-8")
    else:
        print(out_text)

    if args.fail_on != "NONE":
        threshold = _SEV_RANK[args.fail_on]
        if any(_SEV_RANK.get(str(f.get("severity", "")).upper(), 0) >= threshold for f in findings):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
