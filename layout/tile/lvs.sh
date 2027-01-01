#!/usr/bin/env bash
# Gate-level LVS of the routed tile (issue #246): klt extract on the committed GDS, then
# klt lvs against the as-built netlist of the same route, out/noc_tile.v. Both are the
# selected revision's (layout/tile/revision.py): a store-held one is fetched with
# `klt artifact get` and the file under out/ is not read in its place (issue #268).
# Writes:
#   layout/tile/reports/extract.json   klt envelope without its per-net and dead-metal lists
#   layout/tile/reports/lvs.json       klt envelope without net_correspondence
#   layout/tile/reports/lvs-run.json   wall time and peak RSS of both steps
# The full envelopes and the extracted netlist stay under layout/tile/.klt/lvs/.
# Both steps run on this host; nothing here fans out.
#
# Usage:  layout/tile/lvs.sh                    extract, compare, write the reports
#         layout/tile/lvs.sh --reference FILE   compare FILE instead of out/noc_tile.v (negative
#                                               control); writes nothing under reports/
#         --reuse-extract  skip extraction (minutes) if the netlist under .klt/lvs/ was
#                          extracted from the committed GDS
# Exit:   0  status and power_connectivity.status are both "match"
#         1  either is not
#         2  the run could not be made
# Needs:  jq; python3; sha256sum; /usr/bin/time; klt through uvx at the version in
#         layout/tools.json; the IHP-Open-PDK pinned in layout/pdk.json under $PDK_ROOT/ihp-sg13g2.
#         A store-held output: KLT_ARTIFACT_BROKER.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TILE="$ROOT/layout/tile"
OUT="$TILE/out"
REP="$TILE/reports"
WORK="$TILE/.klt/lvs"
SPICE="$WORK/noc_tile.gate.spice"
. "$ROOT/layout/lib.sh"
. "$TILE/selected.sh"

reference=""
reuse=0
while [ $# -gt 0 ]; do
  case "$1" in
    --reference) [ $# -ge 2 ] || die "--reference needs a file"; reference="$2"; shift ;;
    --reuse-extract) reuse=1 ;;
    *) die "usage: lvs.sh [--reference FILE] [--reuse-extract]" ;;
  esac
  shift
done
if [ -n "$reference" ]; then
  [ -s "$reference" ] || die "no reference netlist at $reference"
  reference="$(realpath "$reference")"
fi

require_klt
stamp="$(klt pdk find --pdk "$PDK" 2>&1 | sed -n 's/^version: //p')"
check_pin pdk "$(jq -r .klt_pdk_version_stamp "$ROOT/layout/pdk.json")" "$stamp"

# Every Git output against its row; the list is empty only if all three are store-held.
( cd "$OUT" && { [ ! -s SHA256SUMS ] || sha256sum --quiet -c SHA256SUMS; } ) || die "layout/tile/out does not match its SHA256SUMS"
select_output noc_tile.v "$WORK/selected"
netlist="$SEL_PATH" netlist_kind="$SEL_KIND"
select_output noc_tile.gds "$WORK/selected"
gds="$SEL_PATH" gds_sha="$SEL_SHA"
cd "$ROOT"
mkdir -p "$WORK" "$REP"

measured() { # step klt-args... -> envelope in $WORK/step.json, "seconds kB" in $WORK/step.time
  local name="$1"; shift
  rm -f "$WORK/$name.json" "$WORK/$name.time"
  klt_uvx /usr/bin/time -q -f '%e %M' -o "$WORK/$name.time" klt "$@" --format json > "$WORK/$name.json"
}

extract_is_current() {
  [ -s "$SPICE" ] && [ -s "$WORK/extract.json" ] && [ -s "$WORK/extract.time" ] \
    && jq -e --arg gds "sha256:$gds_sha" --arg spice "$(sha256sum "$SPICE" | cut -d' ' -f1)" \
         '.status == "extracted" and .provenance.input.content_hash == $gds and .netlist_sha256 == $spice' \
         "$WORK/extract.json" >/dev/null 2>&1
}

