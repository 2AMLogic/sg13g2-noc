#!/usr/bin/env bash
# DRC of the committed routed tile, noc_tile.gds (issue #245): check the GDS against the
# sha256 the selected revision binds it at (layout/tile/revision.py: its out/SHA256SUMS
# row, or for a store-held GDS its manifest entry, in which case the bytes are fetched
# with `klt artifact get` and out/noc_tile.gds is not read, issue #268), then
# `klt drc --deck sg13g2` at the pinned klt. The mesh is issue #27.
# Writes:
#   layout/tile/reports/drc.json                    klt envelope for the committed GDS
#   layout/tile/reports/drc-negative-control.json   the same path on a scratch copy with
#                                                   one TopMetal1 spacing violation
#
# Usage:  layout/tile/drc.sh                     committed GDS -> reports/drc.json
#         layout/tile/drc.sh --negative-control  scratch copy -> must exit 3 naming the rule
#                    The control runs that one rule (klt drc --rules): the full deck takes
#                    over an hour here, and the control asks whether this path fails.
#         --batch    one batch job instead of this host. It asserts the pinned deck's
#                    hash, so it fails while the fleet runner's klt carries other
#                    sg13g2 deck bytes (it did on 2026-12-25, after 34 min).
#         The default is this host, at the pinned klt: one single-threaded process, tens
#         of minutes on the full tile.
#         --gds P    check P in place of the selected GDS. The hash gate still applies.
# Exit:   klt drc's own for the committed GDS (0 clean or clean_partial, 3 violations,
#         4 nothing checked, 1 run failure); 2 on a refused input or pin mismatch.
#         --negative-control exits 0 only if the control trips as described.
# Needs:  git, jq, python3, sha256sum; klt: uvx at the pinned PyPI version
#         (layout/tools.json). --batch: KLT_BATCH_PROVISION_SCRIPT or batch-fleet.env.
#         A store-held GDS: KLT_ARTIFACT_BROKER.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TILE="$ROOT/layout/tile"
OUT="$TILE/reports"
RULE=topmetal1.space.1
. "$ROOT/layout/lib.sh"
. "$TILE/selected.sh"

backend=local control=0 gds=""
while [ $# -gt 0 ]; do
  case "$1" in
    --batch) backend=batch ;;
    --negative-control) control=1 ;;
    --gds) [ $# -ge 2 ] || die "--gds needs a path"; gds="$2"; shift ;;
    *) die "unknown argument '$1'" ;;
  esac
  shift
done

pinned_sha256() { python3 -I "$TILE/revision.py" binding noc_tile.gds | cut -d' ' -f2; }
hash_gate() { # gds: refuse anything but the tile the selected revision binds
  local got want
  want="$(pinned_sha256)"
  got="$(sha256sum "$1" | cut -d' ' -f1)"
  [ -n "$want" ] && [ "$got" = "$want" ] || die "$1 hashes to $got, the selected revision binds noc_tile.gds at ${want:-nothing}; refusing to run DRC on it"
}

T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
root="$ROOT"
if [ -n "$gds" ]; then
  [ -f "$gds" ] || die "no GDS at $gds"
  gds="$(cd "$(dirname "$gds")" && pwd)/$(basename "$gds")"
  [ "$control" = 1 ] || hash_gate "$gds"
else
  # A store-held GDS is fetched at its manifest name into a scratch git checkout (the
  # batch backend uploads git-tracked files only), so the report names the same path.
  select_output noc_tile.gds "$T/selected/layout/tile/out"
  gds="$SEL_PATH"
  if [ "$SEL_KIND" = store ]; then
    root="$T/selected"
    git -C "$root" init -q && git -C "$root" add layout/tile/out/noc_tile.gds || die "could not track the fetched GDS"
  fi
fi

require_klt
stamp="$(klt pdk find --pdk "$PDK" 2>&1 | sed -n 's/^version: //p')"
check_pin pdk "$(jq -r .klt_pdk_version_stamp "$ROOT/layout/pdk.json")" "$stamp"


# The deck hash of the pinned klt, from a run on a one-shape layout, so that a --batch
# runner, which has its own klt, must run the same deck bytes.
klt_uvx python -c 'import sys, klayout.db as db
l = db.Layout(); l.create_cell("probe").shapes(l.layer(8, 0)).insert(db.Box(0, 0, 1000, 1000)); l.write(sys.argv[1])' "$T/probe.gds" \
  || die "could not write the deck-probe layout"
