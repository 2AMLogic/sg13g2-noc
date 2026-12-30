#!/usr/bin/env bash
# Fast freshness test for the committed mesh netlist (issue #24), no synthesis run.
# Exit 0 only if (1) every RTL source still hashes to what layout/mesh/netlist/sources.sha256
# recorded when the netlist was generated, and (2) the committed netlist is the exact bytes
# klt reported (netlist_sha256 in layout/mesh/reports/synthesize.json).
# --emit-sources prints the current checksums in item 1 inventory order for run.sh.
# The authoritative regeneration test is layout/mesh/run.sh --check.
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT" || exit 2
M=layout/mesh
inventory=manifests/attest/item1-inventory.json

emit_sources() {
  # Keep each path a single sha256sum argument. A bare "-" would hash stdin.
  jq -je '.sources | arrays
    | select(all(.[]; type == "string" and index("\u0000") == null and . != "-"))
    | .[] + "\u0000"' "$inventory" | xargs -0 -r sha256sum -- || {
    echo "check.sh: cannot generate source checksums from $inventory" >&2
    return 3
  }
}

if [[ $# -eq 1 && $1 == --emit-sources ]]; then
  emit_sources
  exit $?
elif (( $# )); then
  echo "usage: check.sh [--emit-sources]" >&2
  exit 2
fi

emit_sources | diff -u "$M/netlist/sources.sha256" - >&2 || {
  echo "check.sh: source checksums differ from the inventory or RTL; run layout/mesh/run.sh" >&2
  exit 3
}
want="$(jq -er .netlist_sha256 "$M/reports/synthesize.json")" || exit 3
got="$(sha256sum "$M/netlist/noc_mesh.v" | cut -d' ' -f1)" || exit 3
[ "$want" = "$got" ] || { echo "check.sh: netlist does not match its synthesis report" >&2; exit 3; }
