"""Build the 2 x 2 mesh with Icarus and run test_mesh under cocotb.

Run by verification/run.sh inside a throwaway cocotb environment; do not call
directly. Usage: run_bench.py [--neg NEG_DEFINE | --gl [--inject-fault]]
Exit 0 only if every run passes at DEPTH 4 and DEPTH 1. With --neg, or with --gl
--inject-fault, the bench is expected to FAIL (exit 1) and names the check that
tripped. --gl builds the committed gate-level netlist instead of the RTL: zero
delay, DEPTH 4 set only, exit 2 on a stale netlist or an unverified cell model, and
it records the run in results-gl.json with the netlist's sha256.

The cocotb-launch scaffolding is shared with the endpoints and router drivers in
verification/lib_bench.py; what is here is only what this bench does differently.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RTL = ROOT / "rtl"
BUILD = HERE / "sim_build"
VOCAB = ROOT / "verification" / "common"   # the bench's shared scoreboard vocabulary
SOURCES = [RTL / f for f in ("noc_mesh.v", "noc_tile.v", "noc_router.v", "noc_tgen.v", "noc_tchk.v")]
NEGS = ("NEG_DROP_CREDIT", "NEG_CORRUPT", "NEG_SKIPSEQ")

# gate level (issue #69): the committed Yosys netlist, its synthesis report, and the
# PDK release whose sg13g2_stdcell Verilog models stand in for the cells
NETLIST = ROOT / "layout/mesh/netlist/noc_mesh.v"
SYNTHESIS = ROOT / "layout/mesh/reports/synthesize.json"
PDK = ROOT / "layout/pdk.json"
GL_MODES = ["sweep", "adversarial", "reset"]     # the netlist is synthesized at DEPTH 4
FAULT = ("sg13g2_xor2_1 ", "sg13g2_or2_1 ")       # --inject-fault: same pins, other function

# python -I keeps the script's directory off sys.path, so verification/ is added
# for this import and removed again right after (lib_bench.__doc__ says why).
sys.path.insert(0, str(ROOT / "verification"))
from lib_bench import build_and_run

del sys.path[0]


def run(name, modes, *, depth, neg="", sources=None, includes=None, parameters=None):
    return build_and_run(
        name=name,
        sources=sources or SOURCES,
        hdl_toplevel="noc_mesh",
        test_module="test_mesh",
        test_dir=HERE,
        build_root=BUILD,
        includes=[RTL] if includes is None else includes,
        defines={neg: "1"} if neg else None,
        parameters={"DEPTH": depth} if parameters is None else parameters,
        env={"MESH_MODES": ",".join(modes), "MESH_DEPTH": str(depth)},
        results_env="MESH_OUT",
        default=[],
    )


def report_control(label, result):
    """Exit 1 for a named trip, 0 for a clean pass, or 2 for an inconclusive run."""
    if result.ok and result.data and all(not r["problems"] for r in result.data):
        print(f"NEGATIVE CONTROL {label}: bench PASSED (control failed to trip!)")
        return 0
    if not result.failed:
        print(f"NEGATIVE CONTROL {label}: no failed cocotb test recorded", file=sys.stderr)
        return 2
    first = {}
    for r in result.data:
        for p in r["problems"]:
            match = re.match(r"\[[a-z][a-z0-9-]*\](?=\s|$)", p)
            if match:
                first.setdefault(match[0], p)
    if not first:
        print(f"NEGATIVE CONTROL {label}: bench failed without a named check", file=sys.stderr)
        return 2
    print(f"NEGATIVE CONTROL {label}: bench failed as intended")
    for kind in sorted(first):
        print(f"  tripped: {kind}")
        print(f"    {first[kind]}")
    return 1


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def gate_level(inject_fault):
    """Run the DEPTH 4 set, zero delay, on the committed gate-level netlist -- or on a
    corrupted copy of it that must fail. Exit 2 when the netlist or the PDK is unusable."""
    if subprocess.run(["bash", str(ROOT / "layout/mesh/check.sh")]).returncode != 0:
        print("run_bench: layout/mesh/check.sh failed; refusing to simulate a stale netlist", file=sys.stderr)
        sys.exit(2)
    pdk = json.loads(PDK.read_text())
    vdir = (Path(os.environ.get("PDK_ROOT", Path.home() / "share/pdk")) / pdk["variant"]
            / "libs.ref" / pdk["cell_library"] / "verilog")
    models = [vdir / "sg13g2_udp.v", vdir / "sg13g2_stdcell.v"]
    missing = [str(m) for m in models if not m.is_file()]
    if missing:
        print(f"run_bench: cell model(s) not found under PDK_ROOT: {', '.join(missing)} "
              f"(layout/pdk.json pins IHP-Open-PDK {pdk['release_tag']})", file=sys.stderr)
        sys.exit(2)
    model_hashes = {m.name: sha256(m) for m in models}
    for name, actual in model_hashes.items():
        expected = pdk["cell_model_sha256"][name]
        if actual != expected:
            print(f"run_bench: {name} sha256 mismatch for IHP-Open-PDK {pdk['release_tag']}: "
                  f"expected {expected}, found {actual}", file=sys.stderr)
            sys.exit(2)
    report = json.loads(SYNTHESIS.read_text())
    nsha = sha256(NETLIST)
    if nsha != report["netlist_sha256"]:
        print("run_bench: netlist sha256 does not match layout/mesh/reports/synthesize.json", file=sys.stderr)
        sys.exit(2)

    if inject_fault:
        with tempfile.TemporaryDirectory(prefix="noc-gl-fault-") as tmp:
            bad = Path(tmp) / NETLIST.name
            text = NETLIST.read_text()
            n = text.count(FAULT[0])
            want = report["instance_counts_by_type"][FAULT[0].strip()]
            if n == 0 or want % n:
                print(f"run_bench: fault matched {n} {FAULT[0].strip()} instances in the netlist text, which does "
                      f"not divide the {want} the synthesis report counts", file=sys.stderr)
                sys.exit(2)
            bad.write_text(text.replace(*FAULT))
            print(f"fault injected: {n} {FAULT[0].strip()} instances in the netlist text -> {FAULT[1].strip()} "
                  f"({want // n} copies each when elaborated, {want} in all)")
            result = run("gl_fault", GL_MODES, depth=4, sources=models + [bad],
                         includes=[], parameters={})
        sys.exit(report_control("gate-level netlist fault", result))

    t0 = time.monotonic()
    result = run("gl_d4", GL_MODES, depth=4, sources=models + [NETLIST], includes=[], parameters={})
    data = result.data
    if not data:
        print("run_bench: the gate-level bench wrote no results; nothing recorded", file=sys.stderr)
        sys.exit(1)
    n_bad = sum(1 for r in data if r["problems"])
    summary = {
        "note": "simulated (Icarus, zero-delay gate level: the committed Yosys sg13g2_stdcell netlist "
                "with the PDK cell models); DEPTH 4 set only, since the netlist is synthesized at "
                "DEPTH 4; same bench and scoreboard as results.json",
        "netlist": NETLIST.relative_to(ROOT).as_posix(),
        "netlist_sha256": nsha,
        "pdk_release_tag": pdk["release_tag"],
        "pdk_tarball_sha256": pdk["tarball_sha256"],
        "cell_model_sha256": model_hashes,
        "packets_per_node": 64,
        "runs": len(data),
        "runs_failed": n_bad,
        "wall_time_s": round(time.monotonic() - t0, 1),
    }
    (HERE / "results-gl.json").write_text(
        json.dumps({"summary": summary, "points": data}, indent=1, sort_keys=True) + "\n")
    print(f"{summary['runs']} gate-level runs, {n_bad} failed, {summary['wall_time_s']} s; "
          f"wrote {HERE / 'results-gl.json'}")
    sys.exit(0 if result.ok and n_bad == 0 else 1)


def main():
    # test_mesh imports bench_vocab, so verification/common/ goes on the path
    # alongside this bench's own directory -- and verification/ itself does not
    # (bench_vocab.__doc__ and lib_bench.__doc__ say why).
    sys.path.insert(0, str(VOCAB))
    sys.path.insert(0, str(HERE))
    args = sys.argv[1:]
    if args[:1] == ["--gl"]:
        if args[1:] not in ([], ["--inject-fault"]):
            print(f"usage: run_bench.py --gl [--inject-fault], not {' '.join(args)}", file=sys.stderr)
            sys.exit(2)
        gate_level(args[1:] == ["--inject-fault"])
    if args[:1] == ["--neg"]:
        neg = args[1]
        if neg not in NEGS:
            print(f"unknown negative control {neg}; one of {', '.join(NEGS)}", file=sys.stderr)
            sys.exit(2)
        result = run("neg_" + neg, ["neg"], depth=4, neg=neg)
        sys.exit(report_control(neg, result))

    allres = []
    good = True
    for name, modes, depth in [("d4", ["sweep", "adversarial", "reset"], 4),
                               ("d1", ["depth1", "reset"], 1)]:
        result = run(name, modes, depth=depth)
        good &= result.ok
        allres += result.data
    n_bad = sum(1 for r in allres if r["problems"])
    summary = {
        "note": "simulated (Icarus, noc_mesh 2 x 2, cfg broadcast to all four tiles); latency is "
                "generation to last flit accepted, in cycles; throughput is flits accepted per "
                "node per cycle from first generation to last accept",
        "packets_per_node": 64,
        "runs": len(allres),
        "runs_failed": n_bad,
    }
    (HERE / "results.json").write_text(
        json.dumps({"summary": summary, "points": allres}, indent=1, sort_keys=True) + "\n")
    print(f"{summary['runs']} runs, {n_bad} failed; wrote {HERE / 'results.json'}")
    sys.exit(0 if good and n_bad == 0 else 1)


if __name__ == "__main__":
    main()
