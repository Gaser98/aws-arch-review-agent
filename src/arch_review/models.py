"""Data models for the AWS Architecture Review Agent."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

PILLARS = [
    "Operational Excellence",
    "Security",
    "Reliability",
    "Performance Efficiency",
    "Cost Optimization",
    "Sustainability",
]

SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]


@dataclass
class ParsedResource:
    resource_type: str
    name: str
    file: str
    attributes: dict[str, Any]
    references: list[str] = field(default_factory=list)

    @property
    def address(self) -> str:
        return f"{self.resource_type}.{self.name}"


@dataclass
class ParsedStack:
    resources: list[ParsedResource] = field(default_factory=list)
    data_sources: list[ParsedResource] = field(default_factory=list)
    variables: list[str] = field(default_factory=list)
    modules: list[dict[str, Any]] = field(default_factory=list)
    files: dict[str, str] = field(default_factory=dict)
    parse_errors: list[str] = field(default_factory=list)

    def by_type(self, resource_type: str) -> list[ParsedResource]:
        return [r for r in self.resources if r.resource_type == resource_type]


@dataclass
class Finding:
    id: str
    pillar: str
    severity: str
    title: str
    resource: str
    file: str
    reason: str
    fix: str
    source: str = "static"  # "static" | "hybrid" | "llm"
    rule_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CostEstimate:
    monthly_usd_low: float
    monthly_usd_high: float
    line_items: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LLMUsage:
    model_id: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    latency_ms: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ReviewReport:
    stack_name: str
    mode: str  # "hybrid" | "static"
    executive_summary: str
    resource_count: int
    pillar_scores: dict[str, int]
    findings: list[Finding]
    cost_estimate: CostEstimate
    cost_notes: list[str]
    risk_notes: list[str]
    mermaid_diagram: str
    usage: LLMUsage | None = None
    total_latency_ms: float = 0.0
    report_s3_uri: str | None = None

    def severity_counts(self) -> dict[str, int]:
        counts = {s: 0 for s in SEVERITIES}
        for f in self.findings:
            sev = f.severity.upper()
            if sev in counts:
                counts[sev] += 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "stack_name": self.stack_name,
            "mode": self.mode,
            "executive_summary": self.executive_summary,
            "resource_count": self.resource_count,
            "severity_counts": self.severity_counts(),
            "pillar_scores": self.pillar_scores,
            "findings": [f.to_dict() for f in self.findings],
            "cost_estimate": self.cost_estimate.to_dict(),
            "cost_notes": self.cost_notes,
            "risk_notes": self.risk_notes,
            "mermaid_diagram": self.mermaid_diagram,
            "usage": self.usage.to_dict() if self.usage else None,
            "total_latency_ms": round(self.total_latency_ms, 1),
            "report_s3_uri": self.report_s3_uri,
        }
