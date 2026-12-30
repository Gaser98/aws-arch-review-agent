"""Core review orchestrator combining Terraform parsing, static rules, diagramming, cost, and Bedrock."""

from __future__ import annotations

import time
from typing import Any

from arch_review.bedrock import invoke_bedrock_review
from arch_review.cost import estimate_stack_cost
from arch_review.diagram import generate_mermaid_diagram
from arch_review.models import Finding, PILLARS, ReviewReport
from arch_review.parser import parse_terraform_files
from arch_review.rules import run_static_checks

_SEV_PENALTY = {"CRITICAL": 25, "HIGH": 15, "MEDIUM": 8, "LOW": 3}

_TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "encryption": ("encrypt", "kms", "sse"),
    "backup": ("backup", "pitr", "snapshot"),
    "public": ("public", "0.0.0.0/0"),
    "multiaz": ("multi_az", "multi-az", "single-az", "failover"),
    "retention": ("retention",),
    "dlq": ("dlq", "dead letter", "dead_letter"),
    "imdsv2": ("imdsv2", "metadata", "http_tokens"),
}


def _topics_for(text: str) -> set[str]:
    low = text.lower()
    return {t for t, kws in _TOPIC_KEYWORDS.items() if any(k in low for k in kws)}


def _is_hallucinated_graviton(res_addr: str, text: str, stack_by_addr: dict[str, Any]) -> bool:
    low = text.lower()
    if "graviton" not in low and "arm64" not in low:
        return False
    res = stack_by_addr.get(res_addr)
    if not res:
        return False
    archs = str(res.attributes.get("architectures", "")).lower()
    inst_cls = str(res.attributes.get("instance_class", res.attributes.get("instance_type", ""))).lower()
    return "arm64" in archs or any(g in inst_cls for g in ("t4g", "m6g", "m7g", "c6g", "c7g", "r6g", "r7g"))

_SEV_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def _compute_static_pillar_scores(findings: list[Finding]) -> dict[str, int]:
    scores = {p: 100 for p in PILLARS}
    for f in findings:
        if f.pillar in scores:
            scores[f.pillar] = max(10, scores[f.pillar] - _SEV_PENALTY.get(f.severity.upper(), 5))
    return scores


def review_stack(
    stack_name: str,
    files: dict[str, str],
    mode: str = "hybrid",
    model_id: str | None = None,
    region: str | None = None,
) -> ReviewReport:
    """Run a full Well-Architected review over a dict of Terraform files."""
    t0 = time.perf_counter()
    parsed = parse_terraform_files(files)
    static_findings = run_static_checks(parsed)
    cost_est = estimate_stack_cost(parsed)
    diagram = generate_mermaid_diagram(parsed)

    findings: list[Finding] = list(static_findings)
    usage = None
    cost_notes = list(cost_est.notes)
    risk_notes: list[str] = []
    pillar_scores = _compute_static_pillar_scores(static_findings)
    executive_summary = (
        f"Static analysis of '{stack_name}' inspected {len(parsed.resources)} Terraform resources "
        f"and detected {len(static_findings)} deterministic Well-Architected findings."
    )

    if mode == "hybrid":
        llm_data, usage = invoke_bedrock_review(
            stack_name=stack_name,
            stack=parsed,
            static_findings=static_findings,
            cost_estimate=cost_est,
            model_id=model_id,
            region=region,
        )
        executive_summary = str(llm_data.get("executive_summary") or executive_summary)
        pillar_scores = llm_data.get("pillar_scores", pillar_scores)
        cost_notes = [str(n) for n in llm_data.get("cost_notes", [])] or cost_notes
        risk_notes = [str(n) for n in llm_data.get("risk_notes", [])]

        stack_by_addr = {r.address: r for r in parsed.resources}
        valid_addrs = set(stack_by_addr.keys()) | {"stack"}
        existing_keys = {(f.resource, f.title.lower()) for f in findings}
        static_topics_by_res: dict[str, set[str]] = {}
        for sf in static_findings:
            static_topics_by_res.setdefault(sf.resource, set()).update(_topics_for(f"{sf.title} {sf.reason}"))
        for idx, raw in enumerate(llm_data.get("additional_findings", []), start=1):
            if not isinstance(raw, dict):
                continue
            pillar = str(raw.get("pillar", "Operational Excellence"))
            if pillar not in PILLARS:
                pillar = "Operational Excellence"
            sev = str(raw.get("severity", "MEDIUM")).upper()
            if sev not in _SEV_ORDER:
                sev = "MEDIUM"
            res = str(raw.get("resource", "stack"))
            if res not in valid_addrs and "." not in res:
                res = "stack"
            title = str(raw.get("title", "Architectural recommendation")).strip()
            combined_text = f"{title} {raw.get('reason', '')} {raw.get('fix', '')}"
            if (res, title.lower()) in existing_keys:
                continue
            if _topics_for(combined_text) & static_topics_by_res.get(res, set()):
                continue
            if _is_hallucinated_graviton(res, combined_text, stack_by_addr):
                continue
            existing_keys.add((res, title.lower()))
            findings.append(
                Finding(
                    id=str(raw.get("id") or f"LLM-{idx:03d}"),
                    rule_id=None,
                    pillar=pillar,
                    severity=sev,
                    title=title,
                    resource=res,
                    file=str(raw.get("file", "main.tf")),
                    reason=str(raw.get("reason", "")),
                    fix=str(raw.get("fix", "")),
                    source="llm",
                )
            )
    else:
        if any(f.severity == "CRITICAL" for f in findings):
            risk_notes.append("Critical security or data-exposure findings require remediation before production deployment.")
        if not findings:
            risk_notes.append("No deterministic rule violations detected; run hybrid mode for deeper architectural review.")

    findings.sort(key=lambda f: (_SEV_ORDER.get(f.severity.upper(), 9), f.pillar, f.resource))
    total_ms = (time.perf_counter() - t0) * 1000.0

    return ReviewReport(
        stack_name=stack_name,
        mode=mode,
        executive_summary=executive_summary,
        resource_count=len(parsed.resources),
        pillar_scores=pillar_scores,
        findings=findings,
        cost_estimate=cost_est,
        cost_notes=cost_notes,
        risk_notes=risk_notes,
        mermaid_diagram=diagram,
        usage=usage,
        total_latency_ms=total_ms,
    )
