#!/usr/bin/env bash
# Hermetic checks: every self-test and drift check CI runs with no klt, PDK,
# simulator or network (issue #237). signoff.yml calls this script instead of
# one step per check, because the workflow is in item 10's hygiene inventory
# (attest/item10.json) and each edit to it costs a regenerated
# evidence/item10.json from a simulator host, while this script is in no
# inventory. One `check` line per command; every check runs even after one
# fails, and the exit status is 1 if any did.
#
# Usage:  verification/hermetic.sh
# Needs:  python3, flock, git, jq, sed, sha256sum.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 2

fails=0 failed=
check() { # command...: run it from the repo root, keep going, name it if it failed
  local rc
  echo "== $*"
  "$@"; rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "FAILED (exit $rc): $*" >&2
    fails=$((fails + 1)); failed="${failed}FAILED (exit $rc): $*
"
  fi
}

# Spec table and its machine-readable rendering agree: spec/noc.md section 1 vs
# spec/noc.rows.json (the rendering cited as item-6 evidence). No klt, no PDK:
# first check, fails fast.
check python3 -I spec/check-rows.py

# Bench harness anti-false-pass invariants still hold. Hermetic:
# cocotb_tools.runner is stubbed, so this needs neither cocotb nor Icarus. It is
# the only bench check CI can run -- item 9's cold start is local_only and
# carries its committed outcome.
check python3 -I verification/selftest_lib_bench.py
check python3 -I verification/selftest_mesh_gl.py

# Negative-control verdict of run.sh holds. Hermetic: iverilog and uvx are
# stand-ins on PATH, so this needs neither Icarus nor cocotb. It drives the real
# dispatcher (`run.sh all`, `run.sh endpoints-selftest`) and asserts that a
# negative control counts only when it exits 1 and names a tripped check -- a
# launcher that dies before the bench ran must not pass (issue #181).
check python3 -I verification/selftest_run_sh.py

# Mesh build declarations agree (bench vs klt request). Hermetic: run_bench.py
# is imported with cocotb_tools stubbed and never built or run, so this needs
# neither cocotb nor Icarus. It compares the bench's declaration (run_bench.py
# plus lib_bench.py's TIMESCALE/BUILD_ARGS) against klt-request-common.json
# field by field -- the duplication issue #109 left behind (issue #114).
check python3 -I verification/check_mesh_build_agreement.py

# fv.sh request assembly and bench imports resolve. Hermetic guard on the klt
# functional-verification path (issue #122), the driver of the attested item-5
# envelopes, which CI cannot run (item 9's cold start is local_only). fv.sh
# --emit-requests hands the checker its own request assembly and Python path,
# so a hoist like ecf7ae5 (bench_vocab) fails here instead of standing on
# main. No simulator, no cocotb, no klt, no network.
check python3 -I verification/check_fv_requests.py

# Tile netlist gate self-test holds. Hermetic: jq, sed, and sha256sum only --
# no synthesis, klt, yosys, or PDK. Guards shared netlist_body_sha256 /
# netlist_gate helpers in layout/lib.sh and committed tile synthesis metadata
# (issue #161). Also the tile's revision records (issue #268): each output is
# bound once, by out/SHA256SUMS or by the selected artifact manifest, and the
# committed reports are of the bound outputs. A store-held output is checked
# by digest alone, so this passes with no store access; it is not custody
# (layout/tile/custody.sh, which needs the broker).
check bash layout/tile/selftest.sh

# The fast mesh gate must catch a missing source row as well as changed file bytes.
check bash layout/mesh/selftest_check.sh

# Mesh netlist comparator regression controls hold. Hermetic: the comparator
# and its fixtures are Python only. Guards compare_netlists.py, the check
# behind the isomorphism claim in layout/README.md; until issue #237 nothing
# ran these controls.
check python3 -I layout/mesh/selftest_compare_netlists.py

if [ "$fails" -ne 0 ]; then
  echo "hermetic: $fails check(s) failed:" >&2
  printf '%s' "$failed" >&2
  exit 1
fi
echo "hermetic: all checks passed"
