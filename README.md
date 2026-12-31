# AWS Architecture Review Agent

An AI-assisted **AWS Well-Architected Framework** review agent for Terraform stacks. It combines deterministic HCL2 static analysis with grounded Amazon Bedrock reasoning, rough monthly cost estimation, and auto-generated Mermaid architecture diagrams—usable as a local/CI CLI and deployable as a lightweight serverless AWS service.

## Problem & Who It's For

In cloud consulting, DevOps, and Forward Deployed Engineering engagements, teams ship Terraform faster than senior architects can review it. Pure static scanners (like `tfsec` or `checkov`) catch single-resource misconfigurations reliably but miss cross-resource architectural context and produce noisy, unprioritized lists. Pure LLM reviews give fluent advice but hallucinate resource attributes and miss deterministic compliance checks.

This tool bridges both:
- **Deterministic static engine (18 rules)** inspects parsed HCL2 resources for hard security, reliability, cost, performance, and operational defects with zero false positives.
- **Grounded Bedrock LLM layer (`us.amazon.nova-pro-v1:0`)** receives the parsed resource inventory, raw `.tf` files, deterministic findings, and rough cost baseline to synthesize consulting-grade executive summaries, pillar scores, cost/risk notes, and cross-resource architectural recommendations—protected by post-LLM deduplication and attribute fact-checking guardrails.
- **Deterministic Mermaid diagram generator** builds an accurate architecture diagram directly from parsed Terraform resources and reference edges.

## Architecture

```mermaid
flowchart LR
  Dev["Developer / CI PR"] --> CLI["arch-review CLI"]
  CLI -->|"--mode remote"| APIGW["API Gateway HTTP API v2"]
  CLI -->|"--mode local / static"| Engine["Local Review Engine"]

  subgraph AWS["AWS Serverless Service (us-east-1)"]
    APIGW --> Lambda["Lambda (Python 3.12, arm64)"]
    Lambda --> Parser["HCL2 Parser + 18 Static Rules + Cost + Mermaid"]
    Parser --> Bedrock["Amazon Bedrock Converse\n(us.amazon.nova-pro-v1:0)"]
    Bedrock --> Guard["Dedup & Attribute\nFact-Check Guardrails"]
    Guard --> S3["S3 Reports Bucket\n(.json + .md, 30d lifecycle)"]
    Lambda --> CW["CloudWatch Logs (7d retention)"]
  end
```

## Design Decisions & Trade-Offs

1. **Hybrid static + LLM instead of LLM-only:** Deterministic rules guarantee 100% recall on critical misconfigurations (open SSH, public RDS, hardcoded passwords, `*:*` IAM) at ~10 ms and $0 cost. Bedrock adds architectural synthesis (S3 lifecycle policies, Lambda X-Ray tracing, API Gateway access logging/throttling, Auto Scaling context) and executive framing.
2. **Additive LLM prompting + deterministic guardrails:** Rather than asking the LLM to re-emit static findings, the prompt passes static findings as already-detected context and asks only for *additional* material architectural findings, pillar scores, and cost/risk notes. Post-processing in `src/arch_review/reviewer.py` deduplicates overlapping resource/topic findings and filters hallucinated recommendations (e.g., recommending Graviton on an `arm64` Lambda or `db.t4g.*` RDS instance).
3. **Model choice (`us.amazon.nova-pro-v1:0`):** Tested `us.anthropic.claude-haiku-4-5-20251001-v1:0` and `us.amazon.nova-pro-v1:0` in `us-east-1`. On accounts without a submitted Anthropic Marketplace use-case form, Lambda IAM calls to Claude return `ResourceNotFoundException`, whereas first-party Amazon Nova Pro invokes out of the box at lower token cost ($0.80/1M input, $3.20/1M output). The model is configurable via `BEDROCK_MODEL_ID`.
4. **Deterministic Mermaid diagrams:** Generating diagrams from parsed HCL2 resources and reference edges guarantees valid syntax and 100% fidelity to the Terraform code, avoiding LLM diagram hallucinations.
5. **Serverless footprint:** API Gateway HTTP API v2 + ARM64 Lambda + S3 with 7-day log retention and 30-day report expiration keeps idle cost at $0 and total evaluation spend under $0.05.