if [ "$reuse" = 1 ] && extract_is_current; then
  echo "== extract: reusing $SPICE"
else
  echo "== extract"
  rm -f "$SPICE"
  measured extract extract "$gds" --deck sg13g2 --pdk "$PDK" \
    --abstract-cells "sg13g2_*" --def-net-names -o "$SPICE" || { cat "$WORK/extract.json" >&2; die "klt extract failed"; }
  extract_is_current || die "extraction is not of the committed GDS; see $WORK/extract.json"
fi

# A request's netlist paths resolve against its own directory. The committed request
# names out/noc_tile.v, so a scratch reference or a fetched netlist needs its own request.
request="$TILE/requests/lvs.json"
against="$reference"
[ -n "$against" ] || [ "$netlist_kind" = git ] || against="$netlist"
if [ -n "$against" ]; then
  request="$WORK/lvs-scratch-request.json"
  jq --arg spice "$SPICE" --arg ref "$against" '.layout.netlist = $spice | .reference.netlist = $ref' \
    "$TILE/requests/lvs.json" > "$request"
fi
echo "== lvs"
# klt exits nonzero on a mismatch too, so the verdict is read from the envelope.
rc=0
measured lvs lvs "$request" || rc=$?
jq -e '.status | strings' "$WORK/lvs.json" >/dev/null 2>&1 \
  || { cat "$WORK/lvs.json" >&2; die "klt lvs produced no verdict (exit $rc)"; }

jq -r '"lvs: \(.status) mismatches=\(.mismatch_count) errors=\(.error_count) power_connectivity=\(.power_connectivity.status)"' "$WORK/lvs.json"
verdict=0
jq -e '.status == "match" and .power_connectivity.status == "match"' "$WORK/lvs.json" >/dev/null || verdict=1
[ "$verdict" = 1 ] || [ "$rc" = 0 ] || die "klt lvs exited $rc on a matching envelope"
[ -z "$reference" ] || exit "$verdict"

# A mismatch of the committed netlist is recorded as found, so the reports are written either way.
jq '{nets_omitted: (.nets | length), dead_metal_entries_omitted: (.dead_metal | length)} as $n
    | del(.nets, .dead_metal) + $n' "$WORK/extract.json" > "$WORK/extract.commit.json"
jq '{net_correspondence_omitted: (.net_correspondence | length)} as $n
    | del(.net_correspondence) + $n' "$WORK/lvs.json" > "$WORK/lvs.commit.json"
python3 -I "$ROOT/layout/sanitize.py" "$ROOT" "$PDK_ROOT" "$WORK/extract.commit.json" "$WORK/lvs.commit.json"
klt env-provenance lint-envelope "$WORK/extract.commit.json" "$WORK/lvs.commit.json" \
  || die "committed envelopes carry absolute host paths"
read -r extract_s extract_kb < "$WORK/extract.time"
read -r lvs_s lvs_kb < "$WORK/lvs.time"
jq -n --argjson es "$extract_s" --argjson ek "$extract_kb" --argjson ls "$lvs_s" --argjson lk "$lvs_kb" \
  --argjson cpus "$(nproc)" --arg load "$(cut -d' ' -f1 /proc/loadavg)" \
  '{extract: {wall_s: $es, max_rss_kb: $ek}, lvs: {wall_s: $ls, max_rss_kb: $lk},
    host: {cpus: $cpus, load_1min_at_end: ($load | tonumber)}}' > "$WORK/lvs-run.json"
mv -T "$WORK/extract.commit.json" "$REP/extract.json"
mv -T "$WORK/lvs.commit.json" "$REP/lvs.json"
mv -T "$WORK/lvs-run.json" "$REP/lvs-run.json"
exit "$verdict"
