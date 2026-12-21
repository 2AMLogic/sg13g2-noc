#!/usr/bin/env bash
# Invoked by run.sh for hierarchical P&R only.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
mesh=layout/mesh
request="$mesh/requests/place-and-route.json"
work="$mesh/requests/.klt"
stage="$work/place-and-route"
report="$mesh/reports/place-and-route.json"
artifact="$mesh/out/noc_mesh.gds"
. "$ROOT/layout/lib.sh"
[[ $# = 1 && ( "$1" = --pnr || "$1" = --pnr-check ) ]] || die "usage: run.sh --pnr|--pnr-check"
mkdir -p "$work"
exec 9>"$work/pnr.lock"
flock -n 9 || die "another mesh route owns this checkout"
# uvx needs a writable tool directory even when resolving from a warm cache.
export UV_TOOL_DIR="${UV_TOOL_DIR:-$ROOT/$mesh/.klt/uv-tools}"
require_klt
check_pin yosys "$(jq -r .yosys.version_prefix layout/tools.json)" "$(yosys -V)"
check_pin openroad "$(jq -r .openroad.version layout/tools.json)" "$(openroad -version)"
check_pin pdk "$(jq -r .klt_pdk_version_stamp layout/pdk.json)" \
  "$(klt pdk find --pdk "$PDK" | sed -n 's/^version: //p')"
(cd layout/tile/out && sha256sum -c SHA256SUMS)
python3 -I layout/tile/check_abut.py --lef layout/tile/out/noc_tile.lef
python3 -I "$mesh/macro_inputs.py" "$work"
if [ "$1" = --pnr-check ]; then
  klt place-and-route "$request" --check "$report"
fi

result="$work/route-response.json"
if ! klt place-and-route "$request" --backend local --format json > "$result" 2> "$work/route.err"; then
  cat "$work/route.err" >&2
  die "P&R failed. See $result and $stage/openroad-logs/"
fi
jq -e '.status == "ok" and .stage_reached == "route" and
       (.congestion.completeness | .unrouted_net_count == 0 and .partially_routed_net_count == 0
        and .pin_connectivity.status == "checked")' "$result" >/dev/null || die "incomplete mesh route"
python3 -I "$mesh/check_macro_nets.py" "$work/rtl.json" "$stage/noc_mesh.def"
MESH_ROUTE_DB="$stage/noc_mesh_route.odb" openroad -no_init -exit /dev/stdin <<'TCL'
read_db $::env(MESH_ROUTE_DB)
check_power_grid -net VDD
check_power_grid -net VSS
TCL
klt_uvx python -I "$mesh/check_macro_stream.py" "$stage/noc_mesh.gds"
python3 -I layout/sanitize.py "$ROOT" "$PDK_ROOT" "$result"
klt env-provenance lint-envelope "$result"
klt place-and-route "$request" --check "$result"
sha256sum "$stage/noc_mesh.gds"
if [ "$1" = --pnr-check ]; then
  cmp "$stage/noc_mesh.gds" "$artifact" || die "fresh mesh GDS differs from the committed stream"
else
  mkdir -p "$mesh/out" "$mesh/reports"
  pending="$(mktemp -d "$work/install.XXXXXX")"
  trap 'rm -rf "$pending"' EXIT
  cp "$result" "$pending/report"
  cp "$stage/noc_mesh.gds" "$pending/gds"
  if [[ -f "$report" ]]; then ln "$report" "$pending/previous-report"; fi
  mv -T "$pending/report" "$report"
  if ! mv -T "$pending/gds" "$artifact"; then
    if [[ -f "$pending/previous-report" ]]; then
      mv -T "$pending/previous-report" "$report"
    else
      rm -f "$report"
    fi
    die "could not install $artifact"
  fi
fi
