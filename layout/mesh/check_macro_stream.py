"""Check the streamed mesh references the populated tile cell at all four R0 sites."""
import sys

import klayout.db as kdb


def check(path):
    layout = kdb.Layout()
    layout.read(path)
    mesh, tile = layout.cell("noc_mesh"), layout.cell("noc_tile")
    if mesh is None or tile is None or not any(tile.each_inst()) or mesh != layout.top_cell():
        raise ValueError("missing mesh or populated tile master in GDS")
    dbu = layout.dbu
    expected = sorted(kdb.Trans(round(x / dbu), round(y / dbu)).to_s()
                      for x in (33.6, 873.6) for y in (33.6, 873.6))
    transforms = [trans.to_s() for ref in mesh.each_inst() if ref.cell == tile
                  for trans in ref.cell_inst.each_trans()]
    if sorted(transforms) != expected:
        raise ValueError(f"unexpected tile transforms {transforms}")
    print("GDS contains four R0 noc_tile instances at the 840 um X/Y pitch")


if __name__ == "__main__":
    check(sys.argv[1])
