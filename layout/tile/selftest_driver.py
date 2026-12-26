"""Exercise the real tile driver, LEF checker and LVS entry point without a fleet job or PDK."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TILE = Path(__file__).resolve().parent
JOB_ID = "klt-par-fixture"
DECK = "sha256:" + "1" * 64


def digest(data):
    return hashlib.sha256(data).hexdigest()


def stand_in(args):
    """Only the synthesis, remote transport and abstract tool are simulated."""
    tile = Path("layout/tile")
    req = tile / "requests"
    route = req / ".klt/place-and-route"
    trace = Path("calls")
    with trace.open("a") as log:
        print(*args, file=log)
    if args[0] == "pdk":
        print("version: fetched:0.3.0")
    elif args[0] == "synthesize":
        synth = req / ".klt/synthesize/tile"
        synth.mkdir(parents=True)
        shutil.copyfile("input.v", synth / "noc_tile_synth.v")
        print((tile / "reports/synthesize-klt0.10.9-src-only.json").read_text())
    elif "--submit-only" in args:
        route.mkdir(parents=True, exist_ok=True)
        if Path("interrupt-before-manifest").exists():
            sys.exit(143)
        submitted = route / "par-submit.json"
        submitted.write_text(json.dumps({"job_id": JOB_ID, "deck_content_hash": DECK,
                                         "target_stage": "route", "schema_version": 1}))
        Path("uploaded").write_bytes((req / "netlist/noc_tile_synth.v").read_bytes())
        if Path("interrupt-before-summary").exists():
            sys.exit(143)
        print(json.dumps({"job_id": JOB_ID, "manifest_path": str(submitted.resolve())}))
    elif "--attach" in args:
        manifest = json.loads(Path(args[args.index("--attach") + 1]).read_text())
        assert manifest["deck_content_hash"] == DECK
        route.mkdir(parents=True, exist_ok=True)
        if not Path("omit-gds").exists():
            (route / "noc_tile.gds").write_bytes(b"fixture GDS")
        if not Path("omit-netlist").exists():
            (route / "noc_tile.v").write_bytes(b"fixture as-built netlist")
        report = json.loads((TILE / "reports/place-and-route.json").read_text())
        report["environment"]["remote"]["job_id"] = JOB_ID
        report["provenance"]["input"]["content_hash"] = "sha256:" + digest(Path("uploaded").read_bytes())
        print(json.dumps(report))
    elif args[0] == "lef-abstract":
        shutil.copyfile("pins.lef", args[args.index("-o") + 1])
        print((TILE / "reports/lef-abstract.json").read_text())
    elif args[0] == "extract":
        spice = Path(args[args.index("-o") + 1])
        spice.write_bytes(b"fixture extracted netlist")
        gds = Path(args[1]).read_bytes()
        print(json.dumps({"status": "extracted", "netlist_sha256": digest(spice.read_bytes()),
                          "provenance": {"input": {"content_hash": "sha256:" + digest(gds)}},
                          "nets": [1, 2], "dead_metal": [3]}))
    elif args[0] == "lvs":
        verdict = json.loads(Path("verdict").read_text())
        print(json.dumps({"status": verdict[0], "mismatch_count": 0, "error_count": 0,
                          "power_connectivity": {"status": verdict[1]}, "net_correspondence": [1]}))
        sys.exit(0 if verdict[0] == "match" else 1)
    elif args[:2] != ["env-provenance", "lint-envelope"]:
        raise ValueError(args)


class CommittedTileTest(unittest.TestCase):
    def test_artifact_checksums_and_layout_provenance(self):
        out = TILE / "out"
        sums = subprocess.check_output(["sha256sum", "noc_tile.gds", "noc_tile.lef", "noc_tile.v"],
                                       cwd=out, text=True).splitlines()
        self.assertCountEqual(sums, (out / "SHA256SUMS").read_text().splitlines())

        gds_hash = sums[0].split()[0]
        report = json.loads((TILE / "reports/lef-abstract.json").read_text())
        layout = report["provenance"]["input"]
        self.assertEqual(layout["role"], "layout")
        self.assertEqual(layout["content_hash"], "sha256:" + gds_hash)

    def test_committed_lvs_reports_are_of_the_committed_artifacts(self):
        """GDS -> extracted netlist -> compare against the committed as-built netlist."""
        out, rep = TILE / "out", TILE / "reports"
        extract = json.loads((rep / "extract.json").read_text())
        lvs = json.loads((rep / "lvs.json").read_text())
        self.assertEqual(extract["provenance"]["input"]["content_hash"],
                         "sha256:" + digest((out / "noc_tile.gds").read_bytes()))
        self.assertEqual(lvs["environment"]["layout_sha256"], extract["netlist_sha256"])
        self.assertEqual(lvs["environment"]["reference_sha256"],
                         digest((out / "noc_tile.v").read_bytes()))
        self.assertIn("status", lvs)
        self.assertIn("status", lvs["power_connectivity"])


class TileDriverTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.tile = self.root / "layout/tile"
        self.req = self.tile / "requests"
        self.rep = self.tile / "reports"
        self.work = self.tile / ".klt"
        self.man = self.work / "batch/par-submit.json"
        self.req.mkdir(parents=True)
        self.rep.mkdir()
        for name in ("run.sh", "gen_request.py", "gen_socket.py", "check_abut.py"):
            shutil.copyfile(TILE / name, self.tile / name)
        for name in ("tools.json", "pdk.json", "sanitize.py", "lib.sh"):
            shutil.copyfile(TILE.parent / name, self.tile.parent / name)
        (self.root / "rtl").mkdir()
        shutil.copyfile(TILE.parents[1] / "rtl/noc_payload.vh", self.root / "rtl/noc_payload.vh")
        for name in ("par-submit.json", "synthesize-klt0.10.9-src-only.json", "synthesis-headers.sha256"):
            shutil.copyfile(TILE / "reports" / name, self.rep / name)
        shutil.copyfile(TILE / "requests/synthesize.json", self.req / "synthesize.json")
        with (self.tile.parent / "lib.sh").open("a") as lib:
            lib.write("""
