#!/usr/bin/env bash
# Regenerate docs/BUILD-CASE-MANIFEST.sha256 — the build case's integrity
# record. Run from the repo root:  docs/make-manifest.sh
# Verify from the repo root:      sha256sum -c docs/BUILD-CASE-MANIFEST.sha256
# Covers BUILD-CASE.md, every screenshot under docs/, and key source/docs
# files. The manifest excludes itself. Never includes the debug keystore,
# APKs, or state files.
set -euo pipefail
cd "$(dirname "$0")/.."

{
  echo "docs/BUILD-CASE.md"
  find docs -name '*.png' -type f
  echo "README.md"
  echo "CHANGELOG.md"
  echo "CONTRIBUTING.md"
  echo "LICENSE"
  echo "AndroidManifest.xml"
  echo "build.sh"
  find src res architecture visuals -type f
  echo "docs/API.md"
  echo "docs/ECONOMY.md"
  echo "docs/make-manifest.sh"
  echo "gateway/README.md"
  echo "gateway/gateway.py"
  echo "gateway/config.example.json"
  echo "gateway/tests/mock_office.py"
  echo "gateway/tests/smoke_test.py"
} | sort -u | while IFS= read -r f; do
  [ -f "$f" ] && sha256sum "$f"
done > docs/BUILD-CASE-MANIFEST.sha256

echo "Wrote docs/BUILD-CASE-MANIFEST.sha256 ($(wc -l < docs/BUILD-CASE-MANIFEST.sha256) entries)"
