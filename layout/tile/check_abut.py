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
edge is the die boundary its rectangles touch and the coordinate the centre of
those rectangles along it, so the abstract the mesh places is checked on its
own geometry. Exits 1 on any misaligned, missing, wrongly placed or
duplicate-slot pin.
"""
import json
import re
import sys

EDGES = ("north", "east", "south", "west")
OPP = {"north": "south", "south": "north", "east": "west", "west": "east"}
DATA_W = 32
RECT = re.compile(r"RECT\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)")


def pin_name(kind, role, d):
    """kind out|in, role valid|last|data<k>|cr -> netlist pin bit name."""
    if role == "cr":
        return f"cr_{kind}[{d}]"
    if role.startswith("data"):
        return f"lk_{kind}_data[{d * DATA_W + int(role[4:])}]"
    return f"lk_{kind}_{role}[{d}]"


def lef_pins(path):
    """name -> {name, edge, x_um, y_um, layer} for every PIN of the MACRO."""
    pins, size = {}, None
    name, layer, rects = None, None, []

    def close():
        if name is None:
            return
        w, h = size
        edges = set()
        for x1, y1, x2, y2 in rects:
            if x1 <= 1e-4:
                edges.add("west")
            if x2 >= w - 1e-4:
                edges.add("east")
            if y1 <= 1e-4:
                edges.add("south")
            if y2 >= h - 1e-4:
                edges.add("north")
        unique = sorted(set(rects))
        pins[name] = {"name": name, "edge": edges.pop() if len(edges) == 1 else "/".join(sorted(edges)),
                      "x_um": sum(r[0] + r[2] for r in unique) / (2 * len(unique)),
                      "y_um": sum(r[1] + r[3] for r in unique) / (2 * len(unique)),
                      "layer": layer}

    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("  SIZE "):
                w, h = line.split()[1:5:2]
                size = (float(w), float(h))
            elif line.startswith("  PIN "):
                close()
                name, layer, rects = line.split()[1], None, []
            elif name is not None:
                if line.startswith("  END "):
                    close()
                    name = None
                elif line.lstrip().startswith("LAYER ") and layer is None:
                    layer = line.split()[1]
                else:
                    rects += [tuple(float(v) for v in m) for m in RECT.findall(line)]
    return pins


def main(argv):
    # LEF coordinates carry four decimals, so its pairs are compared on that grid.
    tol = 1e-4 if argv[0] == "--lef" else 1e-6
    pins = lef_pins(argv[1]) if argv[0] == "--lef" else {p["name"]: p for p in json.load(open(argv[0]))["pins"]}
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
