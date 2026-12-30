"""Rough deterministic monthly AWS cost estimator for common Terraform resources."""

from __future__ import annotations

from arch_review.models import CostEstimate, ParsedStack

# Approximate us-east-1 on-demand monthly USD rates (730 hrs/month)
_EC2_MONTHLY: dict[str, float] = {
    "t3.micro": 7.6,
    "t3.small": 15.2,
    "t3.medium": 30.4,
    "t3.large": 60.7,
    "m5.large": 70.1,
    "m5.xlarge": 140.2,
    "m5.4xlarge": 560.6,
    "m5.8xlarge": 1121.3,
    "c5.large": 62.1,
    "c5.9xlarge": 1116.9,
    "m6i.large": 70.1,
    "m7g.medium": 29.8,
}

_RDS_MONTHLY: dict[str, float] = {
    "db.t3.micro": 12.4,
    "db.t3.small": 24.8,
    "db.t3.medium": 49.6,
    "db.t4g.medium": 47.5,
    "db.m5.large": 124.8,
    "db.r5.large": 175.2,
    "db.r6g.large": 182.5,
}


def estimate_stack_cost(stack: ParsedStack) -> CostEstimate:
    """Estimate rough monthly USD cost range from parsed Terraform resources."""
    low = 0.0
    high = 0.0
    items: list[dict[str, object]] = []
    notes: list[str] = []

    for inst in stack.by_type("aws_instance"):
        itype = str(inst.attributes.get("instance_type", "t3.medium"))
        monthly = _EC2_MONTHLY.get(itype, 75.0)
        low += monthly
        high += monthly * 1.15
        items.append({"resource": inst.address, "detail": itype, "monthly_usd": round(monthly, 2)})

    for vol in stack.by_type("aws_ebs_volume"):
        size_gb = float(vol.attributes.get("size", 20) or 20)
        vtype = str(vol.attributes.get("type", "gp2")).lower()
        rate = 0.08 if vtype == "gp3" else 0.10
        monthly = size_gb * rate
        low += monthly
        high += monthly * 1.1
        items.append({"resource": vol.address, "detail": f"{int(size_gb)}GB {vtype}", "monthly_usd": round(monthly, 2)})

    for db in stack.by_type("aws_db_instance"):
        dclass = str(db.attributes.get("instance_class", "db.t3.medium"))
        base = _RDS_MONTHLY.get(dclass, 100.0)
        multi_az = str(db.attributes.get("multi_az", False)).lower() == "true"
        mult = 2.0 if multi_az else 1.0
        storage_gb = float(db.attributes.get("allocated_storage", 20) or 20)
        monthly = base * mult + storage_gb * 0.115 * mult
        low += monthly
        high += monthly * 1.2
        items.append(
            {
                "resource": db.address,
                "detail": f"{dclass} ({'Multi-AZ' if multi_az else 'Single-AZ'}, {int(storage_gb)}GB)",
                "monthly_usd": round(monthly, 2),
            }
        )

    for nat in stack.by_type("aws_nat_gateway"):
        low += 32.85
        high += 65.0
        items.append({"resource": nat.address, "detail": "NAT Gateway + data processing", "monthly_usd": 32.85})

    for lb in stack.by_type("aws_lb") + stack.by_type("aws_alb"):
        low += 16.4
        high += 35.0
        items.append({"resource": lb.address, "detail": "Load Balancer + LCU", "monthly_usd": 16.4})

    if stack.by_type("aws_s3_bucket") or stack.by_type("aws_lambda_function"):
        notes.append("Usage-based services (S3, Lambda, API Gateway, SQS, CloudWatch) vary with traffic and are estimated at baseline.")
        low += 1.0
        high += 15.0

    if not items:
        notes.append("Stack consists primarily of serverless or configuration resources with low idle cost.")

    return CostEstimate(
        monthly_usd_low=round(low, 2),
        monthly_usd_high=round(high, 2),
        line_items=items,
        notes=notes,
    )
