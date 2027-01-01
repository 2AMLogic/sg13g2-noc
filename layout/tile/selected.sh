# Open an output of the selected tile revision (issue #268). Sourced by the tile checks
# after layout/lib.sh; needs ROOT, TILE, klt(), require_klt() and die().
#
# select_output NAME DIR   NAME is noc_tile.gds, noc_tile.lef or noc_tile.v. Sets
#   SEL_KIND  git | store, from layout/tile/revision.py
#   SEL_SHA   the sha256 the selected revision binds NAME at
#   SEL_PATH  a file that hashes to SEL_SHA: out/NAME for a Git output; DIR/NAME for a
#             store-held one, fetched on every call with `klt artifact get` (which writes
#             only bytes that verify against the manifest entry) and hashed again here
# A store-held output is never read from layout/tile/out: a file there is an older
# revision. A record that does not bind NAME, a refused or failed fetch and a digest
# mismatch all exit 2; nothing falls back to the checkout file.
select_output() {
  local name="$1" dir="$2" line ref got
  line="$(python3 -I "$TILE/revision.py" binding "$name")" || die "the selected revision does not bind $name"
  read -r SEL_KIND SEL_SHA ref <<< "$line"
  case "$SEL_KIND" in
    git) SEL_PATH="$TILE/out/$name" ;;
    store)
      SEL_PATH="$dir/$name"
      { mkdir -p "$dir" && rm -f "$SEL_PATH"; } || die "cannot stage $SEL_PATH"
      require_klt
      (cd "$ROOT" && klt artifact get "$ref" -o "$SEL_PATH" --format json) >&2 \
        || die "klt artifact get $ref failed; layout/tile/out/$name is not read in its place"
      ;;
    *) die "layout/tile/revision.py named no binding for $name" ;;
  esac
  [ -f "$SEL_PATH" ] || die "no $name at $SEL_PATH"
  got="$(sha256sum "$SEL_PATH" | cut -d' ' -f1)"
  [ "$got" = "$SEL_SHA" ] || die "$SEL_PATH hashes to $got; the selected revision binds $name at $SEL_SHA ($SEL_KIND)"
}
