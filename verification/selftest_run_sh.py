"""Hermetic self-test of verification/run.sh's negative-control verdict.

    python3 -I verification/selftest_run_sh.py     # exit 0 = every case holds

Run directly, not through verification/run.sh. This test drives the real
dispatcher -- `run.sh all`, the item-9 cold start, and `run.sh
endpoints-selftest` -- with `iverilog` and `uvx` replaced by stand-ins on
PATH, so it needs no simulator, no cocotb, no network, and builds nothing.
The stand-in `iverilog` reports the pinned version and the stand-in `uvx`
answers the cocotb version probe the same way; every `uvx ... python -I
<driver>` launch is handed back to this file's `--stub` entry point, which
plays the scenario under test and records the launch. What remains under test
is the shell verdict itself: the bench chain and the two negative-control
loops, exactly as the cold start runs them.

The verdict (issue #181): a negative control has tripped only if it exits 1
*and* prints a line `tripped: <check>` naming a check that invocation
observed -- the contract both drivers already keep (endpoints/run_bench.py,
mesh/run_bench.py). At 0c0f95c the endpoints loop (run.sh:50) accepted any
non-zero status whose output contained the substring `tripped:`, a weaker test
than exit 1 plus a `tripped: <check>` line; this change tightens both parts.
The mesh loop in `run.sh all` discarded the control's output and took any
non-zero status as a trip, so a launcher that died with exit 2 before the bench started -- no check
run, nothing tripped -- passed all three mesh controls, and the item-9 cold
start with them. The cases below are that reproduction and its siblings, for
both loops: a control that exits 0, one that exits 1 without naming a check,
and one that never launches must each fail the command, naming the control,
its status and what it printed. The positive benches are covered too, so the
shared verdict cannot have unhooked the chain in front of it.
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RUN_SH = HERE / "run.sh"
TOOLS = json.loads((ROOT / "layout" / "tools.json").read_text())

SCENARIO_ENV = "RUNSH_SELFTEST_SCENARIO"
LOG_ENV = "RUNSH_SELFTEST_LOG"
FAULTS = ("exit-0", "no-trip", "launch-fail")

# What `play` prints for a control; the cases assert run.sh reports it back.
LAUNCHER_DIED = "stub: launcher failed before the bench started"
BENCH_FAILED = "NEGATIVE CONTROL {neg}: bench failed as intended"
BENCH_PASSED = "NEGATIVE CONTROL {neg}: bench PASSED (control failed to trip!)"

# The launches a clean run must reach, in order: what proves the stand-ins
# were exercised rather than skipped.
ALL_LAUNCHES = ["endpoints -", "endpoints corrupt", "endpoints skipseq",
                "router -", "router -",            # DEPTH=4 then DEPTH=1
                "mesh -",
                "mesh NEG_DROP_CREDIT", "mesh NEG_CORRUPT", "mesh NEG_SKIPSEQ"]
SELFTEST_LAUNCHES = ["endpoints corrupt", "endpoints skipseq"]

FAILURES = []


def check(ok, what):
    """Record one assertion. Keeps going, so one run reports every break."""
    print(f"  {'ok  ' if ok else 'FAIL'}  {what}")
    if not ok:
        FAILURES.append(what)


def play(scenario, bench, neg):
    """-> (lines printed, exit status) for one stubbed launch under `scenario`.

    `clean`: every positive run passes; every control exits 1 and names a check.
    `<target>:<fault>`: the fault applies to the controls `target` names -- a
    bench, or `bench/NEG` for one control -- and to nothing else.
    `<bench>-positive-fails`: that bench's positive run exits 1.
    """
    if neg is None:
        if scenario == f"{bench}-positive-fails":
            return [f"stub: {bench} positive run failed"], 1
        return [f"stub: {bench} positive run passed"], 0
    fault = ""
    if scenario and ":" in scenario:
        target, fault = scenario.split(":", 1)
        if target not in (bench, f"{bench}/{neg}") or fault not in FAULTS:
            fault = ""
    if fault == "exit-0":
        return [BENCH_PASSED.format(neg=neg)], 0
    if fault == "launch-fail":
        return [LAUNCHER_DIED], 2
    lines = [BENCH_FAILED.format(neg=neg)]
    if fault != "no-trip":
        lines.append(f"  tripped: [stub-{bench}-check]")
    return lines, 1


def stub_main(argv):
    """The --stub entry point the stand-in uvx execs for every bench launch."""
    if not argv or not os.environ.get(SCENARIO_ENV) or LOG_ENV not in os.environ:
        print("selftest_run_sh --stub: launched outside the self-test", file=sys.stderr)
        return 99
    script, args = argv[0], argv[1:]
    bench = Path(script).parent.name
    neg = args[1] if args[:1] == ["--neg"] else None
    with open(os.environ[LOG_ENV], "a") as fh:
        fh.write(f"{bench} {neg or '-'}\n")
    lines, status = play(os.environ[SCENARIO_ENV], bench, neg)
    print("\n".join(lines))
    return status


def write_stubs(bin_dir):
    """Write the stand-in iverilog and uvx into `bin_dir`; both report the pins."""
    q = shlex.quote
    for name, text in (
        ("iverilog", "#!/usr/bin/env bash\n"
                     f"echo {q(TOOLS['icarus']['version_prefix'])}\n"),
        ("uvx", "#!/usr/bin/env bash\n"
                "# Stand-in for uvx, written by verification/selftest_run_sh.py: answers\n"
                "# the cocotb version probe with the pin and hands every bench launch to\n"
                "# the self-test's --stub entry point.\n"
                "set -u\n"
                "while [ $# -gt 0 ]; do\n"
                "  case \"$1\" in --quiet) shift ;; --python|--from) shift 2 ;; *) break ;; esac\n"
                "done\n"
                f"if [ \"${{1:-}}\" = cocotb-config ]; then echo {q(TOOLS['cocotb']['version'])}; exit 0; fi\n"
                "if [ \"${1:-}\" != python ] || [ \"${2:-}\" != -I ]; then\n"
                "  echo \"stub uvx: unexpected invocation: $*\" >&2; exit 99\n"
                "fi\n"
                "shift 2\n"
                f"exec {q(sys.executable)} -I {q(str(Path(__file__).resolve()))} --stub \"$@\"\n"),
    ):
        path = bin_dir / name
        path.write_text(text)
        path.chmod(0o755)


def run_sh(bin_dir, command, scenario):
    """Run the real dispatcher under `scenario`; -> (CompletedProcess, launches)."""
    log = bin_dir / "launches.log"
    log.write_text("")
    # The caller's NEG selects a control inside run.sh's mesh/router launches; an
    # inherited value would turn the clean cases into an `unknown NEG` failure.
    env = {k: v for k, v in os.environ.items() if k != "NEG"}
    env.update(PATH=f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
               **{SCENARIO_ENV: scenario, LOG_ENV: str(log)})
    proc = subprocess.run(["bash", str(RUN_SH), *command], cwd=ROOT, env=env,
                          capture_output=True, text=True)
    return proc, log.read_text().splitlines()


# (what, run.sh command, scenario, expected exit, what stderr must carry,
#  the launches the run must have reached, in order)
CASES = [
    ("all: every bench clean, every control trips -> exit 0",
     ["all"], "clean", 0, (), ALL_LAUNCHES),
    ("endpoints-selftest: both controls trip -> exit 0",
     ["endpoints-selftest"], "clean", 0, (), SELFTEST_LAUNCHES),
    ("all: a mesh control exits 0 -> exit 1",
     ["all"], "mesh:exit-0", 1,
     ("'mesh NEG_DROP_CREDIT'", "got exit 0", "0 tripped line", BENCH_PASSED.format(neg="NEG_DROP_CREDIT")),
     ALL_LAUNCHES[:7]),
    ("all: a mesh control exits 1 naming no check -> exit 1",
     ["all"], "mesh:no-trip", 1,
     ("'mesh NEG_DROP_CREDIT'", "got exit 1", "0 tripped line", BENCH_FAILED.format(neg="NEG_DROP_CREDIT")),
     ALL_LAUNCHES[:7]),
    ("all: a mesh control's launcher exits 2 -> exit 1",
     ["all"], "mesh:launch-fail", 1,
     ("'mesh NEG_DROP_CREDIT'", "got exit 2", "0 tripped line", LAUNCHER_DIED),
     ALL_LAUNCHES[:7]),
    ("all: the last mesh control exits 0 -> exit 1",
     ["all"], "mesh/NEG_SKIPSEQ:exit-0", 1,
     ("'mesh NEG_SKIPSEQ'", "got exit 0", BENCH_PASSED.format(neg="NEG_SKIPSEQ")),
     ALL_LAUNCHES),
    ("endpoints-selftest: a control exits 0 -> exit 1",
     ["endpoints-selftest"], "endpoints:exit-0", 1,
     ("'endpoints --neg corrupt'", "got exit 0", BENCH_PASSED.format(neg="corrupt")),
     SELFTEST_LAUNCHES),
    ("endpoints-selftest: a control exits 1 naming no check -> exit 1",
     ["endpoints-selftest"], "endpoints:no-trip", 1,
     ("'endpoints --neg skipseq'", "got exit 1", "0 tripped line", BENCH_FAILED.format(neg="skipseq")),
     SELFTEST_LAUNCHES),
    ("endpoints-selftest: a control's launcher exits 2 -> exit 1",
     ["endpoints-selftest"], "endpoints:launch-fail", 1,
     ("'endpoints --neg corrupt'", "got exit 2", LAUNCHER_DIED),
     SELFTEST_LAUNCHES),
    ("all: an endpoints control's launcher exits 2 -> exit 1",
     ["all"], "endpoints:launch-fail", 1,
     ("'endpoints --neg corrupt'", "got exit 2", LAUNCHER_DIED),
     ALL_LAUNCHES[:3]),
    ("all: a positive endpoints run fails -> exit 1, no control run",
     ["all"], "endpoints-positive-fails", 1, (), ALL_LAUNCHES[:1]),
    ("all: a positive router run fails -> exit 1, no control run",
     ["all"], "router-positive-fails", 1, (), ALL_LAUNCHES[:4]),
    ("all: a positive mesh run fails -> exit 1, no control run",
     ["all"], "mesh-positive-fails", 1, (), ALL_LAUNCHES[:6]),
]


def main():
    print(f"selftest: {RUN_SH} under stand-in iverilog and uvx")
    for tool in ("bash", "jq"):
        if shutil.which(tool) is None:
            sys.exit(f"selftest: {tool} not on PATH; run.sh needs it")
    if not RUN_SH.is_file():
        sys.exit(f"selftest: {RUN_SH} not found")

    with tempfile.TemporaryDirectory(prefix="selftest-run-sh-") as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        write_stubs(bin_dir)
        # A noexec mount makes bash skip the stand-ins and fall through to the
        # installed iverilog/uvx; refuse to run rather than call ambient tools.
        try:
            probe = subprocess.run([str(bin_dir / "iverilog")], capture_output=True, text=True)
            usable = (probe.returncode == 0
                      and TOOLS["icarus"]["version_prefix"] in probe.stdout)
        except OSError:
            usable = False
        if not usable:
            sys.exit(f"selftest: cannot execute scripts in {tmp} (noexec mount?); "
                     "set TMPDIR to an executable directory and rerun")
        for what, command, scenario, want_rc, stderr_must, launches in CASES:
            print(f"{what}  [{scenario}]")
            broken = len(FAILURES)
            proc, reached = run_sh(bin_dir, command, scenario)
            check(proc.returncode == want_rc,
                  f"run.sh {' '.join(command)} exits {want_rc} (got {proc.returncode})")
            check(reached == launches,
                  f"launched {len(launches)} bench run(s), as the cold start does"
                  + ("" if reached == launches else f" (got {reached})"))
            for needle in stderr_must:
                check(needle in proc.stderr, f"stderr reports {needle!r}")
            if len(FAILURES) > broken:
                for line in proc.stderr.splitlines():
                    print(f"  | {line}")

    if FAILURES:
        print(f"\nselftest: FAILED -- {len(FAILURES)} assertion(s) broken:")
        for what in FAILURES:
            print(f"  {what}")
        print("\nrun.sh no longer judges every negative control by one rule; see issue #181.")
        return 1
    print(f"\nselftest: ok -- {len(CASES)} case(s): a negative control counts only "
          "when it exits 1 and names a tripped check")
    return 0


if __name__ == "__main__":
    sys.exit(stub_main(sys.argv[2:]) if sys.argv[1:2] == ["--stub"] else main())
