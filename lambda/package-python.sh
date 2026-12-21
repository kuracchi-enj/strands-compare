#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
uv pip install --python-platform aarch64-manylinux_2_34 --python-version 3.12 \
  --target "$TMP" --only-binary :all: -r "$ROOT/python/requirements-lock.txt"
cp "$ROOT/python/lambda_handler.py" "$TMP/"
rm -f "$ROOT/lambda/python.zip"
(cd "$TMP" && zip -qr "$ROOT/lambda/python.zip" .)
