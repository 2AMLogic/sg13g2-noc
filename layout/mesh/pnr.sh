#!/usr/bin/env bash
# Invoked by run.sh for hierarchical P&R only.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
mesh=layout/mesh
request="$mesh/requests/place-and-route.json"
tile_lef=layout/tile/out/noc_tile.lef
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
openroad_version="$(openroad -version)"
check_pin openroad "$(jq -r .openroad.version layout/tools.json)" "$openroad_version"
check_pin pdk "$(jq -r .klt_pdk_version_stamp layout/pdk.json)" \
  "$(klt pdk find --pdk "$PDK" | sed -n 's/^version: //p')"
(cd layout/tile/out && sha256sum -c SHA256SUMS)
python3 -I layout/tile/check_abut.py --lef "$tile_lef"
if [ "$1" = --pnr-check ]; then
  (cd "$mesh/out" && sha256sum -c SHA256SUMS)
  klt place-and-route "$request" --check "$report"
fi
resume=()
if [ "$1" = --pnr ] && ls "$stage"/*.commit.json >/dev/null 2>&1; then
  # Reuse the stages whose commit records still match their inputs; --pnr-check is always fresh.
  resume=(--resume)
else
  rm -rf "$stage"
fi
python3 -I "$mesh/macro_inputs.py" "$work"

# klt learns the engine from `openroad -version` under a 5 s budget, which the worker's
# container wrapper can exceed on a loaded host; the report would then name no engine.
# Answer that one query with the value check_pin just verified and pass the rest through.
shim="$(mktemp -d "$work/shim.XXXXXX")"
printf '#!/usr/bin/env bash\nif [[ "$*" == -version ]]; then echo "%s"; else exec "%s" "$@"; fi\n' \
  "$openroad_version" "$(command -v openroad)" > "$shim/openroad"
chmod +x "$shim/openroad"
result="$work/route-response.json"
rc=0
PATH="$shim:$PATH" klt place-and-route "$request" --backend local "${resume[@]}" --format json > "$result" 2> "$work/route.err" || rc=$?
cat "$work/route.err" >&2
[ -s "$result" ] || die "klt place-and-route exited $rc without a response; see $work/route.err"
# klt has no notion of a link made by two touching pins (decision 0003: no top-level
# wire), so it reports the 280 inter-tile links as unrouted and the status "failed".
# The two checks below prove that claim net by net before the result is accepted.
jq -e --arg engine "$openroad_version" '.stage_reached == "route" and .engine_version == $engine
       and .route_drc_violation_count == 0 and
       (.congestion.completeness | .partially_routed_net_count == 0 and .pin_connectivity.status == "checked"
        and (.pin_connectivity.open_nets | length) == 0) and
       (.status == "ok" or (.status == "failed" and .congestion.completeness.unrouted_net_count == 280))' \
  "$result" >/dev/null || die "incomplete mesh route (klt exit $rc); see $result"
python3 -I "$mesh/check_macro_nets.py" "$work/rtl.json" "$stage/noc_mesh.def"
cat > "$work/check-grid.tcl" <<TCL
read_db {$stage/noc_mesh_route.odb}
check_power_grid -net VDD
check_power_grid -net VSS
TCL
openroad -no_init -exit "$work/check-grid.tcl"
klt_uvx python -I "$mesh/check_macro_stream.py" "$stage/noc_mesh.gds" "$tile_lef" "$request"
python3 -I layout/sanitize.py "$ROOT" "$PDK_ROOT" "$result"
klt env-provenance lint-envelope "$result"
klt place-and-route "$request" --check "$result"
( cd "$stage" && sha256sum noc_mesh.gds )
if [ "$1" = --pnr-check ]; then
  cmp "$stage/noc_mesh.gds" "$artifact" || die "fresh mesh GDS differs from the committed stream"
else
  mkdir -p "$mesh/out"
  pending="$(mktemp -d "$work/install.XXXXXX")"
  trap 'rm -rf "$pending"' EXIT
  cp "$result" "$pending/report"
  cp "$stage/noc_mesh.gds" "$pending/noc_mesh.gds"
  ( cd "$pending" && sha256sum noc_mesh.gds > SHA256SUMS )
  if [[ -f "$report" ]]; then ln "$report" "$pending/previous-report"; fi
  mv -T "$pending/report" "$report"
  if ! mv -T "$pending/noc_mesh.gds" "$artifact"; then
    if [[ -f "$pending/previous-report" ]]; then
      mv -T "$pending/previous-report" "$report"
    else
      rm -f "$report"
    fi
    die "could not install $artifact"
  fi
  mv -T "$pending/SHA256SUMS" "$mesh/out/SHA256SUMS"
fi
