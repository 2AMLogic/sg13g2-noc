"""Compare the OpenROAD DEF's signal terminal groups with the elaborated mesh RTL."""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tile"))
from check_abut import DATA_W, pin_name  # noqa: E402


def mesh_links():
    """Named terminal pairs at the four seams of the 2 x 2 mesh (N=0, E=1)."""
    seams = [("u_tile0", "u_tile1", 1), ("u_tile2", "u_tile3", 1),
             ("u_tile0", "u_tile2", 0), ("u_tile1", "u_tile3", 0)]
    roles = ["valid", "last", "cr"] + [f"data{k}" for k in range(DATA_W)]
    for first, second, direction in seams:
        for source, sink, edge in ((first, second, direction), (second, first, direction + 2)):
            for role in roles:
                yield frozenset(((source, pin_name("out", role, edge)),
                                 (sink, pin_name("in", role, (edge + 2) % 4))))


def rtl_nets(design):
    mesh = design["modules"]["noc_mesh"]
    nets = defaultdict(list)

    def add(instance, port, bits):
        for index, bit in enumerate(bits):
            pin = port if len(bits) == 1 else f"{port}[{index}]"
            terminal = (instance, pin)
            if isinstance(bit, int):
                nets[bit].append(terminal)
            elif bit in ("0", "1"):
                # hilomap uses one driver per tied input, including each unused link bit.
                nets[terminal] = [terminal, ("constant", bit)]
            else:
                raise ValueError(f"unknown RTL value {bit} at {terminal}")

    for port, desc in mesh["ports"].items():
        add("PIN", port, desc["bits"])
    for instance, cell in mesh["cells"].items():
        for port, bits in cell["connections"].items():
            add(instance, port, bits)
    return Counter(frozenset(terminals) for terminals in nets.values() if len(terminals) > 1)


def def_nets(text):
    ties = {}
    for instance, kind in re.findall(r"^\s*- (\S+) sg13g2_tie(hi|lo)\s", text, re.MULTILINE):
        ties[instance] = ("L_HI", "1") if kind == "hi" else ("L_LO", "0")
    nets = Counter()
    unwired = Counter()
    section = re.search(r"^NETS \d+ ;\n(.*?)^END NETS$", text, re.MULTILINE | re.DOTALL)
    if not section:
        raise ValueError("missing DEF NETS section")
    for entry in section[1].split(";"):
        terminals = []
        for instance, pin in re.findall(r"\( (\S+) (\S+) \)", entry.split("+", 1)[0]):
            if instance in ties:
                output, value = ties[instance]
                if pin != output:
                    raise ValueError(f"unexpected tie-cell pin {instance}/{pin}")
                terminals.append(("constant", value))
            else:
                terminals.append((instance, pin))
        if len(terminals) > 1:
            net = frozenset(terminals)
            nets[net] += 1
            if not re.search(r"\+\s+(ROUTED|FIXED|COVER|NOSHIELD)\b", entry):
                unwired[net] += 1
    return nets, unwired


def checked_links(rtl_path, def_path):
    expected = rtl_nets(json.loads(Path(rtl_path).read_text()))
    actual, unwired = def_nets(Path(def_path).read_text())
    if actual != expected:
        raise ValueError(f"DEF net mismatch: missing {list((expected - actual).elements())[:2]}, "
                         f"unexpected {list((actual - expected).elements())[:2]}")
    links = Counter(mesh_links())
    if unwired != links:
        raise ValueError(f"nets without wire differ from the named mesh links: "
                         f"unexpected {list((unwired - links).elements())[:2]}, "
                         f"missing {list((links - unwired).elements())[:2]}")
    print(f"{actual.total()} multi-terminal signal nets match the RTL, including constant drivers; "
          f"the {unwired.total()} nets without wire are exactly the inter-tile links")
    return unwired.keys()


if __name__ == "__main__":
    checked_links(*sys.argv[1:])
