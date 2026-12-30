"""Deterministic AWS Well-Architected static analysis rules for Terraform."""

from __future__ import annotations

import json
import re
from typing import Any

from arch_review.models import Finding, ParsedResource, ParsedStack

_OVERSIZED_FAMILIES = re.compile(
    r"^[a-z0-9]+\.(4xlarge|8xlarge|9xlarge|12xlarge|16xlarge|24xlarge|32xlarge|metal)$"
)


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _is_true(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() == "true"
    return False


def _is_false_or_missing(attrs: dict[str, Any], key: str) -> bool:
    if key not in attrs or attrs[key] is None:
        return True
    return not _is_true(attrs[key])


def _is_dynamic_ref(val: Any) -> bool:
    if not isinstance(val, str):
        return False
    s = val.strip()
    return s.startswith("${") or "var." in s or "random_password." in s or "data." in s or "aws_secretsmanager" in s


def _bucket_referenced_by(bucket_res: ParsedResource, companion_resources: list[ParsedResource]) -> list[ParsedResource]:
    matches = []
    addr = bucket_res.address
    for comp in companion_resources:
        bucket_attr = str(comp.attributes.get("bucket", ""))
        if addr in bucket_attr or bucket_res.name in comp.references or addr in comp.references:
            matches.append(comp)
    return matches


def _check_security_groups(stack: ParsedStack) -> list[Finding]:
    findings: list[Finding] = []
    for sg in stack.by_type("aws_security_group"):
        for rule in _as_list(sg.attributes.get("ingress")):
            if not isinstance(rule, dict):
                continue
            cidrs = _as_list(rule.get("cidr_blocks")) + _as_list(rule.get("ipv6_cidr_blocks"))
            is_open = any(c in ("0.0.0.0/0", "::/0") for c in cidrs)
            if not is_open:
                continue
            from_p = int(rule.get("from_port", -1))
            to_p = int(rule.get("to_port", -1))
            proto = str(rule.get("protocol", "")).lower()
            covers_ssh = proto == "-1" or (from_p <= 22 <= to_p)
            covers_rdp = proto == "-1" or (from_p <= 3389 <= to_p)
            if covers_ssh or covers_rdp:
                ports = "/".join(p for p, hit in [("SSH:22", covers_ssh), ("RDP:3389", covers_rdp)] if hit)
                findings.append(
                    Finding(
                        id=f"SEC-001-{sg.name}",
                        rule_id="SEC-001",
                        pillar="Security",
                        severity="CRITICAL",
                        title=f"Security group allows unrestricted internet access to {ports}",
                        resource=sg.address,
                        file=sg.file,
                        reason=f"Ingress rule exposes {ports} to 0.0.0.0/0 or ::/0, allowing internet-wide brute-force and exploit attempts.",
                        fix="Restrict cidr_blocks to a corporate VPN CIDR or remove direct SSH/RDP ingress and use AWS Systems Manager Session Manager.",
                        source="static",
                    )
                )
                break
    return findings


def _check_s3_buckets(stack: ParsedStack) -> list[Finding]:
    findings: list[Finding] = []
    pabs = stack.by_type("aws_s3_bucket_public_access_block")
    encs = stack.by_type("aws_s3_bucket_server_side_encryption_configuration")
    acls = stack.by_type("aws_s3_bucket_acl")

    for bucket in stack.by_type("aws_s3_bucket"):
        bucket_pabs = _bucket_referenced_by(bucket, pabs)
        bucket_acls = _bucket_referenced_by(bucket, acls)
        public_acl = str(bucket.attributes.get("acl", "")).startswith("public") or any(
            str(a.attributes.get("acl", "")).startswith("public") for a in bucket_acls
        )
        pab_complete = False
        for pab in bucket_pabs:
            if all(
                _is_true(pab.attributes.get(k))
                for k in (
                    "block_public_acls",
                    "block_public_policy",
                    "ignore_public_acls",
                    "restrict_public_buckets",
                )
            ):
                pab_complete = True
                break

        if public_acl or not pab_complete:
            findings.append(
                Finding(
                    id=f"SEC-002-{bucket.name}",
                    rule_id="SEC-002",
                    pillar="Security",
                    severity="HIGH",
                    title="S3 bucket lacks complete Public Access Block or uses public ACL",
                    resource=bucket.address,
                    file=bucket.file,
                    reason="Without all four aws_s3_bucket_public_access_block settings enabled (or with a public ACL), bucket objects risk accidental public exposure.",
                    fix="Add an aws_s3_bucket_public_access_block resource with block_public_acls, block_public_policy, ignore_public_acls, and restrict_public_buckets set to true, and remove any public ACL.",
                    source="static",
                )
            )

        bucket_encs = _bucket_referenced_by(bucket, encs)
        has_inline_enc = "server_side_encryption_configuration" in bucket.attributes
        if not bucket_encs and not has_inline_enc:
            findings.append(
                Finding(
                    id=f"SEC-003-{bucket.name}",
                    rule_id="SEC-003",
                    pillar="Security",
                    severity="HIGH",
                    title="S3 bucket missing server-side encryption configuration",
                    resource=bucket.address,
                    file=bucket.file,
                    reason="No explicit aws_s3_bucket_server_side_encryption_configuration (SSE-S3 or SSE-KMS) is configured in Terraform.",
                    fix="Add an aws_s3_bucket_server_side_encryption_configuration resource enforcing aws:kms (or AES256) with bucket_key_enabled = true.",
                    source="static",
                )
            )
    return findings


def _check_ec2_and_ebs(stack: ParsedStack) -> list[Finding]:
    findings: list[Finding] = []
    asg_present = bool(stack.by_type("aws_autoscaling_group"))

    for vol in stack.by_type("aws_ebs_volume"):
        if _is_false_or_missing(vol.attributes, "encrypted"):
            findings.append(
                Finding(
                    id=f"SEC-004-{vol.name}",
                    rule_id="SEC-004",
                    pillar="Security",
                    severity="HIGH",
                    title="EBS volume is not encrypted at rest",
                    resource=vol.address,
                    file=vol.file,
                    reason="encrypted is false or omitted on aws_ebs_volume, leaving block storage unencrypted.",
                    fix="Set encrypted = true (and optionally kms_key_id) on the aws_ebs_volume resource.",
                    source="static",
                )
            )
        if str(vol.attributes.get("type", "")).lower() == "gp2":
            findings.append(
                Finding(
                    id=f"PERF-001-{vol.name}",
                    rule_id="PERF-001",
                    pillar="Performance Efficiency",
                    severity="MEDIUM",
                    title="Legacy gp2 EBS volume type used instead of gp3",
                    resource=vol.address,
                    file=vol.file,
                    reason="gp2 couples IOPS to volume size and costs ~20% more per GB than gp3 while providing lower baseline performance.",
                    fix="Change volume type from \"gp2\" to \"gp3\" for better baseline IOPS (3,000) and lower cost.",
                    source="static",
                )
            )

    for inst in stack.by_type("aws_instance"):
        rbds = _as_list(inst.attributes.get("root_block_device"))
        if not rbds or any(_is_false_or_missing(r, "encrypted") for r in rbds if isinstance(r, dict)):
            findings.append(
                Finding(
                    id=f"SEC-004-{inst.name}",
                    rule_id="SEC-004",
                    pillar="Security",
                    severity="HIGH",
                    title="EC2 instance root EBS volume is not encrypted",
                    resource=inst.address,
                    file=inst.file,
                    reason="root_block_device does not set encrypted = true, leaving OS and local app data unencrypted at rest.",
                    fix="Add root_block_device { encrypted = true, volume_type = \"gp3\" } to the aws_instance resource.",
                    source="static",
                )
            )
        for rbd in rbds:
            if isinstance(rbd, dict) and str(rbd.get("volume_type", "")).lower() == "gp2":
                findings.append(
                    Finding(
                        id=f"PERF-001-{inst.name}",
                        rule_id="PERF-001",
                        pillar="Performance Efficiency",
                        severity="MEDIUM",
                        title="EC2 root volume uses legacy gp2 instead of gp3",
                        resource=inst.address,
                        file=inst.file,
                        reason="gp2 volumes are ~20% more expensive per GB than gp3 and tie IOPS to disk size.",
                        fix="Set volume_type = \"gp3\" in root_block_device.",
                        source="static",
                    )
                )

        meta_opts = _as_list(inst.attributes.get("metadata_options"))
        imdsv2_enforced = any(
            isinstance(m, dict) and str(m.get("http_tokens", "")).lower() == "required"
            for m in meta_opts
        )
        if not imdsv2_enforced:
            findings.append(
                Finding(
                    id=f"SEC-005-{inst.name}",
                    rule_id="SEC-005",
                    pillar="Security",
                    severity="HIGH",
                    title="EC2 instance does not enforce IMDSv2",
                    resource=inst.address,
                    file=inst.file,
                    reason="metadata_options.http_tokens is not set to \"required\", exposing instance IAM credentials to SSRF attacks via IMDSv1.",
                    fix="Add metadata_options { http_tokens = \"required\", http_endpoint = \"enabled\" }.",
                    source="static",
                )
            )

        itype = str(inst.attributes.get("instance_type", "")).lower()
        if _OVERSIZED_FAMILIES.match(itype) and not asg_present:
            findings.append(
                Finding(
                    id=f"COST-001-{inst.name}",
                    rule_id="COST-001",
                    pillar="Cost Optimization",
                    severity="HIGH",
                    title=f"Potentially over-sized standalone EC2 instance ({itype})",
                    resource=inst.address,
                    file=inst.file,
                    reason=f"Standalone instance type {itype} incurs high fixed hourly compute spend without Auto Scaling elasticity.",
                    fix="Right-size based on CPU/memory utilization (e.g., t3/m6i/m7g medium-xlarge) and place behind an Auto Scaling Group.",
                    source="static",
                )
            )

    return findings


def _check_rds(stack: ParsedStack) -> list[Finding]:
    findings: list[Finding] = []
    for db in stack.by_type("aws_db_instance"):
        attrs = db.attributes
        if _is_true(attrs.get("publicly_accessible")):
            findings.append(
                Finding(
                    id=f"SEC-006-{db.name}",
                    rule_id="SEC-006",
                    pillar="Security",
                    severity="CRITICAL",
                    title="RDS database instance is publicly accessible",
                    resource=db.address,
                    file=db.file,
                    reason="publicly_accessible = true assigns a public IP to the database, exposing it to direct internet attacks.",
                    fix="Set publicly_accessible = false and deploy the DB subnet group exclusively in private subnets.",
                    source="static",
                )
            )

        if _is_false_or_missing(attrs, "storage_encrypted"):
            findings.append(
                Finding(
                    id=f"SEC-007-{db.name}",
                    rule_id="SEC-007",
                    pillar="Security",
                    severity="HIGH",
                    title="RDS database storage is not encrypted at rest",
                    resource=db.address,
                    file=db.file,
                    reason="storage_encrypted is false or omitted, leaving database files, snapshots, and read replicas unencrypted.",
                    fix="Set storage_encrypted = true (with a customer-managed KMS key for regulated workloads).",
                    source="static",
                )
            )

        pwd = attrs.get("password")
        if isinstance(pwd, str) and pwd.strip() and not _is_dynamic_ref(pwd):
            findings.append(
                Finding(
                    id=f"SEC-008-{db.name}",
                    rule_id="SEC-008",
                    pillar="Security",
                    severity="CRITICAL",
                    title="Hardcoded RDS database password in Terraform configuration",
                    resource=db.address,
                    file=db.file,
                    reason="A literal string password is committed in Terraform source, risking credential leakage in VCS and state.",
                    fix="Enable manage_master_user_password = true (AWS Secrets Manager) or pass a sensitive variable sourced from Secrets Manager.",
                    source="static",
                )
            )

        if _is_false_or_missing(attrs, "multi_az"):
            findings.append(
                Finding(
                    id=f"REL-001-{db.name}",
                    rule_id="REL-001",
                    pillar="Reliability",
                    severity="HIGH",
                    title="RDS instance is Single-AZ (no automatic failover)",
                    resource=db.address,
                    file=db.file,
                    reason="multi_az is false or omitted, making the database a single point of failure during AZ outages or maintenance.",
                    fix="Set multi_az = true for production databases to enable synchronous standby replication and automatic failover.",
                    source="static",
                )
            )

        backup_ret = attrs.get("backup_retention_period")
        if backup_ret is None or (isinstance(backup_ret, (int, float)) and int(backup_ret) == 0):
            findings.append(
                Finding(
                    id=f"REL-002-{db.name}",
                    rule_id="REL-002",
                    pillar="Reliability",
                    severity="HIGH",
                    title="RDS automated backups are disabled",
                    resource=db.address,
                    file=db.file,
                    reason="backup_retention_period is 0 or omitted, preventing point-in-time recovery (PITR) after data corruption or accidental deletion.",
                    fix="Set backup_retention_period = 7 (or higher per RPO requirements).",
                    source="static",
                )
            )

        if _is_false_or_missing(attrs, "deletion_protection"):
            findings.append(
                Finding(
                    id=f"REL-003-{db.name}",
                    rule_id="REL-003",
                    pillar="Reliability",
                    severity="MEDIUM",
                    title="RDS deletion protection is disabled",
                    resource=db.address,
                    file=db.file,
                    reason="deletion_protection is false or omitted, allowing accidental Terraform destroy or console deletion of the database.",
                    fix="Set deletion_protection = true for production RDS instances.",
                    source="static",
                )
            )
    return findings


def _check_iam(stack: ParsedStack) -> list[Finding]:
    findings: list[Finding] = []
    for res in stack.by_type("aws_iam_policy") + stack.by_type("aws_iam_role_policy"):
        raw = res.attributes.get("policy", "")
        text = json.dumps(raw) if not isinstance(raw, str) else raw
        has_wild_action = bool(re.search(r'["\x27]?Action["\x27]?\s*[:=]\s*\[?\s*["\x27]\*["\x27]\s*\]?', text))
        has_wild_resource = bool(re.search(r'["\x27]?Resource["\x27]?\s*[:=]\s*\[?\s*["\x27]\*["\x27]\s*\]?', text))
        if has_wild_action and has_wild_resource:
            findings.append(
                Finding(
                    id=f"SEC-009-{res.name}",
                    rule_id="SEC-009",
                    pillar="Security",
                    severity="CRITICAL",
                    title="IAM policy grants wildcard administrative privileges (*:*)",
                    resource=res.address,
                    file=res.file,
                    reason="Policy allows Action '*' on Resource '*', violating least privilege and maximizing blast radius if credentials are compromised.",
                    fix="Scope Action to only required API calls and Resource to specific ARNs.",
                    source="static",
                )
            )
    return findings


def _check_serverless_and_messaging(stack: ParsedStack) -> list[Finding]:
    findings: list[Finding] = []
    for q in stack.by_type("aws_sqs_queue"):
        if not q.attributes.get("kms_master_key_id") and not _is_true(q.attributes.get("sqs_managed_sse_enabled")):
            findings.append(
                Finding(
                    id=f"SEC-010-{q.name}",
                    rule_id="SEC-010",
                    pillar="Security",
                    severity="MEDIUM",
                    title="SQS queue missing KMS or SSE encryption configuration",
                    resource=q.address,
                    file=q.file,
                    reason="Neither kms_master_key_id nor sqs_managed_sse_enabled is explicitly configured.",
                    fix="Set kms_master_key_id = \"alias/aws/sqs\" (or a customer-managed KMS key ARN).",
                    source="static",
                )
            )
    for t in stack.by_type("aws_sns_topic"):
        if not t.attributes.get("kms_master_key_id"):
            findings.append(
                Finding(
                    id=f"SEC-010-{t.name}",
                    rule_id="SEC-010",
                    pillar="Security",
                    severity="MEDIUM",
                    title="SNS topic missing KMS encryption",
                    resource=t.address,
                    file=t.file,
                    reason="kms_master_key_id is not set on aws_sns_topic, leaving messages unencrypted at rest.",
                    fix="Set kms_master_key_id = \"alias/aws/sns\" (or a CMK ARN).",
                    source="static",
                )
            )
    for fn in stack.by_type("aws_lambda_function"):
        if not fn.attributes.get("dead_letter_config"):
            findings.append(
                Finding(
                    id=f"REL-004-{fn.name}",
                    rule_id="REL-004",
                    pillar="Reliability",
                    severity="MEDIUM",
                    title="Lambda function missing Dead Letter Queue (DLQ)",
                    resource=fn.address,
                    file=fn.file,
                    reason="Without dead_letter_config (or async event destinations), failed asynchronous invocations are silently dropped.",
                    fix="Add dead_letter_config { target_arn = aws_sqs_queue.dlq.arn } or configure aws_lambda_function_event_invoke_config.",
                    source="static",
                )
            )
    return findings


def _check_observability(stack: ParsedStack) -> list[Finding]:
    findings: list[Finding] = []
    for lg in stack.by_type("aws_cloudwatch_log_group"):
        if not lg.attributes.get("retention_in_days"):
            findings.append(
                Finding(
                    id=f"OPS-001-{lg.name}",
                    rule_id="OPS-001",
                    pillar="Operational Excellence",
                    severity="MEDIUM",
                    title="CloudWatch Log Group has no retention policy (never expires)",
                    resource=lg.address,
                    file=lg.file,
                    reason="Omitting retention_in_days retains logs indefinitely, causing unbounded CloudWatch storage cost and compliance drift.",
                    fix="Set retention_in_days (e.g. 14, 30, or 90) appropriate to operational and audit needs.",
                    source="static",
                )
            )

    flow_logs = stack.by_type("aws_flow_log")
    for vpc in stack.by_type("aws_vpc"):
        has_fl = any(
            vpc.address in str(fl.attributes.get("vpc_id", "")) or vpc.address in fl.references
            for fl in flow_logs
        )
        if not has_fl:
            findings.append(
                Finding(
                    id=f"OPS-002-{vpc.name}",
                    rule_id="OPS-002",
                    pillar="Operational Excellence",
                    severity="MEDIUM",
                    title="VPC does not have VPC Flow Logs enabled",
                    resource=vpc.address,
                    file=vpc.file,
                    reason="No aws_flow_log resource is attached to this VPC, limiting network troubleshooting and security incident forensics.",
                    fix="Add an aws_flow_log resource sending traffic logs to CloudWatch Logs or an encrypted S3 bucket.",
                    source="static",
                )
            )
    return findings


def run_static_checks(stack: ParsedStack) -> list[Finding]:
    """Run all deterministic Well-Architected static checks against a ParsedStack."""
    findings: list[Finding] = []
    findings.extend(_check_security_groups(stack))
    findings.extend(_check_s3_buckets(stack))
    findings.extend(_check_ec2_and_ebs(stack))
    findings.extend(_check_rds(stack))
    findings.extend(_check_iam(stack))
    findings.extend(_check_serverless_and_messaging(stack))
    findings.extend(_check_observability(stack))
    return findings
