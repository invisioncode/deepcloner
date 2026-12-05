#!/usr/bin/env bash
# Reproduce the independent functional and distribution checks.
set -uo pipefail
cd "$(dirname "$0")/.."
out="${1:?Usage: ci/independent_qa.sh OUTPUT_DIRECTORY}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
rc=0
run() {
  local name="$1"
  shift
  "$@" 2>&1 | tee "$out/$name.log"
  local result=${PIPESTATUS[0]}
  printf '%s=%s\n' "$name" "$result" | tee -a "$out/status.txt"
  if [ "$result" -ne 0 ]; then rc=1; fi
}
: > "$out/status.txt"
run tests python -m unittest discover -s tests -v
run build python scripts/build_distributions.py --out "$out/dist"
run validate python scripts/validate_packages.py --dir "$out/dist" --generate-checksums --verify-checksums
exit "$rc"
