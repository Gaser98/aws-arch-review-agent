# Live AWS Demo Transcript

Captured from the deployed service in `us-east-1` (API Gateway HTTP API v2 + ARM64 Python 3.12 Lambda + Amazon Bedrock `us.amazon.nova-pro-v1:0` + S3 reports bucket) before teardown. Transient endpoint IDs and random bucket suffixes are redacted.

## 1. Health Check

```bash
$ curl -sS https://<api-id>.execute-api.us-east-1.amazonaws.com/health | jq .
{
  "status": "ok",
  "model_id": "us.amazon.nova-pro-v1:0",
  "reports_bucket": "aws-arch-review-agent-<suffix>-reports"
}
```

## 2. CLI Remote Review — Insecure Stack (`--fail-on CRITICAL`)

```bash
$ arch-review eval/stacks/01-insecure-web-app \
    --mode remote \
    --api-url https://<api-id>.execute-api.us-east-1.amazonaws.com \
    --format markdown \
    --fail-on CRITICAL
```

- **Exit code:** `1` (CI gate triggered by `CRITICAL` finding `SEC-001`: SSH port 22 open to `0.0.0.0/0`)
- **Detected findings:** 7 total (6 deterministic static findings + 1 LLM architectural finding: standalone EC2 instance lacks Auto Scaling / load balancing)
- **Persisted S3 artifacts:** both `.json` and `.md` written under `s3://aws-arch-review-agent-<suffix>/reports/`

See [`docs/sample-report.md`](sample-report.md) for the full generated Markdown report including the auto-generated Mermaid diagram.

## 3. CLI Remote Review — Well-Architected Baseline (`--fail-on CRITICAL`)

```bash
$ arch-review eval/stacks/05-well-architected-baseline \
    --mode remote \
    --api-url https://<api-id>.execute-api.us-east-1.amazonaws.com \
    --format markdown \
    --fail-on CRITICAL
```

- **Exit code:** `0`
- **Detected findings:** `0` (0 false positives across 14 resources)
- **Latency:** `3,209 ms` | **Tokens:** `2,042 in / 248 out` | **Est. LLM cost:** `$0.00243`
- **Pillar scores:** Security `95/100`, Reliability `95/100`, Operational Excellence `90/100`, Performance Efficiency `85/100`, Sustainability `85/100`, Cost Optimization `80/100`
