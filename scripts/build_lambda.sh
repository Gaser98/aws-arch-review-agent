#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="$(mktemp -d)"
trap 'rm -rf "$BUILD_DIR"' EXIT

# Install pure-Python runtime dependency (boto3 is provided by AWS Lambda Python 3.12 runtime)
uv pip install --target "$BUILD_DIR" --python-version 3.12 --only-binary=:all: "python-hcl2>=4.3.0" >/dev/null 2>&1 ||   uv pip install --target "$BUILD_DIR" --python-version 3.12 "python-hcl2>=4.3.0"

cp -r "$ROOT_DIR/src/arch_review" "$BUILD_DIR/arch_review"

OUT_ZIP="$ROOT_DIR/infra/lambda_package.zip"
rm -f "$OUT_ZIP"
(
  cd "$BUILD_DIR"
  python3 -c '
import os, zipfile, sys
out = sys.argv[1]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
    for root, _, files in os.walk("."):
        for f in files:
            if "__pycache__" in root or f.endswith(".pyc"):
                continue
            full = os.path.join(root, f)
            zf.write(full, os.path.relpath(full, "."))
' "$OUT_ZIP"
)
echo "Built $OUT_ZIP ($(du -h "$OUT_ZIP" | cut -f1))"
