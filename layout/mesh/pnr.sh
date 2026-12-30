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
openroad_version="$(openroad -version | sed 's/[[:space:]]*$//')"
check_pin openroad "$(jq -r .openroad.version layout/tools.json)" "$openroad_version"
check_pin pdk "$(jq -r .klt_pdk_version_stamp layout/pdk.json)" \
  "$(klt pdk find --pdk "$PDK" | sed -n 's/^version: //p')"
(cd layout/tile/out && sha256sum -c SHA256SUMS)
python3 -I layout/tile/check_abut.py --lef "$tile_lef"
python3 -I "$mesh/macro_inputs.py" "$work"
if [ "$1" = --pnr-check ]; then
  (cd "$mesh/out" && sha256sum -c SHA256SUMS)
  klt place-and-route "$request" --check "$report"
fi
resume=()
# klt 0.10.9 keys its floorplan checkpoint on the DEF path. Bind these
# stage records to the generated DEF bytes as well, including across retries.
floorplan="${request%/*}/$(jq -er '.floorplan.def_path' "$request")"
floorplan_sha=$(sha256sum < "$floorplan" | cut -d' ' -f1)
stamp="$stage/floorplan-def.sha256"
if [[ "$1" = --pnr && -f "$stamp" && "$(<"$stamp")" = "$floorplan_sha" ]] &&
   compgen -G "$stage/*.commit.json" >/dev/null; then
  resume=(--resume)
else
  rm -rf "$stage"
  mkdir -p "$stage"
  printf '%s\n' "$floorplan_sha" > "$stamp"
fi

# klt learns the engine from `openroad -version` under a 5 s budget, which the worker's
# container wrapper can exceed on a loaded host; the report would then name no engine.
# Answer that one query with the value check_pin just verified and pass the rest through.
shim="$(mktemp -d "$ROOT/$work/shim.XXXXXX")"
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
cat > "$work/check-grid.tcl" <<TCL
read_db {$stage/noc_mesh_route.odb}
check_power_grid -net VDD
check_power_grid -net VSS
TCL
openroad -no_init -exit "$work/check-grid.tcl"
klt_uvx python -I "$mesh/check_macro_stream.py" "$stage/noc_mesh.gds" "$tile_lef" "$request" "$work/rtl.json" "$stage/noc_mesh.def"
python3 -I layout/sanitize.py "$ROOT" "$PDK_ROOT" "$result"
klt env-provenance lint-envelope "$result"
klt place-and-route "$request" --check "$result"
if [ "$1" = --pnr-check ]; then
  sha256sum "$stage/noc_mesh.gds" "$artifact"
  cmp "$stage/noc_mesh.gds" "$artifact" || die "fresh mesh GDS differs from the committed stream"
else
  mkdir -p "$mesh/out"
  pending="$(mktemp -d "$work/install.XXXXXX")"
  trap 'rm -rf "$pending"' EXIT
  cp "$result" "$pending/place-and-route.json"
  cp "$stage/noc_mesh.gds" "$pending/noc_mesh.gds"
  ( cd "$pending" && sha256sum noc_mesh.gds > SHA256SUMS )
  targets=("$report" "$artifact" "$mesh/out/SHA256SUMS")
  mkdir "$pending/previous"
  for dest in "${targets[@]}"; do
    if [[ -e "$dest" || -L "$dest" ]]; then
      ln -T "$dest" "$pending/previous/${dest##*/}"
    fi
  done

  rollback_install() {
    local dest name failed=0
    for dest in "${targets[@]}"; do
      name=${dest##*/}
      # A missing staged file means its rename completed.
      [[ -e "$pending/$name" ]] && continue
      if [[ -e "$pending/previous/$name" || -L "$pending/previous/$name" ]]; then
        mv -T "$pending/previous/$name" "$dest" || failed=1
      else
        rm -f "$dest" || failed=1
      fi
    done
    if (( failed )); then
      echo "Could not restore every mesh output. Backups are in $pending/previous" >&2
    else
      rm -rf "$pending"
    fi
  }
  trap 'exit 1' HUP INT TERM
  trap rollback_install EXIT
  for dest in "${targets[@]}"; do
    mv -T "$pending/${dest##*/}" "$dest"
  done
  trap 'rm -rf "$pending"' EXIT
fi