## Quickstart

### Prerequisites
- Python 3.11+ (`uv` or `pip`)
- Terraform >= 1.6 and AWS CLI v2 (only needed for AWS deployment / Bedrock calls)
- AWS credentials configured in environment (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION=us-east-1`)

### 1. Local Install & Unit Tests
```bash
uv venv .venv --python 3.13
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/pytest -v
```

### 2. Run Locally (Static-Only, No AWS Required)
```bash
.venv/bin/arch-review eval/stacks/01-insecure-web-app --mode static --format markdown
```

### 3. Deploy to AWS (`us-east-1`)
```bash
./scripts/build_lambda.sh
cd infra
terraform init
terraform apply -auto-approve
export API_URL=$(terraform output -raw api_endpoint)
curl -sS "${API_URL%/}/health"
```

### 4. Run CLI Against Deployed Service
```bash
cd ..
.venv/bin/arch-review eval/stacks/01-insecure-web-app \
  --mode remote \
  --api-url "$API_URL" \
  --format markdown \
  --fail-on CRITICAL
```

### 5. Run Evaluation Suite Against Deployed Service
```bash
.venv/bin/python eval/run_eval.py --api-url "$API_URL" --out eval/results/latest.json
```

### 6. Tear Down All AWS Resources
```bash
cd infra
terraform destroy -auto-approve
# Verify zero tagged resources remain:
aws resourcegroupstaggingapi get-resources \
  --region us-east-1 \
  --tag-filters Key=Project,Values=aws-arch-review-agent
```

## Repo Layout

```text
.
├── AGENTS.md                        # Entrypoint for AI agents (points here)
├── README.md                        # Single source of truth for humans and agents
├── pyproject.toml                   # Package metadata, CLI script, pytest config
├── .github/workflows/arch-review.yml# PR workflow (runs on **/*.tf changes)
├── scripts/build_lambda.sh          # Packages python-hcl2 + arch_review into infra/lambda_package.zip
├── src/arch_review/
│   ├── models.py                    # Core dataclasses (ParsedStack, Finding, ReviewReport, LLMUsage)
│   ├── parser.py                    # HCL2 parser (normalized for python-hcl2 v4-v8)
│   ├── rules.py                     # 18 deterministic Well-Architected static rules
│   ├── diagram.py                   # Deterministic Mermaid flowchart generator
│   ├── cost.py                      # Rough us-east-1 monthly cost estimator
│   ├── bedrock.py                   # Bedrock Converse client, grounded prompt, token/cost tracker
│   ├── reviewer.py                  # Hybrid orchestrator + deduplication & fact-check guardrails
│   ├── reporter.py                  # Markdown report renderer
│   ├── handler.py                   # AWS Lambda handler (GET /health, POST /review + S3 persistence)
│   └── cli.py                       # CLI entrypoint (static, local hybrid, remote API)
├── infra/                           # Terraform (API Gateway v2, Lambda arm64, S3, IAM, CloudWatch)
├── eval/
│   ├── ground_truth.json            # 22 seeded issues across 5 generic Terraform stacks
│   ├── run_eval.py                  # Evaluation harness (precision, recall, F1, p50/p95, tokens, $)
│   ├── results/latest.json          # Raw measured results from deployed AWS run
│   └── stacks/                      # 5 generic evaluation stacks (4 faulty + 1 clean baseline)
├── docs/
│   ├── sample-report.md             # Actual Markdown output from deployed AWS service
│   └── demo-transcript.md           # Actual CLI + API demo transcript
└── tests/                           # 11 offline pytest unit tests
```

## Evaluation Method & Measured Results

The evaluation suite (`eval/`) tests **5 generic Terraform stacks** containing **22 seeded Well-Architected issues** (19 deterministic rule targets + 3 cross-resource architectural gaps: missing S3 lifecycle policy, missing Lambda X-Ray tracing, missing API Gateway access logging/throttling) plus **1 clean well-architected baseline stack** (`05-well-architected-baseline`) to measure false positives.

All numbers below come directly from running `eval/run_eval.py` against the live deployed AWS service in `us-east-1` (raw output stored in [`eval/results/latest.json`](eval/results/latest.json)):

### Aggregate Comparison (5 Stacks, 22 Seeded Issues)

| Metric | Static-Only Baseline | Deployed Hybrid Service (Static + Bedrock Nova Pro) |
| --- | ---: | ---: |
| True Positives (TP) | 19 / 22 | **22 / 22** |
| False Negatives (FN) | 3 | **0** |
| Extra / Non-GT Findings (FP) | 0 | 4 *(0 on clean baseline)* |
| **Precision** (strict GT) | 100.0% | **84.6%** |
| **Recall** | 86.4% | **100.0%** |
| **F1 Score** | 0.927 | **0.917** |
| Latency p50 | 9.1 ms | **3,914.8 ms** |
| Latency p95 | 44.6 ms | **11,197.2 ms** *(includes Lambda cold start)* |
| Avg Tokens (in / out) | 0 / 0 | **1,638 / 425** |
| **Est. LLM Cost / Review** | $0.00000 | **$0.00267** |

### Per-Stack Breakdown (Deployed Hybrid Service)

| Stack | Seeded Issues | TP | Extra (Non-GT) | FN | Wall Latency | Tokens (in/out) | Est. LLM Cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `01-insecure-web-app` | 6 | 6 | 1 | 0 | 12,672 ms *(cold)* | 1,696 / 368 | $0.00253 |
| `02-fragile-rds-backend` | 6 | 6 | 1 | 0 | 2,970 ms | 1,443 / 355 | $0.00229 |
| `03-overprovisioned-compute` | 5 | 5 | 1 | 0 | 3,915 ms | 1,583 / 489 | $0.00283 |
| `04-iam-and-serverless-risks` | 5 | 5 | 1 | 0 | 5,297 ms | 1,427 / 678 | $0.00331 |
| `05-well-architected-baseline` | 0 | 0 | **0** | 0 | 3,276 ms | 2,042 / 234 | $0.00238 |

*Note on the 4 extra (non-ground-truth) findings:* None were hallucinations. Every one was a valid architectural suggestion on the faulty stacks (Auto Scaling/ALB for standalone EC2 on stacks 01 & 03, Graviton RDS on stack 02, API Gateway route throttling on stack 04). Introducing deterministic topic deduplication and attribute fact-checking guardrails improved hybrid recall from 90.9% -> 100.0% and strict precision from 66.7% -> 84.6% (reducing extra findings from 10 -> 4 and eliminating all false positives on the clean baseline).

## Cost Breakdown

- **Per-review LLM cost (`us.amazon.nova-pro-v1:0`):** **$0.00267** average (~$2.67 per 1,000 PR reviews) based on measured 1,638 input / 425 output tokens at $0.80 / 1M input and $3.20 / 1M output.
- **AWS Serverless Infrastructure (Lambda 512 MB arm64 + API Gateway HTTP API v2 + S3 + CloudWatch):** Negligible at low volume (<$0.01 for 15–20 invocations; falls within AWS Free Tier / micro-cent billing).
- **Total measured AWS spend for build, 2 evaluation runs, CLI verification, and teardown:** **~$0.03** (well under the $5 budget cap).

## CI/CD (verified on GitHub)

Verified on GitHub-hosted runners on 2026-12-31 (Cairo time, UTC+2). Workflows assume the IAM role `gaser-portfolio-github-actions` through GitHub OIDC, so no AWS access keys are stored in GitHub. The role ARN is stored as the repository **secret** `AWS_ROLE_ARN` (moved from a repository variable so GitHub masks it in logs), and each job also masks the account ID right after assuming the role. The role trusts only `aws-arch-review-agent`, `telecom-ops-copilot` and `eks-gitops-platform`, and its inline policies are scoped per project (`infra/bootstrap-github-oidc/`).

| Run | Trigger | Conclusion | Duration | What it proved |
|---|---|---|---|---|
| [Deploy (first attempt)](https://github.com/Gaser98/aws-arch-review-agent/actions/runs/52870533322) | `workflow_dispatch` deploy | failure | 1m 38s | Found a real gap: API Gateway access logging needs `logs:CreateLogDelivery` and related delivery permissions, which the CI role lacked. Added to the bootstrap policy. |
| [Deploy](https://github.com/Gaser98/aws-arch-review-agent/actions/runs/52871281057) | `workflow_dispatch` deploy | success | 52s | Terraform applied API Gateway + Lambda + S3 from CI using the S3 remote state; `/health` passed and the smoke review of `eval/stacks/01-insecure-web-app` exited 1 (CRITICAL gate) in 12.1s; API URL published to SSM. |
| [PR #1 review: insecure stack](https://github.com/Gaser98/aws-arch-review-agent/actions/runs/52871657101) | pull_request | **failure (expected)** | 38s | Reviewed `examples/partner-portal` through the deployed service (remote mode): 7 findings, 1 CRITICAL. The check failed at the CRITICAL gate and the bot [commented on the PR](https://github.com/Gaser98/aws-arch-review-agent/pull/1). |
| [PR #2 review: clean stack](https://github.com/Gaser98/aws-arch-review-agent/actions/runs/52871670665) | pull_request | success | 21s | Reviewed `examples/core-platform` through the deployed service: 0 findings, check passed, bot [commented on the PR](https://github.com/Gaser98/aws-arch-review-agent/pull/2). |
| [Destroy](https://github.com/Gaser98/aws-arch-review-agent/actions/runs/52872413618) | `workflow_dispatch` destroy | success | 31s | Terraform destroyed the service and deleted the SSM parameter; only the OIDC provider and state bucket remain. |

Both demonstration PRs were closed unmerged and their branches deleted. A scan of all five run logs found no AWS account ID, access key, or role ARN in clear text.

## Limitations & Next Steps

- **HCL2 module resolution:** Parses local `.tf` files directly without running `terraform plan`, so deeply nested remote modules or computed variable values are not expanded. Next step: accept `terraform show -json` plan output as an alternative input format.
- **API authentication:** The deployed HTTP API uses rate throttling (`10 req/s`, burst `20`) without an authorizer for fast demo setup. Production deployments should add an IAM or JWT authorizer on API Gateway.
- **GitHub Actions workflow:** `.github/workflows/arch-review.yml` is validated for YAML syntax and the underlying `arch-review` CLI step was tested locally against the deployed API (`--fail-on CRITICAL` exit codes 1 and 0 verified), and has since been executed live on GitHub Actions, including the deploy, the PR fail/pass gate, and destroy (see **CI/CD (verified on GitHub)**).
- **CloudFormation support:** Currently parses Terraform (`.tf`); adding a CloudFormation YAML/JSON parser into the same `ParsedStack` abstraction is straightforward.

## Agent Notes

- **Run offline tests:** `.venv/bin/pytest -v` (11 tests, <0.5s, zero AWS calls).
- **Key invariants:**
  - `src/arch_review/parser.py` normalizes `python-hcl2` v4–v8 quote-wrapped literals via `_normalize_hcl`; keep this normalization intact when upgrading `python-hcl2`.
  - `src/arch_review/rules.py` must produce **0 findings** on `eval/stacks/05-well-architected-baseline`.
  - `src/arch_review/reviewer.py` enforces deterministic deduplication and attribute fact-checking on LLM findings—do not bypass these guardrails.
  - All Terraform resources in `infra/` inherit `Project = "aws-arch-review-agent"` and `Owner = "gaser-portfolio"` via provider `default_tags`.
  - Never commit `infra/terraform.tfstate*`, `infra/.terraform/`, `infra/*.zip`, `.env`, `*.tfvars`, or any AWS account IDs/secrets.
