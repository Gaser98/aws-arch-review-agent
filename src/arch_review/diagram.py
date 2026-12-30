"""Generate deterministic Mermaid architecture diagrams from parsed Terraform stacks."""

from __future__ import annotations

import re

from arch_review.models import ParsedStack

_GROUPS: dict[str, tuple[str, list[str]]] = {
    "edge": ("Edge & API", ["aws_apigateway", "aws_api_gateway", "aws_lb", "aws_alb", "aws_cloudfront"]),
    "network": ("Networking", ["aws_vpc", "aws_subnet", "aws_security_group", "aws_internet_gateway", "aws_nat_gateway", "aws_flow_log"]),
    "compute": ("Compute & Serverless", ["aws_instance", "aws_lambda_function", "aws_autoscaling", "aws_ecs", "aws_eks"]),
    "data": ("Data & Storage", ["aws_s3_bucket", "aws_db_instance", "aws_dynamodb", "aws_ebs_volume", "aws_rds"]),
    "messaging": ("Messaging & Observability", ["aws_sqs_queue", "aws_sns_topic", "aws_cloudwatch"]),
    "security": ("IAM & Security", ["aws_iam_", "aws_kms_"]),
}

# Skip noisy companion resources as standalone boxes when parent exists
_SKIP_TYPES = {
    "aws_s3_bucket_public_access_block",
    "aws_s3_bucket_server_side_encryption_configuration",
    "aws_s3_bucket_acl",
    "aws_s3_bucket_versioning",
    "aws_s3_bucket_lifecycle_configuration",
    "aws_iam_role_policy_attachment",
    "aws_route_table_association",
    "aws_db_subnet_group",
}


def _node_id(address: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", address)


def _group_for(rtype: str) -> str:
    for gid, (_, prefixes) in _GROUPS.items():
        if any(rtype.startswith(p) for p in prefixes):
            return gid
    return "other"


def generate_mermaid_diagram(stack: ParsedStack) -> str:
    """Build a valid Mermaid flowchart TB diagram representing the Terraform resources and links."""
    visible = [r for r in stack.resources if r.resource_type not in _SKIP_TYPES]
    if not visible:
        return "flowchart TB\n  empty[No Terraform resources detected]"

    visible_addrs = {r.address for r in visible}
    grouped: dict[str, list[tuple[str, str]]] = {}
    for res in visible:
        gid = _group_for(res.resource_type)
        short_type = res.resource_type.replace("aws_", "")
        label = f"{short_type}: {res.name}"
        grouped.setdefault(gid, []).append((_node_id(res.address), label))

    lines = ["flowchart TB"]
    order = ["edge", "network", "compute", "data", "messaging", "security", "other"]
    for gid in order:
        nodes = grouped.get(gid)
        if not nodes:
            continue
        title = _GROUPS[gid][0] if gid in _GROUPS else "Other Resources"
        lines.append(f"  subgraph {gid}[\"{title}\"]")
        for nid, label in nodes:
            lines.append(f'    {nid}["{label}"]')
        lines.append("  end")

    edges: set[tuple[str, str]] = set()
    for res in visible:
        src = _node_id(res.address)
        for ref in res.references:
            if ref in visible_addrs and ref != res.address:
                edges.add((src, _node_id(ref)))

    for src, dst in sorted(edges):
        lines.append(f"  {src} --> {dst}")

    return "\n".join(lines)
