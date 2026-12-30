"""Render ReviewReport objects to Markdown for humans, PR comments, and S3 artifacts."""

from __future__ import annotations

from arch_review.models import PILLARS, ReviewReport


def render_markdown(report: ReviewReport) -> str:
    """Format a ReviewReport as clean, readable Markdown with Mermaid diagram."""
    counts = report.severity_counts()
    lines: list[str] = [
        f"# AWS Well-Architected Review: `{report.stack_name}`",
        "",
        f"**Mode:** `{report.mode}` | **Resources:** {report.resource_count} | "
        f"**Findings:** {len(report.findings)} "
        f"(CRITICAL: {counts['CRITICAL']}, HIGH: {counts['HIGH']}, MEDIUM: {counts['MEDIUM']}, LOW: {counts['LOW']}) | "
        f"**Latency:** {report.total_latency_ms:.0f} ms",
    ]
    if report.usage:
        lines.append(
            f"**Model:** `{report.usage.model_id}` | "
            f"**Tokens:** {report.usage.input_tokens} in / {report.usage.output_tokens} out | "
            f"**Est. LLM Cost:** ${report.usage.estimated_cost_usd:.5f}"
        )
    if report.report_s3_uri:
        lines.append(f"**S3 Report Artifact:** `{report.report_s3_uri}`")

    lines.extend(["", "## Executive Summary", "", report.executive_summary, ""])

    lines.extend(["## Well-Architected Pillar Scores", "", "| Pillar | Score |", "| --- | ---: |"])
    for p in PILLARS:
        lines.append(f"| {p} | {report.pillar_scores.get(p, 0)}/100 |")

    lines.extend(["", "## Architecture Diagram", "", "```mermaid", report.mermaid_diagram, "```", ""])

    lines.extend(["## Findings", ""])
    if not report.findings:
        lines.append("No material Well-Architected issues detected.")
    else:
        lines.append("| Severity | Pillar | Resource | File | Source | Finding |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for f in report.findings:
            src_label = f.rule_id or f.source
            lines.append(f"| **{f.severity}** | {f.pillar} | `{f.resource}` | `{f.file}` | `{src_label}` | {f.title} |")
        lines.append("")
        lines.append("### Remediation Details")
        lines.append("")
        for f in report.findings:
            src_label = f.rule_id or f.source
            lines.append(f"- **[{f.severity}] {f.title}** (`{f.resource}` in `{f.file}`, pillar: {f.pillar}, source: `{src_label}`)")
            lines.append(f"  - **Why:** {f.reason}")
            lines.append(f"  - **Fix:** {f.fix}")

    lines.extend(
        [
            "",
            "## Cost & Risk Notes",
            "",
            f"**Rough Monthly Infrastructure Estimate:** ${report.cost_estimate.monthly_usd_low:.2f} – ${report.cost_estimate.monthly_usd_high:.2f}/month (us-east-1 on-demand baseline)",
            "",
        ]
    )
    if report.cost_estimate.line_items:
        lines.append("| Resource | Sizing | Est. Monthly USD |")
        lines.append("| --- | --- | ---: |")
        for item in report.cost_estimate.line_items:
            lines.append(f"| `{item['resource']}` | {item['detail']} | ${item['monthly_usd']:.2f} |")
        lines.append("")

    if report.cost_notes:
        lines.append("**Cost Notes:**")
        for n in report.cost_notes:
            lines.append(f"- {n}")
        lines.append("")

    if report.risk_notes:
        lines.append("**Risk Notes:**")
        for n in report.risk_notes:
            lines.append(f"- {n}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"
