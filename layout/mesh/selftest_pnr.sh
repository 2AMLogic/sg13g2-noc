#!/usr/bin/env bash
# Exercise checkpoint selection and publication through the mesh driver with a fixture route.
set -euo pipefail
src=$(cd "$(dirname "$0")/../.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
cd "$scratch"
mesh=layout/mesh
out=$mesh/out
report=$mesh/reports/place-and-route.json
work=$mesh/requests/.klt
stage=$work/place-and-route
mkdir -p "$out" "$mesh/requests" "$mesh/reports" layout/tile/out bin
cp "$src/layout/"{tools.json,pdk.json,lib.sh} layout/
cp "$src/$mesh/"{run.sh,pnr.sh} "$mesh/"
cp "$src/$mesh/requests/place-and-route.json" "$mesh/requests/"
cp "$src/$report" fixture-report.json
printf 'tile\n' > layout/tile/out/noc_tile.lef
(cd layout/tile/out && sha256sum noc_tile.lef > SHA256SUMS)
cat > bin/openroad <<'EOF'
#!/bin/sh
if [ "$1" = -version ]; then jq -r .openroad.version layout/tools.json; fi
EOF
chmod +x bin/openroad
export PATH="$PWD/bin:$PATH"
cat >> layout/lib.sh <<'EOF'

require_klt() { :; }
yosys() { jq -r .yosys.version_prefix layout/tools.json; }
python3() {
  if [[ $2 = */macro_inputs.py ]]; then cp fixture.def "$work/ring.def"; fi
}
klt_uvx() { :; }
klt() {
  if [[ $1 = pdk ]]; then
    echo 'version: fetched:0.3.0'
  elif [[ " $* " = *' --backend local '* ]]; then
    # Record both the klt arguments and the checkpoint it actually receives.
    { echo "$*"; ls "$stage"/*.commit.json 2>/dev/null || :; } > route-inputs
    touch "$stage/route.commit.json"
    cp fixture.gds "$stage/noc_mesh.gds"
    cat fixture-report.json
  fi
}
mv() {
  if [[ "${*: -2:1}" = */install.*/SHA256SUMS && -e fail-checksum-install ]]; then
    echo 'injected checksum install failure' >&2
    return 1
  fi
  command mv "$@"
}
EOF

assert_fresh() {
  if grep -Eq -- '--resume|\.commit\.json' route-inputs; then
    echo 'expected a fresh route' >&2
    exit 1
  fi
}
printf 'first floorplan\n' > fixture.def
printf 'old stream\n' > fixture.gds
mkdir -p "$stage"
touch "$stage/legacy.commit.json"
"$mesh/run.sh" --pnr
assert_fresh
"$mesh/run.sh" --pnr
grep -q -- --resume route-inputs
grep -q 'route.commit.json' route-inputs
printf 'different rows at the same path\n' > fixture.def
"$mesh/run.sh" --pnr
assert_fresh
"$mesh/run.sh" --pnr-check
assert_fresh

cp "$report" saved-report
cp "$out/SHA256SUMS" saved-sums
jq '.fixture = "replacement"' saved-report > fixture-report.json
printf 'new stream\n' > fixture.gds
touch fail-checksum-install
expect_install_failure() {
  if "$mesh/run.sh" --pnr > failure.log 2>&1; then
    echo 'expected the checksum install to fail' >&2
    exit 1
  fi
  grep -q 'injected checksum install failure' failure.log
}
expect_install_failure
cmp saved-report "$report"
cmp saved-sums "$out/SHA256SUMS"
(cd "$out" && sha256sum -c SHA256SUMS)
rm "$report" "$out/noc_mesh.gds" "$out/SHA256SUMS"
expect_install_failure
[[ ! -e "$report" && ! -e "$out/noc_mesh.gds" && ! -e "$out/SHA256SUMS" ]]
echo 'Mesh checkpoint and install checks passed'
