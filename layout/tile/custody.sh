#!/usr/bin/env bash
# Custody of the selected tile revision's store-held outputs (issue #268): does the
# artifact store hold the bytes the committed manifest names? Only the broker can say.
# Runs the broker-backed `klt artifact verify MANIFEST` (stat, fetch and re-hash of every
# entry; never --local) and passes only if klt exits 0 and reports `ok` for the exact
# entry (name, sha256, size) of each store-held output. A refusal, an unreachable broker,
# another object, missing bytes and a digest mismatch all fail. Nothing is written: a
# committed file cannot stand in for this run, and neither can revision.py check, a
# regenerated layout or a release download.
#
# Usage:  layout/tile/custody.sh
# Exit:   0  the store holds every store-held output of the selected revision
#         1  custody is not established
#         2  the record cannot be used, or klt does not resolve at the pin
#         4  nothing is store-held (Git holds every output); nothing was verified
# Needs:  jq, python3; klt: uvx at the pinned PyPI version; KLT_ARTIFACT_BROKER.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TILE="$ROOT/layout/tile"
LAYOUT_LIB_SKIP_PDK=1
. "$ROOT/layout/lib.sh"

manifest="$(python3 -I "$TILE/revision.py" manifest)" || die "the selected revision's record cannot be used"
if [ -n "$manifest" ]; then
  require_klt
  T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
  (cd "$ROOT" && klt artifact verify "$manifest" --format json) > "$T/verify.json" 2> "$T/verify.err"
  rc=$?
  cat "$T/verify.err" >&2
  [ ! -s "$T/verify.json" ] || jq -r '.entries[]? | "\(.status)  \(.sha256)  \(.name)"' "$T/verify.json"
fi
python3 -I "$TILE/revision.py" custody "${rc:-0}" "${T:-/dev/null}/verify.json"
