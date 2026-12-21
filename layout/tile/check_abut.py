#!/usr/bin/env python3
"""Check the tile's link pins line up for abutment, from a klt P&R response
or from the LEF abstract built from it.

    python3 -I layout/tile/check_abut.py layout/tile/reports/place-and-route.json
    python3 -I layout/tile/check_abut.py --lef layout/tile/out/noc_tile.lef

For every link signal the sender's pin on edge d must sit at the same
coordinate along the edge (x for north/south, y for east/west) as the
receiver's pin on edge (d+2)%4, on the same layer (translation abutment,
decision 0003):
    lk_out_*[d] <-> lk_in_*[(d+2)%4]    cr_out[d] <-> cr_in[(d+2)%4]
From the response, a pin is where klt read it back from the DEF (pins[]:
edge, x_um, y_um, layer). From the LEF, a pin is its MACRO PIN block: the
link pin must have one distinct, positive-area layer/rectangle touching its
edge. Repeated copies of that shape are common in the generated LEF. Compare
its exact centre along the edge, so two aligned pins overlap on that layer.
Exits 1 on any misaligned, missing, wrongly placed or duplicate-slot pin.
"""
import json
import sys
from decimal import Decimal, InvalidOperation

EDGES = ("north", "east", "south", "west")
OPP = {"north": "south", "south": "north", "east": "west", "west": "east"}
DATA_W = 32


def pin_name(kind, role, d):
    """kind out|in, role valid|last|data<k>|cr -> netlist pin bit name."""
    if role == "cr":
        return f"cr_{kind}[{d}]"
    if role.startswith("data"):
        return f"lk_{kind}_data[{d * DATA_W + int(role[4:])}]"
    return f"lk_{kind}_{role}[{d}]"


def lef_pins(path):
    """Read the rectangular link pins emitted by klt lef-abstract."""
    pins = {}
    size = None
    name = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("  OBS"):
                break
            if line.startswith("  SIZE "):
                w, h = line.split()[1:5:2]
                size = Decimal(w), Decimal(h)
            elif line.startswith("  PIN "):
                pin = line.split()[1]
                name = pin if pin.startswith(("lk_", "cr_")) else None
                shapes = set()
                layer = None
                in_port = False
            elif name is not None:
                fields = line.split()
                if not fields:
                    continue
                if fields == ["PORT"]:
                    in_port = True
                    layer = None
                elif fields == ["END"]:
                    in_port = False
                elif in_port and fields[0] == "LAYER" and len(fields) == 3:
                    layer = fields[1]
                elif in_port and fields[0] == "RECT" and len(fields) == 6 and layer:
                    shapes.add((layer, *map(Decimal, fields[1:5])))
                elif in_port:
                    raise ValueError(f"{name}: unsupported PORT geometry {fields[0]}")
                elif fields == ["END", name]:
                    if len(shapes) != 1:
                        raise ValueError(f"{name}: expected one distinct layer/rectangle, found {len(shapes)}")
                    layer, x1, y1, x2, y2 = shapes.pop()
                    if size is None or not (0 <= x1 < x2 <= size[0] and 0 <= y1 < y2 <= size[1]):
                        raise ValueError(f"{name}: invalid rectangle or macro SIZE")
                    edges = [e for e, touches in zip(EDGES, (y2 == size[1], x2 == size[0], y1 == 0, x1 == 0))
                             if touches]
                    pins[name] = {"name": name, "edge": "/".join(edges), "layer": layer,
                                  "rect_um": (x1, y1, x2, y2),
                                  "x_um": (x1 + x2) / 2, "y_um": (y1 + y2) / 2}
                    name = None
    return pins


def main(argv):
    if argv[0] == "--lef":
        try:
            pins = lef_pins(argv[1])
        except (ValueError, InvalidOperation) as exc:
            print(f"MISALIGNED: {exc}")
            return 1
        tol = 0
    else:
        with open(argv[0], encoding="utf-8") as f:
            pins = {p["name"]: p for p in json.load(f)["pins"]}
        tol = 1e-6
    roles = ["valid", "last"] + [f"data{k}" for k in range(DATA_W)] + ["cr"]
    errs, n = [], 0
    slots = {}
    for d, edge in enumerate(EDGES):
        axis = "x_um" if edge in ("north", "south") else "y_um"
        for kind in ("out", "in"):
            for role in roles:
                name = pin_name(kind, role, d)
                p = pins.get(name)
                if p is None:
                    errs.append(f"{name}: missing from the pins")
                    continue
                if p["edge"] != edge:
                    errs.append(f"{name}: on {p['edge']}, want {edge}")
                slot = round(p[axis], 4)
                if (edge, slot) in slots:
                    errs.append(f"{name}: shares slot {slot} with {slots[(edge, slot)]}")
                slots[(edge, slot)] = name
    for d, edge in enumerate(EDGES):
        e2 = (d + 2) % 4
        axis = "x_um" if edge in ("north", "south") else "y_um"
        for kind, other in (("out", "in"), ("in", "out")):
            for role in roles:
                a, b = pins.get(pin_name(kind, role, d)), pins.get(pin_name(other, role, e2))
                if a is None or b is None:
                    continue
                n += 1
                if abs(a[axis] - b[axis]) > tol or a["layer"] != b["layer"]:
                    errs.append(f"{a['name']} ({edge} {round(a[axis], 4)} {a['layer']}) != "
                                f"{b['name']} ({OPP[edge]} {round(b[axis], 4)} {b['layer']})")
    for e in errs[:40]:
        print("MISALIGNED:", e)
    print(f"abutment pairs checked: {n}; problems: {len(errs)}")
    return 1 if errs else 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--lef":
        sys.exit(main(sys.argv[1:]))
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
