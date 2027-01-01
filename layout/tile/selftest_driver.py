"""Exercise the real tile driver, LEF checker, revision records and check entry points
without a fleet job, PDK or artifact store."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TILE = Path(__file__).resolve().parent
sys.path.insert(0, str(TILE))  # python3 -I leaves the script directory off sys.path
import revision  # noqa: E402

JOB_ID = "klt-par-fixture"
DECK = "sha256:" + "1" * 64
STORED = ("noc_tile.gds", "noc_tile.lef")
GET_GDS = "artifact get layout/tile/revisions/r2/manifest.json#layout/tile/out/noc_tile.gds"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def store_revision(root, stored=STORED, rev="r2"):
    """Record root's out/ as revision rev. The stored outputs leave the checkout for the
    stand-in store and are bound by a manifest; the rest stay Git outputs. -> {name: sha256}"""
    out, record, store = Path(root, revision.OUT), Path(root, revision.REVISIONS, rev), Path(root, "store")
    record.mkdir(parents=True)
    store.mkdir(exist_ok=True)
    sums = {name: digest((out / name).read_bytes()) for name in revision.OUTPUTS}
    entries = []
    for name in stored:
        data = (out / name).read_bytes()
        (store / sums[name]).write_bytes(data)
        (out / name).unlink()
        entries.append({"sha256": sums[name], "size": len(data), "kind": "evidence",
                        "producer": {"tool": "klt", "version": "0.10.9", "loom.repo": "2AMLogic/sg13g2-noc", "commit": None},
                        "uri": f"artifact:evidence/2AMLogic__sg13g2-noc/{sums[name][:2]}/{sums[name]}",
                        "name": f"{revision.OUT}/{name}", "media_type": "application/octet-stream"})
    if "noc_tile.lef" in stored:
        (record / revision.PINS).write_bytes(revision.cut_pins((store / sums["noc_tile.lef"]).read_bytes()))
    (record / "manifest.json").write_text(json.dumps({"schema_version": 1, "entries": entries}, indent=2))
    (out / "SHA256SUMS").write_text("".join(f"{sums[name]}  {name}\n" for name in revision.OUTPUTS if name not in stored))
    (out / "REVISION").write_text(rev + "\n")
    for name in ("tools.json", "pdk.json"):
        if not Path(root, "layout", name).exists():
            shutil.copyfile(TILE.parent / name, Path(root, "layout", name))
    summary = revision.write_summary(revision.worktree(root), "fixture route", "layout/tile/run.sh", ["layout/tile/lvs.sh"])
    (record / "summary.json").write_text(json.dumps(summary, indent=2))
    return sums


def broker(home, args):
    """The artifact store: home/store/<sha256> is an object, home/broker names a fault.
    Reports and exit codes are those of klt 0.10.9 (`artifact get`, broker-backed `artifact verify`)."""
    fault = (home / "broker").read_text() if (home / "broker").exists() else ""
    if fault in ("refused", "unreachable"):
        print(json.dumps({"schema_version": 1, "error": {"command": "artifact " + args[1], "code": "broker_" + fault}}),
              file=sys.stderr)
        sys.exit(1)
    manifest, _, name = args[2].partition("#")
    entries = json.loads(Path(manifest).read_text())["entries"]
    if args[1] == "get":
        entry, = [e for e in entries if e["name"] == name]
        blob = home / "store" / entry["sha256"]
        # klt writes only bytes that verify; "unverified" is a fetch that does not check.
        if not blob.exists() or (digest(blob.read_bytes()) != entry["sha256"] and fault != "unverified"):
            sys.exit(1)
        Path(args[args.index("-o") + 1]).write_bytes(blob.read_bytes())
        print(json.dumps({"schema_version": 1, "status": "verified", "sha256": entry["sha256"], "name": name}))
        return
    assert args[1] == "verify" and "--local" not in args, args
    rows = []
    for entry in entries:
        blob = home / "store" / entry["sha256"]
        status = ("missing" if not blob.exists() else "key_mismatch" if fault == "wrong-object"
                  else "ok" if digest(blob.read_bytes()) == entry["sha256"] else "hash_mismatch")
        rows.append({"sha256": entry["sha256"], "name": entry["name"], "size": entry["size"], "status": status})
    failed = sum(row["status"] != "ok" for row in rows)
    print(json.dumps({"schema_version": 1, "manifest": args[2], "status": "failed" if failed else "ok",
                      "entry_count": len(rows), "failed_count": failed, "entries": rows}))
    sys.exit(3 if failed else 0)


def stand_in(args):
    """Only the synthesis, remote transport, artifact store and layout tools are simulated."""
    home = Path(os.environ.get("TILE_HOME", "."))
    tile = Path("layout/tile")
    req = tile / "requests"
    route = req / ".klt/place-and-route"
    trace = home / "calls"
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
    elif args[0] == "artifact":
        broker(home, args)
    elif args[0] == "python":  # klt_uvx python: the DRC deck-probe layout, then drc_inject.py SRC DST
        Path(args[-1]).write_bytes(b"probe" if args[1] == "-c" else Path(args[-2]).read_bytes() + b" VIOLATION")
    elif args[0] == "drc":
        path = next(arg for arg in args[1:] if arg.endswith(".gds"))
        gds = Path(path).read_bytes()
        bad = b"VIOLATION" in gds
        print(json.dumps({"status": "violations" if bad else "clean", "violation_count": int(bad),
                          "rule_counts": {"topmetal1.space.1": 1} if bad else {}, "coverage": {"deck_scope": ["TM1"]},
                          "provenance": {"deck": {"content_hash": DECK},
                                         "input": {"content_hash": "sha256:" + digest(gds), "role": "layout"}},
                          "file": {"path": path, "scope": "repo"}}))
        sys.exit(3 if bad else 0)
    elif args[0] == "erc":
        gate = {"gate_id": 1, "net": "n1", "gate_area_um2": 1.0, "antenna_verdict": "violate",
                "levels": [{"layer": "Metal2", "verdict": "violate", "antenna_ratio": 300.0, "antenna_ratio_max": 200.0}]}
        Path(args[args.index("-o") + 1]).write_text(json.dumps({
            "status": "violations", "erc_status": "violations", "pdk": "ihp-sg13g2", "top": "noc_tile",
            "gate_count": 1, "gates": [gate],
            "provenance": {"klt_version": "0.10.9", "klayout_version": "0.30.14", "spec": {"content_hash": DECK},
                           "input": {"content_hash": "sha256:" + digest(Path(args[1]).read_bytes()), "role": "layout"}}}))
        sys.exit(3)
    elif args[:2] != ["env-provenance", "lint-envelope"]:
        raise ValueError(args)


class CommittedTileTest(unittest.TestCase):
    def test_committed_reports_are_of_the_selected_outputs(self):
        """Git outputs hash to out/SHA256SUMS; GDS -> LEF abstract; GDS -> extracted netlist ->
        LVS against the as-built netlist. A store-held output is taken at its manifest digest."""
        self.assertEqual(revision.check(revision.worktree()), [])


class RevisionRecordTest(unittest.TestCase):
    """What a checkout with no store access can and cannot conclude (issue #268)."""

    FILES = {"noc_tile.gds": b"GDS of revision 2",
             "noc_tile.lef": b"MACRO noc_tile\n  PIN a\n  END a\n  OBS\n  END\nEND noc_tile\nEND LIBRARY\n",
             "noc_tile.v": b"module noc_tile; endmodule\n"}

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / revision.OUT
        self.rep = self.root / revision.REPORTS
        self.record = self.root / revision.REVISIONS / "r2"
        self.out.mkdir(parents=True)
        self.rep.mkdir()
        for name, data in self.FILES.items():
            (self.out / name).write_bytes(data)
        self.sums = {name: digest(data) for name, data in self.FILES.items()}
        (self.out / "SHA256SUMS").write_text("".join(f"{sha}  {name}\n" for name, sha in self.sums.items()))
        layout = {"provenance": {"input": {"role": "layout", "content_hash": "sha256:" + self.sums["noc_tile.gds"]}}}
        self.reports = {"lef-abstract.json": layout, "extract.json": {**layout, "netlist_sha256": "5" * 64},
                        "lvs.json": {"status": "match", "power_connectivity": {"status": "match"},
                                     "environment": {"layout_sha256": "5" * 64, "reference_sha256": self.sums["noc_tile.v"]}}}
        for name, report in self.reports.items():
            (self.rep / name).write_text(json.dumps(report))
        self.read = revision.worktree(self.root)

    def edit(self, path, old, new):
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new))

    def test_tracked_outputs_must_be_present_and_unaltered(self):
        self.assertEqual(revision.check(self.read), [])
        for name, data in self.FILES.items():
            (self.out / name).write_bytes(data + b"!")
            self.assertIn(f"{name}: tracked file hashes to", "".join(revision.check(self.read)))
            (self.out / name).unlink()
            self.assertIn(f"{name}: tracked file is missing", "".join(revision.check(self.read)))
            (self.out / name).write_bytes(data)
        self.assertEqual(revision.check(self.read), [])

    def test_stored_outputs_check_offline_whether_absent_or_an_older_copy_remains(self):
        store_revision(self.root)
        self.assertEqual(revision.check(self.read), [])  # the GDS and LEF are absent
        pins = revision.selected_pins(self.read)
        self.assertEqual(pins, b"MACRO noc_tile\n  PIN a\n  END a\nEND noc_tile\nEND LIBRARY\n")
        (self.out / "noc_tile.gds").write_bytes(b"GDS of revision 1")
        (self.out / "noc_tile.lef").write_bytes(b"MACRO noc_tile\n  PIN older\n  END older\n  OBS\n  END\n")
        self.assertEqual(revision.check(self.read), [])  # older copies are neither read nor in the way
        self.assertEqual(revision.selected_pins(self.read), pins)
        bound = revision.bindings(self.read)[0]
        self.assertEqual({name: b["kind"] for name, b in bound.items()},
                         {"noc_tile.gds": "store", "noc_tile.lef": "store", "noc_tile.v": "git"})
        self.assertEqual(bound["noc_tile.gds"]["sha256"], self.sums["noc_tile.gds"])
        (self.out / "noc_tile.v").write_bytes(b"edited")  # a Git output of the same revision still gates
        self.assertIn("noc_tile.v: tracked file hashes to", "".join(revision.check(self.read)))

    def test_stale_reports_fail_against_a_stored_revision(self):
        store_revision(self.root)
        stale = "sha256:" + digest(b"GDS of revision 1")
        for name, path, value, problem in [
                ("lef-abstract.json", ("provenance", "input", "content_hash"), stale, "lef-abstract.json abstracts layout"),
                ("extract.json", ("provenance", "input", "content_hash"), stale, "extract.json extracted"),
                ("extract.json", ("netlist_sha256",), "6" * 64, "lvs.json layout_sha256 is not"),
                ("lvs.json", ("environment", "layout_sha256"), "6" * 64, "lvs.json layout_sha256 is not"),
                ("lvs.json", ("environment", "reference_sha256"), "6" * 64, "lvs.json reference_sha256 is not")]:
            with self.subTest(report=name, field=path):
                report = json.loads(json.dumps(self.reports[name]))
                level = report
                for key in path[:-1]:
                    level = level[key]
                level[path[-1]] = value
                (self.rep / name).write_text(json.dumps(report))
                self.assertIn(problem, "".join(revision.check(self.read)))
                (self.rep / name).write_text(json.dumps(self.reports[name]))
        self.assertEqual(revision.check(self.read), [])

    def test_missing_ambiguous_and_incorrect_bindings_are_refused(self):
        sums = store_revision(self.root)
        gds, path = sums["noc_tile.gds"], f"{revision.OUT}/noc_tile.gds"
        manifest, summary, rows = self.record / "manifest.json", self.record / "summary.json", self.out / "SHA256SUMS"
        saved = {file: file.read_bytes() for file in (manifest, summary, rows, self.out / "REVISION", self.record / revision.PINS)}
        entry = json.dumps(json.loads(manifest.read_text())["entries"][0], indent=2).replace("\n", "\n    ")

        def second_entry(name):
            return lambda: self.edit(manifest, entry, entry + ",\n    " + entry.replace(f'"{path}"', f'"{name}"'))
        cases = [
            ("bound by neither", (self.out / "REVISION").unlink),
            ("no layout/tile/revisions/r9/manifest.json", lambda: (self.out / "REVISION").write_text("r9\n")),
            ("out/REVISION must be one line", lambda: (self.out / "REVISION").write_text("../r2\n")),
            ("out/REVISION must be one line", lambda: (self.out / "REVISION").write_text("r2\nr1\n")),
            ("no layout/tile/revisions/r2/manifest.json", manifest.unlink),
            ("is not JSON", lambda: manifest.write_text("{")),
            ("binds no tile output", lambda: manifest.write_text('{"schema_version": 1, "entries": []}')),
            ("bound by neither", lambda: self.edit(manifest, f'"{path}"', '"layout/mesh/out/noc_mesh.gds"')),
            ("ambiguous, bound by out/SHA256SUMS and by", lambda: rows.write_text(f"{gds}  noc_tile.gds\n" + rows.read_text())),
            ("ambiguous, out/SHA256SUMS has two rows", lambda: rows.write_text(rows.read_text() * 2)),
            ("ambiguous, two entries are named", second_entry(path)),
            ("is not the output's path", lambda: self.edit(manifest, f'"{path}"', '"noc_tile.gds"')),
            ("is not the output's path", second_entry("layout/tile/noc_tile.gds")),
            ("is not a repository-relative path", lambda: self.edit(manifest, f'"{path}"', '"layout/tile/out/../out/noc_tile.gds"')),
            ("is not a repository-relative path", lambda: self.edit(manifest, f'"{path}"', f'"/{path}"')),
            ("sha256 must be 64 lowercase hex digits", lambda: self.edit(manifest, f'"sha256": "{gds}"', f'"sha256": "{gds[:63]}"')),
            ("uri must be artifact:<key>", lambda: self.edit(manifest, f'"sha256": "{gds}"', f'"sha256": "{"0" * 64}"')),
            ("uri must be artifact:<key>", lambda: self.edit(manifest, "artifact:evidence", "s3://bucket")),
            ("must carry exactly", lambda: self.edit(manifest, ',\n      "media_type": "application/octet-stream"', "")),
            ("is not '<sha256>", lambda: rows.write_text(rows.read_text().replace("  ", " *"))),
            ("no layout/tile/revisions/r2/summary.json", summary.unlink),
            ("summary.json lacks design_revision, command", lambda: self.edit(summary, '"fixture route"', '""') or
             self.edit(summary, '"command": "layout/tile/run.sh"', '"command": null')),
            ("is not the schema_version 1 summary of revision r2", lambda: self.edit(summary, '"revision": "r2"', '"revision": "r1"')),
            ("summary.json outputs differs from the bindings", lambda: self.edit(summary, gds, "0" * 64)),
            ("summary.json outputs differs from the bindings", lambda: self.edit(summary, '"storage": "git"', '"storage": "store"')),
            ("no layout/tile/revisions/r2/noc_tile.pins.lef", (self.record / revision.PINS).unlink),
            ("summary.json pins differs from the bindings", lambda: (self.record / revision.PINS).write_bytes(b"MACRO other\n")),
            ("summary.json pins differs from the bindings",
             lambda: self.edit(summary, f'"lef_sha256": "{sums["noc_tile.lef"]}"', f'"lef_sha256": "{"0" * 64}"')),
        ]
        for message, damage in cases:
            with self.subTest(message=message):
                damage()
                with self.assertRaises(revision.Unusable) as refused:
                    revision.check(self.read)
                self.assertIn(message, str(refused.exception))
                for file, data in saved.items():
                    file.write_bytes(data)
        self.assertEqual(revision.check(self.read), [])

    def regenerated(self, stored):
        """Regenerated bytes judged against the committed binding, with the store out of reach."""
        fresh = self.root / "regenerated"
        fresh.mkdir()
        for name, data in self.FILES.items():
            (fresh / name).write_bytes(data)
        if stored:
            store_revision(self.root, stored)

        def git(*args):
            subprocess.run(["git", "-C", self.root, "-c", "user.name=selftest", "-c", "user.email=selftest@example.invalid",
                            "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *args],
                           check=True, stdout=subprocess.DEVNULL)

        def regen():
            with contextlib.redirect_stdout(io.StringIO()):
                return revision.regen(fresh, "HEAD", self.root)
        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "baseline")
        self.assertEqual(regen(), 0)  # a match passes

        changed = bytearray(self.FILES["noc_tile.gds"])
        changed[0] ^= 1
        (fresh / "noc_tile.gds").write_bytes(changed)
        self.assertEqual(regen(), 1)  # a one-byte change fails

        # A re-run writes fresh checksums beside its outputs. They agree with the changed
        # bytes, and the working tree alone would pass them; the commit does not.
        old, new = self.sums["noc_tile.gds"], digest(changed)
        for file in (self.record / "manifest.json", self.record / "summary.json") if stored else (self.out / "SHA256SUMS",):
            self.edit(file, old, new)
        self.assertEqual(revision.bindings(self.read)[0]["noc_tile.gds"]["sha256"], new)
        self.assertEqual(regen(), 1)
        (fresh / "noc_tile.gds").unlink()
        self.assertEqual(regen(), 1)  # no bytes is not a match
        with self.assertRaises(revision.Unusable):
            revision.regen(fresh, "no-such-ref", self.root)

    def test_regenerated_git_output_is_compared_with_the_tracked_baseline(self):
        self.regenerated(())

    def test_regenerated_stored_output_is_compared_with_the_committed_manifest_entry(self):
        self.regenerated(STORED)

    def test_custody_is_only_the_brokers_ok_for_the_exact_entry(self):
        report = self.root / "verify.json"
        self.assertIsNone(revision.custody(self.read, "0", report))  # nothing is store-held
        sums = store_revision(self.root)
        manifest = "layout/tile/revisions/r2/manifest.json"
        rows = [{"sha256": sums[name], "name": f"{revision.OUT}/{name}", "size": len(self.FILES[name]), "status": "ok"}
                for name in STORED]
        good = {"schema_version": 1, "manifest": manifest, "status": "ok", "entry_count": 2, "failed_count": 0, "entries": rows}

        def verdict(exit_code="0", **changes):
            report.write_text(json.dumps({**good, **changes}))
            return "".join(revision.custody(self.read, exit_code, report))
        self.assertEqual(verdict(), "")
        self.assertIn("exited 1", verdict("1"))
        self.assertIn("not a broker-backed 'ok'", verdict(mode="local", root=str(self.root)))  # klt artifact verify --local
        self.assertIn("not a broker-backed 'ok'", verdict(manifest="layout/tile/revisions/r1/manifest.json"))
        self.assertIn("not a broker-backed 'ok'", verdict("3", status="failed"))
        for status in ("missing", "hash_mismatch", "key_mismatch", "size_mismatch"):
            self.assertIn(f"noc_tile.gds: the store did not verify entry {sums['noc_tile.gds']} (status ['{status}'])",
                          verdict(entries=[{**rows[0], "status": status}, rows[1]]))
        for other in ({"sha256": "0" * 64}, {"name": "noc_tile.gds"}, {"size": 1}):  # an ok for some other object
            self.assertIn("status not reported", verdict(entries=[{**rows[0], **other}, rows[1]]))
        self.assertIn("status not reported", verdict(entries=rows[:1]))
        report.write_text("")  # a refusal or an unreachable broker: klt prints no report
        self.assertEqual(revision.custody(self.read, "1", report),
                         ["klt artifact verify exited 1", "klt artifact verify printed no report"])
        # Records that agree offline establish nothing about the store.
        self.assertEqual(revision.check(self.read), [])
        self.assertTrue(revision.custody(self.read, "0", self.root / "never-ran.json"))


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
        for name in ("run.sh", "gen_request.py", "gen_socket.py", "check_abut.py", "revision.py", "selected.sh"):
            shutil.copyfile(TILE / name, self.tile / name)
        for name in ("tools.json", "pdk.json", "sanitize.py", "lib.sh"):
            shutil.copyfile(TILE.parent / name, self.tile.parent / name)
        for name in ("par-submit.json", "synthesize-klt0.10.9-src-only.json"):
            shutil.copyfile(TILE / "reports" / name, self.rep / name)
        shutil.copyfile(TILE / "requests/synthesize.json", self.req / "synthesize.json")
        with (self.tile.parent / "lib.sh").open("a") as lib:
            lib.write("""
require_klt() { :; }
yosys() { jq -r .yosys.version_prefix "$ROOT/layout/tools.json"; }
klt() { python3 -I "$TILE_TEST" --stand-in "$@"; }
klt_uvx() {
    if [ "$1" = python ]; then klt "$@"; return; fi  # DRC: the deck-probe layout and drc_inject.py
    echo "1.0 2000" > "$6"  # LVS: /usr/bin/time -q -f FORMAT -o FILE klt ARGS...
    shift 7
    klt "$@"
}
mv() {
    if [[ -e fail-install && "${*: -1}" = "$OUT/SHA256SUMS" ]]; then return 1; fi
    command mv "$@"
}
""")
        self.env = {**os.environ, "TILE_TEST": str(Path(__file__).resolve()), "TILE_HOME": str(self.root)}
        self.body = b"module tile; endmodule\n"
        self.set_netlist(b"host-a", self.body)
        # Obstructions are irrelevant to a PIN check. Keep every actual pin of the selected
        # LEF: cut from the tracked file, or the committed cut of a store-held one.
        (self.root / "pins.lef").write_bytes(revision.selected_pins(revision.worktree()))

    def set_netlist(self, host, body):
        (self.root / "input.v").write_bytes(b"/* Generated by Yosys " + host + b" */\n" + body)
        (self.rep / "netlist-body.sha256").write_text(digest(body) + "\n")

    def driver(self, *args, error=None):
        result = subprocess.run(["bash", self.tile / "run.sh", *args], cwd=self.root, env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False)
        if error:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn(error, result.stdout)
        else:
            self.assertEqual(result.returncode, 0, result.stdout)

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

    def script(self, name, *args, code=0, says=""):
        """Run a real tile check in the fixture checkout; its klt is the stand-in."""
        result = subprocess.run(["bash", self.tile / name, *args], cwd=self.root, env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False)
        self.assertEqual(result.returncode, code, result.stdout)
        self.assertIn(says, result.stdout)

    def lvs(self, verdict, *args, code, says=""):
        (self.root / "verdict").write_text(json.dumps(verdict))
        self.script("lvs.sh", *args, code=code, says=says)

    def checks(self):
        """Install the check entry points and a collected route: out/ and its SHA256SUMS."""
        for name in ("lvs.sh", "drc.sh", "drc_inject.py", "antenna.sh", "custody.sh", "pins.sh"):
            shutil.copyfile(TILE / name, self.tile / name)
        for name in ("lvs.json", "erc-antenna.json"):
            shutil.copyfile(TILE / "requests" / name, self.req / name)
        self.driver()

    def calls(self, *tools):
        return [line for line in (self.root / "calls").read_text().splitlines() if line.startswith(tools)]

    def input_hash(self, report):
        return json.loads((self.rep / report).read_text())["provenance"]["input"]["content_hash"]

    def test_tracked_gds_is_gated_by_its_checksum_row(self):
        self.checks()
        gds = self.tile / "out/noc_tile.gds"
        tracked = "sha256:" + digest(gds.read_bytes())
        self.lvs(["match", "match"], code=0)
        self.script("drc.sh")
        self.script("drc.sh", "--negative-control", says="negative control tripped: klt drc exit 3, topmetal1.space.1")
        self.script("antenna.sh")
        for report in ("extract.json", "drc.json", "erc-antenna-summary.json"):
            self.assertEqual(self.input_hash(report), tracked)
        self.script("pins.sh", says="abutment pairs checked: 280; problems: 0")
        self.assertEqual(self.calls("artifact"), [])  # Git holds every output: the store is not asked
        self.script("custody.sh", code=4, says="no output of the selected revision is store-held")
        ran = self.calls("extract", "lvs", "drc", "erc")
        for damage in (lambda: gds.write_bytes(b"altered GDS"), gds.unlink):
            damage()
            self.lvs(["match", "match"], code=2, says="does not match its SHA256SUMS")
            for name in ("drc.sh", "antenna.sh"):
                self.script(name, code=2, says="noc_tile.gds")
            self.script("drc.sh", "--negative-control", code=2)
        self.assertEqual(self.calls("extract", "lvs", "drc", "erc"), ran)

    def test_replay_opens_the_store_held_gds_not_the_older_checkout_file(self):
        self.checks()
        older = self.tile / "out/noc_tile.gds"
        stored = "sha256:" + digest(older.read_bytes())
        store_revision(self.root)
        older.write_bytes(b"older GDS")  # the previous revision, still at the path
        self.lvs(["match", "match"], code=0)
        self.script("drc.sh")
        self.script("drc.sh", "--negative-control", says="negative control tripped: klt drc exit 3, topmetal1.space.1")
        self.script("antenna.sh")
        for report in ("extract.json", "drc.json", "erc-antenna-summary.json"):
            self.assertEqual(self.input_hash(report), stored)
        self.assertEqual(json.loads((self.rep / "drc.json").read_text())["file"]["path"], "layout/tile/out/noc_tile.gds")
        fetches = self.calls("artifact")
        self.assertEqual(len(fetches), 4, fetches)  # lvs, drc, the drc control and antenna each fetched it
        self.assertTrue(all(line.startswith(GET_GDS + " -o ") for line in fetches), fetches)
        self.assertEqual(older.read_bytes(), b"older GDS")

        # --gds is gated by the manifest's digest: the older checkout file is refused by name too.
        self.script("drc.sh", "--gds", str(older), code=2, says="refusing to run DRC on it")
        restored = self.tile / "restored.gds"
        shutil.copyfile(self.work / "lvs/selected/noc_tile.gds", restored)
        self.script("drc.sh", "--gds", str(restored))
        self.assertEqual(self.input_hash("drc.json"), stored)

        # The verdicts and the extraction freshness check are those of the tracked case.
        self.lvs(["match", "mismatch"], code=1)
        self.lvs(["mismatch", "match"], code=1)
        extractions = len(self.calls("extract"))
        self.lvs(["match", "match"], "--reuse-extract", code=0, says="reusing")
        self.assertEqual(len(self.calls("extract")), extractions)
        extract = self.work / "lvs/extract.json"
        extract.write_text(extract.read_text().replace(stored, "sha256:" + digest(b"older GDS")))
        self.lvs(["match", "match"], "--reuse-extract", code=0)  # an extraction of another GDS is redone
        self.assertEqual(len(self.calls("extract")), extractions + 1)
        (self.tile / "out/noc_tile.v").write_bytes(b"edited")  # the Git output of the same revision
        self.lvs(["match", "match"], code=2, says="does not match its SHA256SUMS")

    def test_replay_with_every_output_store_held(self):
        """Nothing is pinned by out/SHA256SUMS: LVS fetches its reference netlist too, and the
        committed cut of the LEF's PIN blocks is compared with the stored LEF."""
        self.checks()
        netlist = digest((self.tile / "out/noc_tile.v").read_bytes())
        sums = store_revision(self.root, revision.OUTPUTS)
        self.assertEqual((self.tile / "out/SHA256SUMS").read_text(), "")
        for name in revision.OUTPUTS:
            (self.tile / "out" / name).write_bytes(b"older " + name.encode())
        self.lvs(["match", "match"], code=0)
        fetched = self.work / "lvs/selected/noc_tile.v"
        self.assertEqual(digest(fetched.read_bytes()), netlist)
        request = json.loads((self.work / "lvs/lvs-scratch-request.json").read_text())
        self.assertEqual(request["reference"]["netlist"], str(fetched))
        self.assertEqual(json.loads((self.rep / "lvs.json").read_text())["status"], "match")  # reports are still written
        self.assertEqual(self.input_hash("extract.json"), "sha256:" + sums["noc_tile.gds"])

        self.script("pins.sh", says="abutment pairs checked: 280; problems: 0")
        cut = self.tile / "revisions/r2" / revision.PINS
        blob, good = self.root / "store" / sums["noc_tile.lef"], cut.read_bytes()
        blob.write_bytes(blob.read_bytes().replace(b"PIN VDD", b"PIN VDX"))  # not the LEF the manifest names
        self.script("pins.sh", code=2, says="noc_tile.lef failed; layout/tile/out/noc_tile.lef is not read in its place")
        # A cut of some other LEF, recorded consistently: only the stored bytes show it.
        stale = good.replace(b"PIN VDD", b"PIN VDX")
        cut.write_bytes(stale)
        summary = self.tile / "revisions/r2/summary.json"
        summary.write_text(summary.read_text().replace(digest(good), digest(stale)))
        self.assertEqual(revision.bindings(revision.worktree(self.root))[1]["pins"], f"{revision.REVISIONS}/r2/{revision.PINS}")
        blob.write_bytes(self.root.joinpath("pins.lef").read_bytes())
        self.script("pins.sh", code=1, says="is not the PIN blocks of the store-held LEF")

    def test_replay_stops_when_the_store_does_not_yield_the_selected_bytes(self):
        self.checks()
        sums = store_revision(self.root)
        older = self.tile / "out/noc_tile.gds"
        older.write_bytes(b"older GDS")
        blob, fault = self.root / "store" / sums["noc_tile.gds"], self.root / "broker"
        good = blob.read_bytes()
        ran = self.calls("extract", "lvs", "drc", "erc", "python")
        failed = "noc_tile.gds failed; layout/tile/out/noc_tile.gds is not read in its place"
        for says, damage in [(failed, lambda: fault.write_text("refused")),
                             (failed, lambda: fault.write_text("unreachable")),
                             (failed, blob.unlink),  # the store has no such object
                             (failed, lambda: blob.write_bytes(b"another object")),  # klt get: hash_mismatch
                             ("the selected revision binds noc_tile.gds at " + sums["noc_tile.gds"],
                              lambda: (blob.write_bytes(b"older GDS"), fault.write_text("unverified")))]:
            with self.subTest(says=says, fault=fault.read_text() if fault.exists() else "object"):
                damage()
                self.lvs(["match", "match"], code=2, says=says)
                for args in (["drc.sh"], ["drc.sh", "--negative-control"], ["antenna.sh"]):
                    self.script(*args, code=2, says=says)
                blob.write_bytes(good)
                fault.unlink(missing_ok=True)
        self.assertEqual(self.calls("extract", "lvs", "drc", "erc", "python"), ran)  # no check ran on anything
        self.assertEqual(older.read_bytes(), b"older GDS")
        self.script("drc.sh")  # and the store, restored, is read again

    def test_custody_script_passes_only_on_the_brokers_ok(self):
        self.checks()
        sums = store_revision(self.root)
        blob, fault = self.root / "store" / sums["noc_tile.lef"], self.root / "broker"
        good = blob.read_bytes()
        self.script("custody.sh", says="custody: the store holds every store-held output of the selected revision")
        self.assertEqual(self.calls("artifact"), ["artifact verify layout/tile/revisions/r2/manifest.json --format json"])
        for says, damage in [("klt artifact verify exited 1", lambda: fault.write_text("refused")),
                             ("klt artifact verify exited 1", lambda: fault.write_text("unreachable")),
                             ("(status ['key_mismatch'])", lambda: fault.write_text("wrong-object")),
                             ("(status ['missing'])", blob.unlink),
                             ("(status ['hash_mismatch'])", lambda: blob.write_bytes(b"another object"))]:
            with self.subTest(says=says):
                damage()
                self.script("custody.sh", code=1, says=says)
                blob.write_bytes(good)
                fault.unlink(missing_ok=True)
        # The records still agree offline, and a layout regenerated to the digest is at hand:
        # neither is the store's answer.
        (self.tile / "out/noc_tile.lef").write_bytes(good)
        blob.unlink()
        self.assertEqual(revision.bindings(revision.worktree(self.root))[0]["noc_tile.lef"]["sha256"], digest(good))
        self.script("custody.sh", code=1, says="(status ['missing'])")

    def test_lvs_entry_point_verdicts(self):
        shutil.copyfile(TILE / "lvs.sh", self.tile / "lvs.sh")
        shutil.copyfile(TILE / "requests/lvs.json", self.req / "lvs.json")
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
