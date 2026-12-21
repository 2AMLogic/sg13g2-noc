"""Exercise the gate-level model pins and fault-control verdict without a simulator."""
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from selftest_lib_bench import install_cocotb_stub

state, _, _ = install_cocotb_stub()
sys.path.insert(0, str(HERE / "mesh"))
import run_bench as mesh


class GateLevelControl(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        pdk = json.loads(mesh.PDK.read_text())
        self.models = root / pdk["variant"] / "libs.ref" / pdk["cell_library"] / "verilog"
        self.models.mkdir(parents=True)
        for name in pdk["cell_model_sha256"]:
            model = self.models / name
            model.write_text(f"// fixture: {name}\n")
            pdk["cell_model_sha256"][name] = hashlib.sha256(model.read_bytes()).hexdigest()
        pins = root / "pdk.json"
        pins.write_text(json.dumps(pdk))
        for change in (patch.dict(os.environ, PDK_ROOT=str(root)),
                       patch.object(mesh, "PDK", pins), patch.object(mesh, "BUILD", root / "build")):
            change.start()
            self.addCleanup(change.stop)
        state.built = state.tested = state.build_raises = False
        state.results = (0, 0)
        state.on_test = None

    def control(self, status):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output), self.assertRaises(SystemExit) as exit_:
            mesh.gate_level(inject_fault=True)
        self.assertEqual(exit_.exception.code, status, output.getvalue())
        return output.getvalue()

    def test_mismatched_models(self):
        for model in self.models.iterdir():
            with self.subTest(model=model.name):
                pinned = model.read_bytes()
                model.write_bytes(pinned + b"// changed\n")
                self.assertIn(f"{model.name} sha256 mismatch", self.control(2))
                self.assertFalse(state.built)
                model.write_bytes(pinned)

    def test_build_failure(self):
        state.build_raises = True
        output = self.control(2)
        self.assertTrue(state.built)
        self.assertFalse(state.tested)
        self.assertIn("no failed cocotb test recorded", output)
        self.assertNotIn("failed as intended", output)
        self.assertNotIn("tripped:", output)

    def test_failed_test_without_named_check(self):
        state.results = (1, 1)
        state.on_test = lambda build: (build / "results.json").write_text(
            json.dumps([{"problems": ["simulation stopped"]}]))
        output = self.control(2)
        self.assertIn("without a named check", output)
        self.assertNotIn("tripped:", output)

    def test_control_did_not_trip(self):
        state.results = (1, 0)
        state.on_test = lambda build: (build / "results.json").write_text(
            json.dumps([{"problems": []}]))
        output = self.control(0)
        self.assertIn("control failed to trip", output)
        self.assertNotIn("tripped:", output)

    def test_named_check(self):
        state.results = (1, 1)
        state.on_test = lambda build: (build / "results.json").write_text(
            json.dumps([{"problems": ["[checker] error flag: payload"]}]))
        output = self.control(1)
        self.assertIn("failed as intended", output)
        self.assertIn("tripped: [checker]", output)


if __name__ == "__main__":
    unittest.main()
