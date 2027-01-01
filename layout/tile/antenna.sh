#!/usr/bin/env bash
# `klt erc` antenna read of the committed routed tile (issue #245). Writes
# layout/tile/reports/erc-antenna-summary.json: the verdict and the violating gate
# nets. The full envelope (about 325 MB) is not committed. The GDS is the selected
# revision's (layout/tile/revision.py): a store-held one is fetched with
# `klt artifact get` and out/noc_tile.gds is not read in its place (issue #268).
#
# This is NOT the router's antenna check. klt erc applies the IHP without-diode limit
# to every net and models no protection diode or driver diffusion, so its findings
# cannot be matched to the one violation OpenROAD counted (layout/README.md).
#
# Usage:  layout/tile/antenna.sh          (runs on this host; about 2 min)
# Needs:  jq, python3, sha256sum; klt: uvx at the pinned PyPI version. A store-held
#         GDS: KLT_ARTIFACT_BROKER.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TILE="$ROOT/layout/tile"
. "$ROOT/layout/lib.sh"
. "$TILE/selected.sh"

T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
select_output noc_tile.gds "$T/selected"
require_klt
cd "$ROOT" || exit 2
klt erc "${SEL_PATH#"$ROOT"/}" layout/tile/requests/erc-antenna.json --pdk ihp-sg13g2 --format json -o "$T/erc.json" > /dev/null
rc=$?
# 0 clean, 3 violations; anything else produced no verdict
case "$rc" in 0|3) ;; *) die "klt erc exited $rc" ;; esac
jq --argjson rc "$rc" '
  def bad: [.levels[] | select(.verdict == "violate")];
  [.gates[] | select(.antenna_verdict == "violate")] as $v
  | {tool: "klt erc", exit_code: $rc, status, erc_status, pdk, top, gate_count,
     violating_gate_net_count: ($v | length),
     named_violating_gate_net_count: ([$v[] | select(.net != null)] | length),
     violating_by_first_layer: ($v | group_by(bad[0].layer) | map({key: .[0] | bad[0].layer, value: length}) | from_entries),
     provenance: (.provenance | {klt_version, klayout_version, input, spec}),
     violating_gate_nets: [$v[] | {gate_id, net, gate_area_um2, first_layer: bad[0].layer,
       ratio: ([bad[].antenna_ratio] | max), limit: bad[0].antenna_ratio_max}]}
' "$T/erc.json" > "$T/summary.json" || die "could not summarize the klt erc envelope"
jq -e --arg gds "sha256:$SEL_SHA" '.provenance.input.content_hash == $gds' "$T/summary.json" > /dev/null \
  || die "klt erc read $(jq -r .provenance.input.content_hash "$T/summary.json"), not the selected GDS sha256:$SEL_SHA"
cp "$T/summary.json" "$TILE/reports/erc-antenna-summary.json"
jq -r '"erc: \(.status) violating_gate_nets=\(.violating_gate_net_count) named=\(.named_violating_gate_net_count) by_first_layer=\(.violating_by_first_layer)"' "$TILE/reports/erc-antenna-summary.json"
