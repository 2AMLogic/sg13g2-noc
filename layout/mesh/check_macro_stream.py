"""Check the streamed mesh: four R0 tile sites at the 840 um pitch, aligned link seams and supplies."""
import json
import sys
from decimal import Decimal
from pathlib import Path

import klayout.db as kdb
from klayout_tools.decks import get_extraction_deck

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tile"))
from check_abut import lef_pins  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_macro_nets import checked_links, mesh_links  # noqa: E402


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


def named_tiles(mesh, tile, macros, dbu):
    expected = {m["instance"]: kdb.Trans(round(m["x_um"] / dbu), round(m["y_um"] / dbu))
                for m in macros}
    if len(macros) != 4 or len(expected) != 4 or any(m["orientation"] != "R0" for m in macros):
        raise ValueError("expected four distinct R0 macros in the request")

    placed = {}
    for ref in mesh.each_inst():
        if ref.cell != tile:
            continue
        # The streamed DEF instance name is GDS property 1 on its SREF.
        name = ref.property(1)
        if name in placed or ref.is_regular_array() or ref.is_complex() or ref.trans != expected.get(name):
            raise ValueError(f"unexpected GDS placement for {name}: {ref.cplx_trans}, expected {expected.get(name)}")
        placed[name] = ref.trans
    if placed != expected:
        raise ValueError(f"GDS tile instances differ from the request: {placed}")
    return placed


def check_seams(layout, tile, placed, pins, links):
    deck = get_extraction_deck("sg13g2")
    metals = {"Metal2": deck.metals[1], "Metal3": deck.metals[2]}
    dbu = Decimal(str(layout.dbu))
    pitch = round(840 / dbu)
    neighbours = {"east": (pitch, 0), "north": (0, pitch), "west": (-pitch, 0), "south": (0, -pitch)}
    rectangles = {}
    for name, pin in pins.items():
        layer = layout.find_layer(*metals[pin["layer"]])
        box = kdb.Box(*(round(coord / dbu) for coord in pin["rect_um"]))
        if layer is None:
            raise ValueError(f"tile GDS lacks {pin['layer']} for {name}")
        metal = kdb.Region(tile.begin_shapes_rec_overlapping(layer, box))
        if not (kdb.Region(box) - metal).is_empty():
            raise ValueError(f"tile GDS does not cover {name} on {pin['layer']} at {box}")
        rectangles[name] = box

    count = 0
    for terminals in links:
        (inst_a, pin_a), (inst_b, pin_b) = sorted(terminals)
        edge = pins[pin_a]["edge"]
        delta = placed[inst_b].disp - placed[inst_a].disp
        a = placed[inst_a] * rectangles[pin_a]
        b = placed[inst_b] * rectangles[pin_b]
        seam = a & b
        if edge in ("east", "west"):
            aligned = seam.width() == 0 and seam.height() == a.height() == b.height()
        else:
            aligned = seam.height() == 0 and seam.width() == a.width() == b.width()
        if neighbours[edge] != (delta.x, delta.y) or pins[pin_a]["layer"] != pins[pin_b]["layer"] or not aligned:
            raise ValueError(f"disconnected seam: {inst_a}/{pin_a} at {a} and {inst_b}/{pin_b} at {b}")
        count += 1
    return count


def check(path, lef, request, links=None):
    layout = kdb.Layout()
    layout.read(path)
    mesh, tile = layout.cell("noc_mesh"), layout.cell("noc_tile")
    if mesh is None or tile is None or not any(tile.each_inst()) or mesh != layout.top_cell():
        raise ValueError("missing mesh or populated tile master in GDS")
    placed = named_tiles(mesh, tile, request["macros"], layout.dbu)
    pairs = check_seams(layout, tile, placed, lef_pins(lef), mesh_links() if links is None else links)
    check_supplies(layout, mesh, tile, placed.values())
    print(f"GDS contains {len(placed)} named R0 tiles at the 840 um pitch, {pairs} conductor pairs touch "
          "across 4 seams, all tiles connected to the mesh VDD and VSS")


if __name__ == "__main__":
    if len(sys.argv) not in (4, 6):
        sys.exit("usage: check_macro_stream.py MESH.gds TILE.lef REQUEST.json [RTL.json ROUTED.def]")
    links = checked_links(*sys.argv[4:]) if len(sys.argv) == 6 else None
    check(sys.argv[1], sys.argv[2], json.loads(Path(sys.argv[3]).read_text()), links)
