"""Check the streamed mesh references the populated tile cell at all four R0 sites."""
import sys

import klayout.db as kdb
from klayout_tools.decks import get_extraction_deck


def check_supplies(layout, mesh, tile, transforms):
    # Both the mesh grid and the tile PG labels are on the two top metals.
    # Probe their connected metal islands without electrically joining labels.
    deck = get_extraction_deck("sg13g2")
    graph = kdb.LayoutToNetlist(mesh.name, layout.dbu)
    layers = []
    for pair, name in zip((*deck.metals[-2:], deck.vias[-1]), ("TopMetal1", "TopMetal2", "TopVia2")):
        region = kdb.Region(mesh.begin_shapes_rec(layout.find_layer(*pair)))
        graph.register(region, name)
        graph.connect(region)
        layers.append(region)
    tm1, tm2, via = layers
    graph.connect(tm1, via)
    graph.connect(tm2, via)
    graph.extract_netlist()
    labels = layout.find_layer(*deck.metal_labels[-1])

    def supplies(cell, transform):
        islands = {}
        for text in kdb.Texts(cell.shapes(labels)).each():
            if text.string in ("VDD", "VSS"):
                net = graph.probe_net(tm2, transform * kdb.Point(text.x, text.y))
                if net is None:
                    raise ValueError(f"{cell.name}/{text.string} has no conductor")
                islands.setdefault(text.string, set()).add(net.cluster_id)
        if len(islands.get("VDD", ())) != 1 or len(islands.get("VSS", ())) != 1 or islands["VDD"] == islands["VSS"]:
            raise ValueError(f"{cell.name} has missing, split or shorted supplies: {islands}")
        return islands

    ports = supplies(mesh, kdb.Trans())
    for transform in transforms:
        if supplies(tile, transform) != ports:
            raise ValueError(f"tile at {transform} is disconnected from mesh supplies")


def check(path):
    layout = kdb.Layout()
    layout.read(path)
    mesh, tile = layout.cell("noc_mesh"), layout.cell("noc_tile")
    if mesh is None or tile is None or not any(tile.each_inst()) or mesh != layout.top_cell():
        raise ValueError("missing mesh or populated tile master in GDS")
    dbu = layout.dbu
    expected = sorted(kdb.Trans(round(x / dbu), round(y / dbu)).to_s()
                      for x in (33.6, 873.6) for y in (33.6, 873.6))
    transforms = [trans for ref in mesh.each_inst() if ref.cell == tile
                  for trans in ref.cell_inst.each_trans()]
    if sorted(t.to_s() for t in transforms) != expected:
        raise ValueError(f"unexpected tile transforms {transforms}")
    check_supplies(layout, mesh, tile, transforms)
    print("GDS contains four R0 tiles at 840 um pitch, all connected to the mesh VDD and VSS")


if __name__ == "__main__":
    check(sys.argv[1])
