#!/usr/bin/env bash
# Regenerate docs/BUILD-CASE-MANIFEST.sha256 — the build case's integrity
# record. Run from the repo root:  docs/make-manifest.sh
# Verify from the repo root:      sha256sum -c docs/BUILD-CASE-MANIFEST.sha256
# Covers BUILD-CASE.md, every screenshot under docs/, and key source/docs
# files. The manifest excludes itself. Never includes the debug keystore,
# APKs, or state files. Held out of the public repo (and this manifest)
# even if present in a local tree: docs/BOSS-OFFICE-STABILITY-MAP.md
# (internal audit naming LAN hosts), docs/fuck-it-up.png,
# docs/show-wife.png, and the profanity-flagged inspect-card frame.
set -euo pipefail
cd "$(dirname "$0")/.."

{
  echo "docs/BUILD-CASE.md"
  find docs -name '*.png' -type f
  echo "README.md"
  echo "SECURITY.md"
  echo "CHANGELOG.md"
  echo "CONTRIBUTING.md"
  echo "LICENSE"
  echo "AndroidManifest.xml"
  echo "build.sh"
  find src res architecture visuals -type f
  find docs -maxdepth 1 -name '*.md' -type f
  find docs/postable -type f \( -name '*.md' -o -name '*.gif' \)
  echo "docs/make-manifest.sh"
  echo ".gitignore"
  find gateway -maxdepth 1 \( -name '*.md' -o -name '*.py' -o -name '*.example.json' \) -type f
  find gateway/tests -maxdepth 1 -name '*.py' -type f
  find runner -maxdepth 1 \( -name '*.md' -o -name '*.py' -o -name '*.example.json' -o -name '*.ps1' \) -type f
  find runner/tests -maxdepth 1 -name '*.py' -type f
} | sort -u | grep -v -x -F \
    -e 'docs/BOSS-OFFICE-STABILITY-MAP.md' \
    -e 'docs/fuck-it-up.png' \
    -e 'docs/show-wife.png' \
    -e 'docs/postable/screenshots/06-inspect-card-PROFANITY-FLAGGED.png' \
  | while IFS= read -r f; do
  [ -f "$f" ] && sha256sum "$f"
done > docs/BUILD-CASE-MANIFEST.sha256

echo "Wrote docs/BUILD-CASE-MANIFEST.sha256 ($(wc -l < docs/BUILD-CASE-MANIFEST.sha256) entries)"