require_klt() { :; }
yosys() { jq -r .yosys.version_prefix "$ROOT/layout/tools.json"; }
klt() { python3 -I "$TILE_TEST" --stand-in "$@"; }
mv() {
    if [[ -e fail-install && "${*: -1}" = "$OUT/SHA256SUMS" ]]; then return 1; fi
    command mv "$@"
}
""")
        self.body = b"module tile; endmodule\n"
        self.set_netlist(b"host-a", self.body)
        # Obstructions are irrelevant to a PIN check. Keep every actual pin.
        with (TILE / "out/noc_tile.lef").open() as lef, (self.root / "pins.lef").open("w") as pins:
            for line in lef:
                if line.startswith("  OBS"):
                    break
                pins.write(line)
            pins.write("END noc_tile\nEND LIBRARY\n")

    def set_netlist(self, host, body):
        (self.root / "input.v").write_bytes(b"/* Generated by Yosys " + host + b" */\n" + body)
        (self.rep / "netlist-body.sha256").write_text(digest(body) + "\n")

    def driver(self, *args, error=None):
        result = subprocess.run(["bash", self.tile / "run.sh", *args], cwd=self.root,
                                env={**os.environ, "TILE_TEST": str(Path(__file__).resolve())},
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False)
        if error:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn(error, result.stdout)
        else:
            self.assertEqual(result.returncode, 0, result.stdout)

    def test_changed_header_rejects_tile(self):
        header = self.root / "rtl/noc_payload.vh"
        header.write_bytes(header.read_bytes() + b"\n// changed header\n")
        self.driver("--submit", error="tile synthesis header differs")
        self.assertFalse(self.man.exists())

    def test_submission_and_cross_host_collection(self):
        archive = self.rep / "par-submit.json"
        original = archive.read_bytes()
        self.driver("--submit")
        self.assertEqual(archive.read_bytes(), original)
        manifest = json.loads(self.man.read_text())
        self.assertEqual(manifest["netlist_sha256"], digest((self.root / "input.v").read_bytes()))
        self.assertEqual(manifest["netlist_body_sha256"], digest(self.body))
        self.assertEqual(manifest["deck_content_hash"], DECK)
        for args in [(), ("--submit",)]:
            self.driver(*args, error="a submission is recorded")
        self.driver("--attach", "--fresh", error="cannot be combined")
        self.driver("--submit", "--attach", error="choose one")
        self.assertEqual((self.root / "calls").read_text().count("--submit-only"), 1)

        # Recover an interrupted manifest write from klt's original receipt.
        self.man.unlink()
        self.driver("--attach")
        self.assertEqual(json.loads(self.man.read_text()), manifest)

        # The collector gets only the portable receipt and a different build banner.
        receipt = self.man.read_bytes()
        shutil.rmtree(self.work)
        shutil.rmtree(self.req / ".klt")
        self.man.parent.mkdir(parents=True)
        self.man.write_bytes(receipt)
        self.set_netlist(b"host-b", self.body)
        self.driver("--attach")
        self.assertEqual(archive.read_bytes(), receipt)
        subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=self.tile / "out", check=True)
        self.driver("--attach")
        self.driver()  # a collected job permits the next bare submit+attach

    def test_interrupted_stdout_recovers_launched_job(self):
        (self.root / "interrupt-before-summary").touch()
        self.driver("--submit", error="submission failed")
        summary = self.man.parent / "submit.json"
        self.assertEqual(summary.read_bytes(), b"")
        self.driver("--submit", error="a submission is recorded")
        for stdout in (b"", b'{"job_id":'):
            with self.subTest(stdout=stdout):
                summary.write_bytes(stdout)
                self.driver("--attach")
                receipt = json.loads((self.rep / "par-submit.json").read_text())
                self.assertEqual(receipt["job_id"], JOB_ID)
                self.assertEqual(receipt["netlist_sha256"], digest((self.root / "uploaded").read_bytes()))
                self.assertTrue((self.man.parent / "collected").is_file())
                self.man.unlink()
        self.assertEqual((self.root / "calls").read_text().count("--submit-only"), 1)

    def test_interrupted_replacement_cannot_collect_old_manifest(self):
        self.driver()  # Leaves the first job's klt manifest in the request directory.
        canonical = self.req / ".klt/place-and-route/par-submit.json"
        old_manifest = canonical.read_bytes()
        archive = (self.rep / "par-submit.json").read_bytes()
        (self.root / "interrupt-before-manifest").touch()
        self.driver("--submit", error="submission failed")
        calls = (self.root / "calls").read_text()
        self.driver("--attach", error="no batch manifest")
        self.assertEqual((self.root / "calls").read_text(), calls)

        # An older driver's reservation could still have the previous manifest.
        canonical.write_bytes(old_manifest)
        os.utime(canonical, (1, 1))
        self.driver("--attach", error="manifest predates the saved submission hashes")
        self.assertEqual((self.root / "calls").read_text().count("--attach"), 1)
        self.assertEqual((self.rep / "par-submit.json").read_bytes(), archive)
        self.assertFalse((self.man.parent / "collected").exists())

    def test_mismatched_job_inputs_never_publish(self):
        self.driver("--submit")
        self.set_netlist(b"host-a", b"module other; endmodule\n")
        self.driver("--attach", error="current gated netlist body differs")
        self.assertNotIn("--attach", (self.root / "calls").read_text())
        self.set_netlist(b"host-a", self.body)
        (self.root / "uploaded").write_bytes(b"earlier netlist")
        self.driver("--attach", error="route response does not match")
        self.assertFalse((self.rep / "place-and-route.json").exists())
        self.assertFalse((self.tile / "out/noc_tile.gds").exists())

    def test_failed_writes(self):
        # Directories at file destinations fail even when run as root.
        bad_netlist = self.req / "netlist/noc_tile_synth.v"
        bad_netlist.mkdir(parents=True)
        self.driver("--submit", error="cannot stage the synthesized netlist")
        self.assertNotIn("--submit-only", (self.root / "calls").read_text())
        bad_netlist.rmdir()
        self.driver("--submit")
        stale = self.req / ".klt/place-and-route/noc_tile.gds"
        stale.write_bytes(b"old GDS")
        (self.root / "omit-gds").touch()
        self.driver("--attach", error="no routed GDS")
        (self.root / "omit-gds").unlink()
        # A netlist left by an earlier collection must not pass for this route's.
        (self.req / ".klt/place-and-route/noc_tile.v").write_bytes(b"old netlist")
        (self.root / "omit-netlist").touch()
        self.driver("--attach", error="no as-built netlist")
        (self.root / "omit-netlist").unlink()
        (self.work / "noc_tile.gds").unlink()  # staged before the netlist was missed
        for path, error in [(self.work / "noc_tile.gds", "cannot stage the routed GDS"),
                            (self.work / "noc_tile.v", "cannot stage the as-built netlist"),
                            (self.work / "SHA256SUMS", "could not write artifact checksums"),
                            (self.tile / "out/noc_tile.gds", "cannot install")]:
            path.mkdir()
            self.driver("--attach", error=error)
            path.rmdir()
            self.assertFalse((self.work / "batch/collected").exists())

        # Fail the final artifact rename after replacing GDS and LEF. Restore
        # the previous GDS and remove the newly installed LEF on rollback.
        gds = self.tile / "out/noc_tile.gds"
        gds.write_bytes(b"previous tile")
        (self.root / "fail-install").touch()
        self.driver("--attach", error="cannot install")
        self.assertEqual(gds.read_bytes(), b"previous tile")
        self.assertFalse((self.tile / "out/noc_tile.lef").exists())
        self.assertFalse((self.tile / "out/noc_tile.v").exists())
        self.assertFalse((self.work / "batch/collected").exists())

    def lvs(self, verdict, *args, code):
        (self.root / "verdict").write_text(json.dumps(verdict))
        result = subprocess.run(["bash", self.tile / "lvs.sh", *args], cwd=self.root,
                                env={**os.environ, "TILE_TEST": str(Path(__file__).resolve())},
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False)
        self.assertEqual(result.returncode, code, result.stdout)

    def test_lvs_entry_point_verdicts(self):
        shutil.copyfile(TILE / "lvs.sh", self.tile / "lvs.sh")
        shutil.copyfile(TILE / "requests/lvs.json", self.req / "lvs.json")
        with (self.tile.parent / "lib.sh").open("a") as lib:
            lib.write("""
