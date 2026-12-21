"""Compare the OpenROAD DEF's signal terminal groups with the elaborated mesh RTL."""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tile"))
from check_abut import DATA_W, pin_name  # noqa: E402

LINK_PINS = {pin_name("out", role, d): pin_name("in", role, (d + 2) % 4)
             for d in range(4) for role in ["valid", "last"] + [f"data{k}" for k in range(DATA_W)] + ["cr"]}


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


def is_link(terminals):
    # An inter-tile link is the sender's out pin on edge d against the receiver's in
    # pin on edge (d+2)%4 of another tile (decision 0003): two touching pins, no wire.
    by_pin = {pin: inst for inst, pin in terminals}
    return len(terminals) == 2 and any(
        LINK_PINS.get(pin) in by_pin and by_pin[LINK_PINS[pin]] != inst for pin, inst in by_pin.items())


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


if __name__ == "__main__":
    expected = rtl_nets(json.loads(Path(sys.argv[1]).read_text()))
    actual, unwired = def_nets(Path(sys.argv[2]).read_text())
    if actual != expected:
        sys.exit(f"DEF net mismatch: missing {list((expected - actual).elements())[:2]}, "
                 f"unexpected {list((actual - expected).elements())[:2]}")
    links = {net for net in actual.elements() if is_link(net)}
    if not links or unwired != Counter(links):
        sys.exit(f"nets without wire are not exactly the inter-tile links: "
                 f"{list((unwired - Counter(links)).elements())[:2]} vs {len(links)} links")
    print(f"{actual.total()} multi-terminal signal nets match the RTL, including constant drivers; "
          f"the {sum(unwired.values())} nets without wire are exactly the abutting inter-tile links")