klt drc --deck sg13g2 --pdk "$PDK" "$T/probe.gds" --format json > "$T/probe.json"
deck="$(jq -r '.provenance.deck.content_hash // empty' "$T/probe.json")"
[ -n "$deck" ] || die "the pinned klt reported no sg13g2 deck hash"

run_drc() { # batch_root gds_relative_to_it report [rules]: the one DRC path, both modes
  local args=(--deck sg13g2 --pdk "$PDK" --expect-deck-hash "$deck" --portable-paths --format json)
  if [ "$backend" = batch ]; then
    args+=(--backend batch --batch-root "$1" --batch-include "$2" --batch-timeout-s 3400 --wait-for-capacity 600)
  else
    args+=(--backend local)
  fi
  [ -z "${4:-}" ] || args+=(--rules "$4")
  local rc start=$SECONDS
  (cd "$1" && klt drc "$2" "${args[@]}") > "$3" 2> "$3.err"
  rc=$?
  echo "$DIE_PREFIX: klt drc ($backend) exit $rc after $((SECONDS - start)) s wall clock" >&2
  # klt prints its error envelope on stderr; a failed run leaves no report to commit
  if ! jq -e .coverage "$3" >/dev/null 2>&1; then cat "$3" "$3.err" >&2; return 1; fi
  return $rc
}

install_report() { # fresh committed
  python3 -I "$ROOT/layout/sanitize.py" "$ROOT" "$PDK_ROOT" "$1"
  klt env-provenance lint-envelope "$1" >&2 || die "report carries absolute host paths"
  mkdir -p "$OUT"
  cp "$1" "$2"
}

summary() { # report
  jq -r '"drc: \(.status) violations=\(.violation_count) rule_counts=\(.rule_counts) layers_in_stream_without_rules=\(.coverage.layers_in_stream_without_rules) rules_skipped=\(.coverage.rules_skipped) deck_scope=\(.coverage.deck_scope) deck=\(.provenance.deck.content_hash) input=\(.provenance.input.content_hash)"' "$1"
}

input_matches() { # report gds: DRC read the bytes we hashed
  [ "$(jq -r .provenance.input.content_hash "$1")" = "sha256:$(sha256sum "$2" | cut -d' ' -f1)" ] \
    || die "report input hash $(jq -r .provenance.input.content_hash "$1") is not that of $2"
}

if [ "$control" = 0 ]; then
  case "$gds" in "$root"/*) ;; *) die "--gds must be inside the checkout" ;; esac
  run_drc "$root" "${gds#"$root"/}" "$T/drc.json"; rc=$?
  [ -s "$T/drc.json" ] && jq -e .coverage "$T/drc.json" >/dev/null 2>&1 || exit "$rc"
  input_matches "$T/drc.json" "$gds"
  install_report "$T/drc.json" "$OUT/drc.json"
  summary "$OUT/drc.json"
  exit "$rc"
fi

# --- negative control -------------------------------------------------------
# A scratch git checkout, because the batch backend uploads git-tracked files only.
mkdir "$T/scratch"
klt_uvx python -I "$TILE/drc_inject.py" "$gds" "$T/scratch/noc_tile_violation.gds" || die "could not inject the violation"
git -C "$T/scratch" init -q && git -C "$T/scratch" add noc_tile_violation.gds || die "could not track the scratch GDS"
( hash_gate "$T/scratch/noc_tile_violation.gds" ) 2>/dev/null
[ $? = 2 ] || die "negative control: the hash gate accepted the modified copy"
echo "$DIE_PREFIX: hash gate refuses the modified copy (as it must); running DRC on it anyway" >&2
run_drc "$T/scratch" noc_tile_violation.gds "$T/control.json" "$RULE"; rc=$?
[ "$rc" = 3 ] || die "negative control: klt drc exited $rc, wanted 3"
input_matches "$T/control.json" "$T/scratch/noc_tile_violation.gds"
jq -e --arg r "$RULE" '(.rule_counts[$r] // 0) >= 1' "$T/control.json" >/dev/null || die "negative control: klt drc exited 3 without naming $RULE"
install_report "$T/control.json" "$OUT/drc-negative-control.json"
summary "$OUT/drc-negative-control.json"
echo "$DIE_PREFIX: negative control tripped: klt drc exit 3, $RULE"
