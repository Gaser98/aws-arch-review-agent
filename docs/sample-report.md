# AWS Well-Architected Review: `01-insecure-web-app`

**Mode:** `hybrid` | **Resources:** 6 | **Findings:** 7 (CRITICAL: 1, HIGH: 5, MEDIUM: 1, LOW: 0) | **Latency:** 11560 ms
**Model:** `us.amazon.nova-pro-v1:0` | **Tokens:** 1696 in / 368 out | **Est. LLM Cost:** $0.00253
**S3 Report Artifact:** `s3://aws-arch-review-agent-<suffix>-reports/reports/20261230T211755Z-01-insecure-web-app-6fb9570a.md`

## Executive Summary

The architecture of the '01-insecure-web-app' stack is fundamentally insecure and lacks critical reliability and operational features. Immediate security hardening, encryption, and reliability improvements are top priorities.

## Well-Architected Pillar Scores

| Pillar | Score |
| --- | ---: |
| Operational Excellence | 30/100 |
| Security | 20/100 |
| Reliability | 30/100 |
| Performance Efficiency | 50/100 |
| Cost Optimization | 50/100 |
| Sustainability | 50/100 |

## Architecture Diagram

```mermaid
flowchart TB
  subgraph network["Networking"]
    aws_vpc_main["vpc: main"]
    aws_subnet_public["subnet: public"]
    aws_security_group_web_sg["security_group: web_sg"]
  end
  subgraph compute["Compute & Serverless"]
    aws_instance_web["instance: web"]
  end
  subgraph data["Data & Storage"]
    aws_s3_bucket_assets["s3_bucket: assets"]
  end
  aws_instance_web --> aws_security_group_web_sg
  aws_instance_web --> aws_subnet_public
  aws_security_group_web_sg --> aws_vpc_main
  aws_subnet_public --> aws_vpc_main
```

## Findings

| Severity | Pillar | Resource | File | Source | Finding |
| --- | --- | --- | --- | --- | --- |
| **CRITICAL** | Security | `aws_security_group.web_sg` | `main.tf` | `SEC-001` | Security group allows unrestricted internet access to SSH:22 |
| **HIGH** | Reliability | `aws_instance.web` | `main.tf` | `llm` | Standalone EC2 instance lacks Auto Scaling or load balancing |
| **HIGH** | Security | `aws_instance.web` | `main.tf` | `SEC-004` | EC2 instance root EBS volume is not encrypted |
| **HIGH** | Security | `aws_instance.web` | `main.tf` | `SEC-005` | EC2 instance does not enforce IMDSv2 |
| **HIGH** | Security | `aws_s3_bucket.assets` | `main.tf` | `SEC-002` | S3 bucket lacks complete Public Access Block or uses public ACL |
| **HIGH** | Security | `aws_s3_bucket.assets` | `main.tf` | `SEC-003` | S3 bucket missing server-side encryption configuration |
| **MEDIUM** | Operational Excellence | `aws_vpc.main` | `main.tf` | `OPS-002` | VPC does not have VPC Flow Logs enabled |

### Remediation Details

- **[CRITICAL] Security group allows unrestricted internet access to SSH:22** (`aws_security_group.web_sg` in `main.tf`, pillar: Security, source: `SEC-001`)
  - **Why:** Ingress rule exposes SSH:22 to 0.0.0.0/0 or ::/0, allowing internet-wide brute-force and exploit attempts.
  - **Fix:** Restrict cidr_blocks to a corporate VPN CIDR or remove direct SSH/RDP ingress and use AWS Systems Manager Session Manager.
- **[HIGH] Standalone EC2 instance lacks Auto Scaling or load balancing** (`aws_instance.web` in `main.tf`, pillar: Reliability, source: `llm`)
  - **Why:** The stack deploys a single EC2 instance without Auto Scaling or load balancing, making it vulnerable to availability issues.
  - **Fix:** Implement an Auto Scaling group or integrate with a load balancer to ensure high availability.
- **[HIGH] EC2 instance root EBS volume is not encrypted** (`aws_instance.web` in `main.tf`, pillar: Security, source: `SEC-004`)
  - **Why:** root_block_device does not set encrypted = true, leaving OS and local app data unencrypted at rest.
  - **Fix:** Add root_block_device { encrypted = true, volume_type = "gp3" } to the aws_instance resource.
- **[HIGH] EC2 instance does not enforce IMDSv2** (`aws_instance.web` in `main.tf`, pillar: Security, source: `SEC-005`)
  - **Why:** metadata_options.http_tokens is not set to "required", exposing instance IAM credentials to SSRF attacks via IMDSv1.
  - **Fix:** Add metadata_options { http_tokens = "required", http_endpoint = "enabled" }.
- **[HIGH] S3 bucket lacks complete Public Access Block or uses public ACL** (`aws_s3_bucket.assets` in `main.tf`, pillar: Security, source: `SEC-002`)
  - **Why:** Without all four aws_s3_bucket_public_access_block settings enabled (or with a public ACL), bucket objects risk accidental public exposure.
  - **Fix:** Add an aws_s3_bucket_public_access_block resource with block_public_acls, block_public_policy, ignore_public_acls, and restrict_public_buckets set to true, and remove any public ACL.
- **[HIGH] S3 bucket missing server-side encryption configuration** (`aws_s3_bucket.assets` in `main.tf`, pillar: Security, source: `SEC-003`)
  - **Why:** No explicit aws_s3_bucket_server_side_encryption_configuration (SSE-S3 or SSE-KMS) is configured in Terraform.
  - **Fix:** Add an aws_s3_bucket_server_side_encryption_configuration resource enforcing aws:kms (or AES256) with bucket_key_enabled = true.
- **[MEDIUM] VPC does not have VPC Flow Logs enabled** (`aws_vpc.main` in `main.tf`, pillar: Operational Excellence, source: `OPS-002`)
  - **Why:** No aws_flow_log resource is attached to this VPC, limiting network troubleshooting and security incident forensics.
  - **Fix:** Add an aws_flow_log resource sending traffic logs to CloudWatch Logs or an encrypted S3 bucket.

## Cost & Risk Notes

**Rough Monthly Infrastructure Estimate:** $31.40 – $49.96/month (us-east-1 on-demand baseline)

| Resource | Sizing | Est. Monthly USD |
| --- | --- | ---: |
| `aws_instance.web` | t3.medium | $30.40 |

**Cost Notes:**
- The current cost estimate is moderate, but the lack of Auto Scaling may lead to underutilization or over-provisioning.
- Adding Auto Scaling and load balancing could slightly increase costs but would improve reliability and potentially optimize resource usage.

**Risk Notes:**
- The security group allows unrestricted SSH access from the internet, posing a significant security risk.
- The S3 bucket is publicly accessible and lacks encryption, which could lead to data breaches.
- The EC2 instance's root volume is not encrypted, which is a security vulnerability.
