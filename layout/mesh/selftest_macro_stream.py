"""Exercise physical seam checks against the committed stream using the pinned KLayout."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import klayout.db as kdb

MESH = Path(__file__).resolve().parent
sys.path.insert(0, str(MESH))
from check_macro_stream import check, lef_pins  # noqa: E402

GDS = MESH / "out/noc_mesh.gds"
LEF = MESH.parent / "tile/out/noc_tile.lef"
REQUEST = MESH / "requests/place-and-route.json"


class SeamTest(unittest.TestCase):
    def test_committed_stream(self):
        check(str(GDS), LEF, json.loads(REQUEST.read_text()))

    def test_swapped_instance_names(self):
        request = json.loads(REQUEST.read_text())
        a, b = request["macros"][1:3]
        a["instance"], b["instance"] = b["instance"], a["instance"]
        with self.assertRaisesRegex(ValueError, "unexpected GDS placement"):
            check(str(GDS), LEF, request)

    def test_missing_east_pin_metal(self):
        layout = kdb.Layout()
        layout.read(str(GDS))
        tile = layout.cell("noc_tile")
        metal3 = layout.find_layer(30, 0)
        # lk_out_valid[1] in the committed LEF. Remove the shape reaching the seam.
        rect = lef_pins(LEF)["lk_out_valid[1]"]["rect_um"]
        pin = kdb.DBox(*map(float, rect)).to_itype(layout.dbu)
        shapes = [s for s in tile.shapes(metal3).each_overlapping(pin) if s.bbox() == pin]
        self.assertEqual(len(shapes), 1)
        shapes[0].delete()
        with tempfile.TemporaryDirectory() as tmp:
            damaged = str(Path(tmp) / "mesh.gds")
            layout.write(damaged)
            with self.assertRaisesRegex(ValueError, r"does not cover lk_out_valid\[1\] on Metal3"):
                check(damaged, LEF, json.loads(REQUEST.read_text()))


if __name__ == "__main__":
    unittest.main()
