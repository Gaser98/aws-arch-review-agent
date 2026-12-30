"""Tests for deterministic Well-Architected static analysis rules."""

from pathlib import Path

from arch_review.parser import load_terraform_dir, parse_terraform_files
from arch_review.rules import run_static_checks

STACKS = Path(__file__).resolve().parent.parent / "eval/stacks"


def _rules_for(stack_name: str) -> set[str]:
    files = load_terraform_dir(STACKS / stack_name)
    parsed = parse_terraform_files(files)
    return {f.rule_id for f in run_static_checks(parsed) if f.rule_id}


def test_insecure_web_app_rules():
    rules = _rules_for("01-insecure-web-app")
    assert {"SEC-001", "SEC-002", "SEC-003", "SEC-004", "SEC-005", "OPS-002"}.issubset(rules)


def test_fragile_rds_rules():
    rules = _rules_for("02-fragile-rds-backend")
    assert {"SEC-006", "SEC-007", "SEC-008", "REL-001", "REL-002", "REL-003"}.issubset(rules)


def test_overprovisioned_compute_rules():
    rules = _rules_for("03-overprovisioned-compute")
    assert {"COST-001", "PERF-001", "SEC-004", "OPS-001"}.issubset(rules)


def test_iam_and_serverless_rules():
    rules = _rules_for("04-iam-and-serverless-risks")
    assert {"SEC-009", "REL-004", "SEC-010"}.issubset(rules)


def test_well_architected_baseline_zero_findings():
    rules = _rules_for("05-well-architected-baseline")
    assert rules == set()
