"""Check the streamed mesh: four R0 tile sites at the 840 um pitch, aligned link seams and supplies."""
import json
import sys
from pathlib import Path

import klayout.db as kdb
from klayout_tools.decks import get_extraction_deck

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tile"))
from check_abut import DATA_W, EDGES, OPP, pin_name  # noqa: E402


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


def lef_header(path):
    """The macro's SIZE and its link pins' one rectangle each, read before the OBS section."""
    pins = {}
    size = None
    name = layer = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("  OBS"):
                break
            fields = line.split()
            if fields[:1] == ["SIZE"]:
                size = tuple(map(float, fields[1:5:2]))
            elif fields[:1] == ["PIN"]:
                name = fields[1] if fields[1].startswith(("lk_", "cr_")) else None
            elif name is not None and fields[:1] == ["LAYER"]:
                layer = fields[1]
            elif name is not None and fields[:1] == ["RECT"]:
                rect = (layer, *map(float, fields[1:5]))
                if name in pins and pins[name] != rect:
                    raise ValueError(f"{name}: more than one rectangle in the LEF")
                pins[name] = rect
            elif name is not None and fields[:2] == ["END", name]:
                if name not in pins:
                    raise ValueError(f"{name}: no rectangle in the LEF")
                name = None
    if size is None:
        raise ValueError("missing SIZE in the tile LEF")
    return size, pins


def check_seams(pins, macros, size):
    origins = {(m["x_um"], m["y_um"]) for m in macros}
    roles = ["valid", "last"] + [f"data{k}" for k in range(DATA_W)] + ["cr"]
    edge_of = {"east": size[0], "west": 0.0, "north": size[1], "south": 0.0}
    pairs = 0
    for m in macros:
        x, y = m["x_um"], m["y_um"]
        for edge, neighbour in (("east", (round(x + size[0], 3), y)), ("north", (x, round(y + size[1], 3)))):
            if neighbour not in origins:
                continue
            d = EDGES.index(edge)
            cross = (2, 4) if edge == "east" else (1, 3)
            ends = (3, 1) if edge == "east" else (4, 2)
            for kind, other in (("out", "in"), ("in", "out")):
                for role in roles:
                    a, b = pins[pin_name(kind, role, d)], pins[pin_name(other, role, (d + 2) % 4)]
                    if not (a[0] == b[0] and a[ends[0]] == edge_of[edge] and b[ends[1]] == edge_of[OPP[edge]]
                            and (a[cross[0]], a[cross[1]]) == (b[cross[0]], b[cross[1]])):
                        raise ValueError(f"{edge} seam of {m['instance']}: {pin_name(kind, role, d)} {a} "
                                         f"does not abut {pin_name(other, role, (d + 2) % 4)} {b}")
                    pairs += 1
    return pairs


def check(path, lef, request):
    layout = kdb.Layout()
    layout.read(path)
    mesh, tile = layout.cell("noc_mesh"), layout.cell("noc_tile")
    if mesh is None or tile is None or not any(tile.each_inst()) or mesh != layout.top_cell():
        raise ValueError("missing mesh or populated tile master in GDS")
    dbu = layout.dbu
    macros = request["macros"]
    expected = sorted((round(m["x_um"] / dbu), round(m["y_um"] / dbu)) for m in macros)
    transforms = [trans for ref in mesh.each_inst() if ref.cell == tile
                  for trans in ref.cell_inst.each_trans()]
    if sorted((trans.disp.x, trans.disp.y) for trans in transforms) != expected or any(trans.rot != 0 or trans.is_mirror() for trans in transforms):
        raise ValueError(f"unexpected tile transforms {transforms}")
    size, pins = lef_header(lef)
    pairs = check_seams(pins, macros, size)
    if pairs != 4 * 2 * (2 + DATA_W + 1):
        raise ValueError(f"{pairs} link pairs across the seams, expected 280 at the 2 x 2 mesh pitch")
    check_supplies(layout, mesh, tile, transforms)
    print(f"GDS contains {len(transforms)} R0 tiles at the 840 um pitch, {pairs} link pin pairs touch "
          "across 4 seams, all tiles connected to the mesh VDD and VSS")


if __name__ == "__main__":
    check(sys.argv[1], sys.argv[2], json.loads(Path(sys.argv[3]).read_text()))
