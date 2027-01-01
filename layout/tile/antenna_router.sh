#!/usr/bin/env bash
# Name the routed tile's antenna violation with the router's own checker (issue #245).
# Re-collects the retained route job (klt place-and-route --attach; submits nothing),
# then runs `check_antennas -verbose` on its routed DEF with the pinned openroad.
# Writes layout/tile/reports/antenna-violation.txt: the violating net's block.
#
# DEF, not the job's .odb: the fleet's OpenROAD writes a newer database schema than the
# pinned openroad reads. Fails once the fleet no longer retains the job's outputs.
#
# Usage:  layout/tile/antenna_router.sh      (under a minute)
# Needs:  jq, sha256sum, openroad at the pin; klt: uvx at the pinned PyPI version;
#         read access to the batch fleet.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TILE="$ROOT/layout/tile"
. "$ROOT/layout/lib.sh"

require_klt
check_pin openroad "$(jq -r .openroad.version "$ROOT/layout/tools.json")" "$(openroad -version 2>&1 | head -1)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir "$T/requests" && cp "$TILE/requests/place-and-route.json" "$T/requests/" && cp "$TILE/reports/par-submit.json" "$T/" \
  || die "could not stage the request and receipt"
(cd "$T" && klt place-and-route requests/place-and-route.json --pdk "$PDK" --backend batch \
    --attach par-submit.json --format json > resp.json) || die "could not collect the route job"
JOB="$T/requests/.klt/place-and-route"
# The re-collected bytes against the selected revision's binding (its out/SHA256SUMS row,
# or its manifest entry for a store-held GDS); the checkout GDS is not read (issue #268).
[ "$(sha256sum "$JOB/noc_tile.gds" | cut -d' ' -f1)" = "$(python3 -I "$TILE/revision.py" binding noc_tile.gds | cut -d' ' -f2)" ] \
  || die "the collected GDS is not the tile the selected revision binds"

lef="$PDK_ROOT/$PDK/libs.ref/sg13g2_stdcell/lef"
cat > "$T/check.tcl" <<TCL
read_lef $lef/sg13g2_tech.lef
read_lef $lef/sg13g2_stdcell.lef
read_def $JOB/noc_tile.def
check_antennas -verbose -report_file $T/antenna.rpt
exit
TCL
(cd "$T" && openroad -no_splash -threads 1 -exit check.tcl < /dev/null > check.log 2>&1) \
  || { tail -20 "$T/check.log" >&2; die "openroad failed"; }
awk '/^Net: /{if (bad) printf "%s", buf; buf=""; bad=0} {buf = buf $0 "\n"} /\(VIOLATED\)/{bad=1}
     END{if (bad) printf "%s", buf}' "$T/antenna.rpt" | sed '/^\[INFO/d' > "$T/violation.txt"
[ -s "$T/violation.txt" ] || die "check_antennas reported no violation"
cp "$T/violation.txt" "$TILE/reports/antenna-violation.txt"
grep -E '^Net: |^  Pin: |VIOLATED' "$TILE/reports/antenna-violation.txt"
grep -E 'ANT-000[12]' "$T/check.log"