klt_uvx() { # /usr/bin/time -q -f FORMAT -o FILE klt ARGS...
    echo "1.0 2000" > "$6"
    shift 7
    klt "$@"
}
""")
        self.driver()  # installs out/ and SHA256SUMS
        report = self.rep / "lvs.json"
        self.lvs(["match", "match"], code=0)
        self.assertEqual(json.loads(report.read_text())["net_correspondence_omitted"], 1)
        self.assertEqual(json.loads((self.rep / "extract.json").read_text())["nets_omitted"], 2)
        committed = report.read_bytes()

        # A scratch reference never touches the committed reports.
        scratch = self.root / "scratch.v"
        scratch.write_bytes(b"swapped")
        self.lvs(["mismatch", "match"], "--reference", str(scratch), "--reuse-extract", code=1)
        self.assertEqual(report.read_bytes(), committed)
        self.assertEqual((self.root / "calls").read_text().count("extract "), 1)

        self.lvs(["match", "mismatch"], code=1)
        self.lvs(["mismatch", "match"], code=1)
        self.assertEqual(json.loads(report.read_text())["status"], "mismatch")

        (self.tile / "out/noc_tile.v").write_bytes(b"edited")
        self.lvs(["match", "match"], code=2)

    def test_split_pin_with_aligned_mean_fails(self):
        lef = self.root / "pins.lef"
        rect = "RECT 166.4600 839.2800 166.6600 840.0000"
        text = lef.read_text()
        self.assertEqual(text.count(rect), 2)
        lef.write_text(text.replace(rect, "RECT 166.1600 839.2800 166.3600 840.0000", 1)
                       .replace(rect, "RECT 166.7600 839.2800 166.9600 840.0000", 1))
        self.driver(error="cr_out[0]: expected one distinct layer/rectangle, found 2")
        self.assertFalse((self.tile / "out/noc_tile.gds").exists())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--stand-in"]:
        stand_in(sys.argv[2:])
    else:
        unittest.main()
