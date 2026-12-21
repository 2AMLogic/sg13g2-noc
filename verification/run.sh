#!/usr/bin/env bash
# Verification entry point. Dispatches on the first argument so several
# benches can share one file.
#
#   verification/run.sh endpoints              loopback sweep (issue #19); exit 0 = all runs clean
#   verification/run.sh endpoints --neg KIND   negative control, KIND = corrupt | skipseq;
#                                              exits NON-zero and names the check that tripped
#   verification/run.sh endpoints-selftest     runs both controls, exit 0 only if both trip
#   verification/run.sh router                 router bench (issue #18), DEPTH=4 then DEPTH=1
#   NEG=NEG_YX_TURN|NEG_DROP_CREDIT verification/run.sh router
#                                              negative control; exits 1 and names the check
#   verification/run.sh mesh                   2 x 2 mesh scoreboard bench (issue #25), DEPTH=4 then DEPTH=1
#   NEG=NEG_DROP_CREDIT|NEG_CORRUPT|NEG_SKIPSEQ verification/run.sh mesh
#                                              negative control; exits 1 and names the check
#   verification/run.sh mesh-gl                the same bench, zero delay, on the committed gate-level
#                                              netlist (issue #69), DEPTH 4 set only; exit 2 if
#                                              layout/mesh/check.sh fails or PDK model pins do not match
#   verification/run.sh mesh-gl --inject-fault negative control; a temp copy of the netlist with one
#                                              cell type swapped; exits 1 and names the check
#   verification/run.sh all                    every bench behind a claimed number, then the
#                                              mesh controls (item-9 cold start); expect_trip()
#                                              judges each control: exit 1 and a named trip
#
# cocotb is never installed on the host. It is provisioned per run in a
# throwaway uvx environment at the version pinned in layout/tools.json;
# iverilog comes from the worker (version checked against the same file).
# Both pins are checked once per invocation, before any dispatch: each mode
# below is a shell function, so `all` calls the other modes instead of
# re-entering this script, and the cold start probes each version once
# however many drivers it launches.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOOLS="$ROOT/layout/tools.json"
# pinned-toolchain preamble (die, check_pin, icarus/klt pins) comes from layout/lib.sh;
# the RTL modes never touch the PDK, and the one that does (mesh-gl, for the cell
# models) resolves PDK_ROOT in its driver, so the PDK exports are skipped
LAYOUT_LIB_SKIP_PDK=1
. "$ROOT/layout/lib.sh"

COCOTB_VER="$(jq -r .cocotb.version "$TOOLS")"
[ -n "$COCOTB_VER" ] && [ "$COCOTB_VER" != null ] || die "cocotb version not pinned in layout/tools.json"
COCOTB_PY="$(jq -r .cocotb.python "$TOOLS")"
[ -n "$COCOTB_PY" ] && [ "$COCOTB_PY" != null ] || die "cocotb python not pinned in layout/tools.json"
check_pin icarus "$(jq -r .icarus.version_prefix "$TOOLS")" "$(iverilog -V 2>&1 | head -1)"

cocotb_py() { uvx --quiet --python "$COCOTB_PY" --from "cocotb==$COCOTB_VER" python -I "$@"; }
got="$(uvx --quiet --python "$COCOTB_PY" --from "cocotb==$COCOTB_VER" cocotb-config --version 2>&1 | tail -1)"
[ "$got" = "$COCOTB_VER" ] || die "cocotb mismatch: pinned '$COCOTB_VER', environment reports '$got'"

endpoints() {
  cocotb_py "$ROOT/verification/endpoints/run_bench.py" "$@"
}

# expect_trip NAME COMMAND...: run one negative control and judge it by the
# drivers' contract (endpoints/run_bench.py, mesh/run_bench.py): exit 1, and a
# line `tripped: <check>` naming a check this invocation observed. Exit 0 is a
# control that did not trip; any other status is a launcher that failed before
# the bench ran. Both fail the self-test -- a control that never ran must not
# pass by failing -- and the verdict says which, with everything it printed.
expect_trip() {
  local name="$1" out r trips; shift
  out="$("$@" 2>&1)"; r=$?
  echo "$out" | grep -E 'NEGATIVE CONTROL|tripped:'
  trips="$(echo "$out" | grep -cE '^[[:space:]]*tripped:[[:space:]]*[^[:space:]]')"
  if [ "$r" -ne 1 ] || [ "$trips" -eq 0 ]; then
    { echo "selftest: negative control '$name' must exit 1 and name a tripped check; got exit $r, $trips tripped line(s)"
      echo "$out" | sed 's/^/  | /'; } >&2
    return 1
  fi
}

endpoints_selftest() {
  local rc=0 k
  for k in corrupt skipseq; do
    expect_trip "endpoints --neg $k" endpoints --neg "$k" || rc=1
  done
  return $rc
}

router() {
  local neg="${NEG:-}" rc=0 depth
  case "$neg" in ""|NEG_YX_TURN|NEG_DROP_CREDIT) ;; *) die "unknown NEG '$neg'";; esac
  for depth in 4 1; do
    echo "== router DEPTH=$depth NEG=${neg:--}"
    cocotb_py "$ROOT/verification/router/runner.py" "$depth" "$neg" || rc=1
    [ $rc -eq 0 ] || break
  done
  return $rc
}

mesh() {
  local neg="${NEG:-}"
  case "$neg" in
    "") cocotb_py "$ROOT/verification/mesh/run_bench.py" ;;
    NEG_DROP_CREDIT|NEG_CORRUPT|NEG_SKIPSEQ) cocotb_py "$ROOT/verification/mesh/run_bench.py" --neg "$neg" ;;
    *) die "unknown NEG '$neg'" ;;
  esac
}

# mesh-gl: the mesh bench of record, zero delay, on the committed gate-level netlist
# (issue #69). Not part of `all`: at gate level the DEPTH 4 set alone runs for about
# twenty minutes, several times the whole RTL cold start (verification/README.md has
# the measured runtime).
mesh_gl() {
  case "${1:-}" in
    "") cocotb_py "$ROOT/verification/mesh/run_bench.py" --gl ;;
    --inject-fault) cocotb_py "$ROOT/verification/mesh/run_bench.py" --gl --inject-fault ;;
    *) die "unknown mesh-gl option '${1:-}'" ;;
  esac
}

# mesh_control NEG: the mesh bench under one control's NEG, which stands in for
# the caller's for that launch alone (dynamic scope) and leaves it untouched.
mesh_control() {
  local NEG="$1"
  mesh
}

all() {
  # A subshell: a mode that die()s exits 2, which must end `all` as its own
  # exit 1 (as a child script's status did), not exit 2 from `all` itself.
  ( endpoints && endpoints_selftest && router && mesh ) || return 1
  local n
  for n in NEG_DROP_CREDIT NEG_CORRUPT NEG_SKIPSEQ; do
    expect_trip "mesh $n" mesh_control "$n" || return 1
  done
  return 0
}

case "${1:-}" in
  endpoints) shift; endpoints "$@" ;;
  endpoints-selftest) endpoints_selftest ;;
  router) router ;;
  mesh) mesh ;;
  mesh-gl) shift; mesh_gl "$@" ;;
  all) all ;;
  *) echo "usage: $0 endpoints [--neg corrupt|skipseq] | endpoints-selftest | router | mesh | mesh-gl [--inject-fault] | all" >&2; exit 2 ;;
esac
