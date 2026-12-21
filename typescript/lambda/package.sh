#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
npm ci
npm run build
stage="$(mktemp -d "$PWD/lambda/stage.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
cp package.json package-lock.json "$stage/"
cp -R dist "$stage/"
(cd "$stage" && npm ci --omit=dev --ignore-scripts --no-audit --no-fund)
archive="$PWD/../lambda/typescript.zip"
rm -f "$archive"
(cd "$stage" && zip -qr "$archive" .)
