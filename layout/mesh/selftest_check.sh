#!/usr/bin/env bash
# Exercise the fast freshness check against disposable copies of the committed inputs.
set -eu
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
check=layout/mesh/check.sh
inventory=manifests/attest/item1-inventory.json
sidecar=layout/mesh/netlist/sources.sha256
netlist=layout/mesh/netlist/noc_mesh.v
header=rtl/noc_payload.vh
cp -r --parents rtl "$check" "$inventory" "$sidecar" "$netlist" layout/mesh/reports/synthesize.json "$scratch"
cd "$scratch"

expect_stale() {
  local rc=0
  "$check" > check.log 2>&1 || rc=$?
  if [ "$rc" -ne 3 ]; then
    cat check.log >&2
    echo "FAIL: $1 returned $rc (expected 3)" >&2
    exit 1
  fi
  echo "ok: $1 rejected (exit $rc)"
}

"$check"
sed -i '\|  rtl/noc_payload\.vh$|d' "$sidecar"
expect_stale "omitted header checksum"
"$check" --emit-sources > "$sidecar"
cmp "$ROOT/$sidecar" "$sidecar"

jq '.sources += ["rtl/new header.vh"]' "$ROOT/$inventory" > "$inventory"
expect_stale "missing inventory source"
touch "rtl/new header.vh"
expect_stale "new inventory source without a checksum"
cp "$ROOT/$inventory" "$inventory"

echo '// changed' >> "$header"
expect_stale "changed header"
cp "$ROOT/$header" "$header"
echo '// changed' >> "$netlist"
expect_stale "changed netlist"
