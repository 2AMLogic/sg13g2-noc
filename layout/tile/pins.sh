#!/usr/bin/env bash
# Link-pin abutment of the selected tile LEF, read whole (issue #268). The hermetic pin
# tests (selftest_driver.py) cannot open a store-held LEF, so they read its PIN blocks
# from the cut committed beside the record, layout/tile/revisions/<id>/noc_tile.pins.lef.
# This is the check that the cut is the stored LEF's: fetch the LEF with
# `klt artifact get`, cut it again (revision.py pins), compare byte for byte, then run
# check_abut.py on the fetched LEF. For a Git LEF it is check_abut.py on the tracked file.
#
# Usage:  layout/tile/pins.sh
# Exit:   0  the pins abut, and a store-held LEF's committed cut is its own
#         1  they do not, or the cut is of another LEF
#         2  the selected LEF could not be opened (nothing falls back to out/noc_tile.lef)
# Needs:  cmp, python3, sha256sum. A store-held LEF: klt through uvx at the pinned
#         version, and KLT_ARTIFACT_BROKER.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TILE="$ROOT/layout/tile"
LAYOUT_LIB_SKIP_PDK=1
. "$ROOT/layout/lib.sh"
. "$TILE/selected.sh"

T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
select_output noc_tile.lef "$T/selected"
if [ "$SEL_KIND" = store ]; then
  cut="$(dirname "$(python3 -I "$TILE/revision.py" manifest)")/noc_tile.pins.lef"
  python3 -I "$TILE/revision.py" pins "$SEL_PATH" | cmp -s - "$ROOT/$cut" \
    || { echo "$DIE_PREFIX: $cut is not the PIN blocks of the store-held LEF $SEL_SHA" >&2; exit 1; }
  echo "$DIE_PREFIX: $cut is the PIN blocks of the store-held LEF $SEL_SHA"
fi
python3 -I "$TILE/check_abut.py" --lef "$SEL_PATH"
