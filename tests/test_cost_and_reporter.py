"""Tests for cost estimator, static review orchestrator, and Markdown reporter."""

from pathlib import Path

from arch_review.cost import estimate_stack_cost
from arch_review.parser import load_terraform_dir, parse_terraform_files
from arch_review.reporter import render_markdown
from arch_review.reviewer import review_stack

STACKS = Path(__file__).resolve().parent.parent / "eval/stacks"


def test_cost_estimate_overprovisioned():
    files = load_terraform_dir(STACKS / "03-overprovisioned-compute")
    est = estimate_stack_cost(parse_terraform_files(files))
    assert est.monthly_usd_low > 1000.0
    assert any(item["resource"] == "aws_instance.analytics" for item in est.line_items)


def test_static_review_and_markdown_render():
    files = load_terraform_dir(STACKS / "02-fragile-rds-backend")
    report = review_stack("02-fragile-rds-backend", files, mode="static")
    md = render_markdown(report)
    assert "# AWS Well-Architected Review: `02-fragile-rds-backend`" in md
    assert "```mermaid" in md
    assert "SEC-006" in md
