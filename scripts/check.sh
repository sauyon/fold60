#!/usr/bin/env bash
# Local release checks. Rebuilding firmware and routing require separate toolchains.
set -euo pipefail
cd "$(dirname "$0")/.."

python3 scripts/verify_design.py
python3 tests/test_release.py
python3 tests/test_preview_3d_inspector.py
# Show the individual fault-injection cases as well as the verifier's summary.
python3 tests/route_pcbs/test_route_retry_failclosed.py

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# The generator also rewrites the PDF. Keep renderer-specific bytes out of the checkout.
mkdir -p "$tmp/scripts" "$tmp/tools"
cp scripts/build_ipad_tester.py "$tmp/scripts/"
ln -s "$PWD"/{cad,ergogen,stls,zmk} "$tmp/"
ln -s "$PWD"/tools/{fold60-3d.js,vendor} "$tmp/tools/"
python3 "$tmp/scripts/build_ipad_tester.py" --verify
cmp tools/ipad-tester.html "$tmp/tools/ipad-tester.html"
cmp tools/preview-3d.html "$tmp/tools/preview-3d.html"
node --check tools/fold60-3d.js
