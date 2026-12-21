#!/usr/bin/env python3
"""Compare two hierarchical gate-level netlists written by layout/mesh/run.sh.

    python3 -I layout/mesh/compare_netlists.py OLD.v NEW.v

For each module of both netlists this prints the cell instances as written in
the text, the same counts elaborated over the hierarchy (noc_mesh instantiates
noc_tile four times), and how many sg13g2_tiehi / sg13g2_tielo instances
drive a cell pin or module port, directly or through assignments. The graph
keeps each observable assignment bit as a directed source/destination pair.
Module port positions and bits, literal values and tie drivers label the nets.
After colour refinement, each cell and net must have a unique counterpart
with matching labels and pin connections. Net and instance names may differ.

Exits 0 when every module is isomorphic, 1 otherwise.
"""
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass

TIES = ("sg13g2_tiehi", "sg13g2_tielo")
# An escaped Verilog identifier includes punctuation up to terminating whitespace.
IDENT = r"(?:\\\S+(?=\s)|[A-Za-z_$][\w$]*)"
DECL_RE = re.compile(rf"^\s+(input|output|inout|wire)\s+(?:\[(\d+):(\d+)\]\s+)?({IDENT})\s*;\s*$")
CELL_RE = re.compile(rf"^\s+({IDENT})\s+({IDENT})\s*\(\s*$")
MODULE_RE = re.compile(rf"module\s+({IDENT})\s*\((.*)\)\s*;", re.DOTALL)
PORT_RE = re.compile(rf"({IDENT})\s*")
PIN_RE = re.compile(rf"\.\s*({IDENT})\s*\(((?:\\\S+\s|[^()\\])*)\)\s*")
SELECT_RE = re.compile(r"^(?:\[(\d+)(?::(\d+))?\])?$")
NAME_RE = re.compile(r"^([A-Za-z_$][\w$]*)(?:\[(\d+)(?::(\d+))?\])?$")
CONST_RE = re.compile(r"^(\d+)'([bdh])([0-9a-fxz_]+)$")


def split_top(expr):
    out, depth, esc, cur = [], 0, False, ""
    for ch in expr:
        if esc:
            cur += ch
            if ch.isspace():
                esc = False
        elif ch == "\\":
            esc = True
            cur += ch
        elif ch == "{":
            depth += 1
            cur += ch
        elif ch == "}":
            depth -= 1
            cur += ch
        elif ch == "," and depth == 0:
            out.append(cur.lstrip())
            cur = ""
        else:
            cur += ch
    if cur.strip() or out:
        out.append(cur.lstrip())
    return out


def parts_of(expr):
    expr = expr.lstrip() if expr.lstrip().startswith("\\") else expr.strip()
    if expr.startswith("{") and expr.endswith("}"):
        return [p for part in split_top(expr[1:-1]) for p in parts_of(part)]
    return [expr]


def bits_of(expr, ranges):
    expr = expr.lstrip()
    const = CONST_RE.match(expr)
    if const:
        width, base, digits = const.groups()
        val = int(digits.replace("_", ""), {"b": 2, "d": 10, "h": 16}[base])
        return [(None, (val >> i) & 1) for i in range(int(width))][::-1]
    if expr.startswith("\\"):
        ws = re.search(r"\s", expr)
        sel = SELECT_RE.match(expr[ws.end():].strip()) if ws else None
        if not sel:
            raise ValueError("cannot read %r" % expr)
        name, hi, lo = expr[1:ws.start()], sel.group(1), sel.group(2)
    else:
        m = NAME_RE.match(expr.rstrip())
        if not m:
            raise ValueError("cannot read %r" % expr)
        name, hi, lo = m.group(1), m.group(2), m.group(3)
    if hi is None:
        return list(ranges[name]) if ranges.get(name) else [(name, None)]
    hi = int(hi)
    lo = int(lo if lo is not None else hi)
    rng = range(hi, lo - 1, -1) if hi >= lo else range(hi, lo + 1)
    return [(name, b) for b in rng]


def parse_port_names(header):
    names = []
    for port in split_top(header):
        m = PORT_RE.fullmatch(port)
        if not m:
            raise ValueError("cannot read port %r" % port)
        names.append(m[1].removeprefix("\\"))
    return names


def parse_pins(body):
    pins = []
    for connection in split_top(body):
        m = PIN_RE.fullmatch(connection)
        if not m:
            raise ValueError("cannot read pin connection %r" % connection)
        pins.append((m[1].removeprefix("\\"), m[2]))
    return pins


def parse_module(lines, port_names):
    ranges, directions, assigns, cells = {}, {}, [], []
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        m = DECL_RE.match(line)
        if m:
            d, hi, lo, name = m.groups()
            name = name.removeprefix("\\")
            if hi is None:
                bits = [(name, None)]
            else:
                hi, lo = int(hi), int(lo)
                bits = [(name, b) for b in (range(hi, lo - 1, -1) if hi >= lo else range(hi, lo + 1))]
            ranges[name] = bits
            if d != "wire":
                directions[name] = d
            continue
        if line.lstrip().startswith("assign "):
            lhs, rhs = line.strip()[7:].rstrip(";").split("=", 1)
            lb = [b for p in parts_of(lhs) for b in bits_of(p, ranges)]
            rb = [b for p in parts_of(rhs) for b in bits_of(p, ranges)]
            if len(lb) != len(rb):
                raise ValueError("assign widths differ: %r" % line)
            assigns.extend(zip(lb, rb))
            continue
        m = CELL_RE.match(line)
        if m:
            typ = m[1].removeprefix("\\")
            body = []
            while lines[i].strip() != ");":
                body.append(lines[i])
                i += 1
            i += 1
            cells.append((typ, parse_pins("\n".join(body))))
            continue
        raise ValueError("cannot read line %r" % line)
    if len(port_names) != len(directions) or set(port_names) != directions.keys():
        raise ValueError("module header and port declarations disagree")
    ports = [(directions[name], name) for name in port_names]
    return ranges, ports, assigns, cells


def load(path):
    lines = open(path, encoding="utf-8").read().split("\n")
    modules = {}
    i = 0
    while i < len(lines):
        if not lines[i].strip() or lines[i].startswith("/*"):
            i += 1
            continue
        j = i
        while not lines[j].rstrip().endswith(";"):
            j += 1
        m = MODULE_RE.fullmatch("\n".join(lines[i:j + 1]).rstrip())
        if not m:
            raise ValueError("cannot read module header at %s:%d" % (path, i + 1))
        k = j + 1
        while not lines[k].startswith("endmodule"):
            k += 1
        name = m[1].removeprefix("\\")
        modules[name] = parse_module(lines[j + 1:k], parse_port_names(m[2]))
        i = k + 1
    return modules


def short(name):
    return [seg for seg in name.split("\\") if re.fullmatch(r"[A-Za-z_]\w*", seg)][-1]


def elaboration(modules):
    parents = defaultdict(set)
    for name, (_, _, _, cells) in modules.items():
        for typ, _ in cells:
            if typ in modules and typ != name:
                parents[typ].add(name)
    tops = [n for n in modules if not parents[n]]
    if len(tops) != 1 or any(len(p) > 1 for p in parents.values()):
        raise ValueError("not a hierarchy with one top and one parent per module")
    mult = {}

    def visit(name, times):
        mult[name] = times
        for child, k in Counter(typ for typ, _ in modules[name][3] if typ in modules).items():
            visit(child, times * k)

    visit(tops[0], 1)
    return mult


@dataclass
class ModuleGraph:
    cells: list
    net_labels: dict
    counts: Counter
    read_ties: Counter


def build(mod):
    ranges, ports, assigns, raw = mod
    port_bits = {bit: (index, direction, bit, pos) for index, (direction, name) in enumerate(ports)
                 for pos, bit in enumerate(ranges[name])}
    live = set(port_bits)
    cells, counts = [], Counter()
    tie_drivers = defaultdict(list)
    for typ, pins in raw:
        if typ.startswith("sg13g2_"):
            counts[typ] += 1
        if typ in TIES:
            output = "L_HI" if typ == "sg13g2_tiehi" else "L_LO"
            if len(pins) != 1 or pins[0][0] != output:
                raise ValueError("expected one %s connection on %s" % (output, typ))
            bit, = bits_of(pins[0][1], ranges)
            tie_drivers[bit].append(typ)
            continue
        pin_bits = []
        for pin, expr in pins:
            expanded = [b for part in parts_of(expr) for b in bits_of(part, ranges)]
            pin_bits.extend(((pin, j) if len(expanded) > 1 else pin, b) for j, b in enumerate(expanded))
            live.update(expanded)
        cells.append((typ, pin_bits))

    # Start at ports and cell pins and follow only assignments that feed them.
    # Keeping the ends distinct preserves direction even for a multiply driven net.
    sources = defaultdict(list)
    for dst, src in assigns:
        sources[dst].append(src)
    pending = list(live)
    while pending:
        dst = pending.pop()
        for src in sources.get(dst, ()):
            cells.append(("continuous assignment", [("src", src), ("dst", dst)]))
            if src not in live:
                live.add(src)
                pending.append(src)

    net_labels, read_ties = {}, Counter()
    for bit in live:
        drivers = tie_drivers.get(bit, ())
        read_ties.update(drivers)
        values = [int(typ == "sg13g2_tiehi") for typ in drivers]
        if bit[0] is None:  # literal, distinct from any named wire
            values.append(bit[1])
        net_labels[bit] = (port_bits.get(bit, ()), tuple(sorted(values)))
    return ModuleGraph(cells, net_labels, counts, read_ties)


def pin_key(p):
    return p if isinstance(p, tuple) else (p, 0)


def refine(cells, net_labels):
    pin_id = {p: i for i, p in enumerate(sorted({pin_key(p) for _, pins in cells for p, _ in pins}))}
    type_id = {t: i for i, t in enumerate(sorted({t for t, _ in cells}))}
    label_id = {label: i for i, label in enumerate(sorted(set(net_labels.values())))}
    cc = [type_id[t] for t, _ in cells]
    nc = {n: label_id[label] for n, label in net_labels.items()}
    inc = defaultdict(list)
    for i, (_, pins) in enumerate(cells):
        for p, b in pins:
            inc[b].append((i, pin_id[pin_key(p)]))
    prev = None
    while True:
        sig = [(cc[i], tuple(sorted((pin_id[pin_key(p)], nc[b]) for p, b in pins))) for i, (_, pins) in enumerate(cells)]
        rank = {s: k for k, s in enumerate(sorted(set(sig)))}
        cc = [rank[s] for s in sig]
        sig = {n: (nc[n], tuple(sorted((cc[i], p) for i, p in inc[n]))) for n in net_labels}
        rank = {s: k for k, s in enumerate(sorted(set(sig.values())))}
        nc = {n: rank[sig[n]] for n in net_labels}
        total = len(set(cc)) + len(set(nc.values()))
        if total == prev:
            return cc, nc
        prev = total


def isomorphic(old, new):
    co, cn = old.cells, new.cells
    if len(co) != len(cn) or len(old.net_labels) != len(new.net_labels):
        return False
    cco, nco = refine(co, old.net_labels)
    ccn, ncn = refine(cn, new.net_labels)
    if len(set(cco)) != len(co) or len(set(ccn)) != len(cn):
        return False
    if len(set(nco.values())) != len(nco) or len(set(ncn.values())) != len(ncn):
        return False
    # Ranks were assigned separately. Verify the actual labels on matched nets.
    labels_o = {color: old.net_labels[n] for n, color in nco.items()}
    labels_n = {color: new.net_labels[n] for n, color in ncn.items()}
    if labels_o != labels_n:
        return False
    cell_of = {c: i for i, c in enumerate(ccn)}
    for i, (t, pins) in enumerate(co):
        tn, pins_n = cn[cell_of[cco[i]]]
        if t != tn or sorted((pin_key(p), nco[b]) for p, b in pins) != sorted((pin_key(p), ncn[b]) for p, b in pins_n):
            return False
    return True


def main():
    if len(sys.argv) != 3:
        print("usage: python3 -I layout/mesh/compare_netlists.py OLD.v NEW.v", file=sys.stderr)
        return 2
    old_modules, new_modules = load(sys.argv[1]), load(sys.argv[2])
    if list(old_modules) != list(new_modules):
        print("modules differ: %s vs %s" % ([short(n) for n in old_modules], [short(n) for n in new_modules]))
        return 1
    old_mult = elaboration(old_modules)
    new_mult = elaboration(new_modules)
    old = {name: build(m) for name, m in old_modules.items()}
    new = {name: build(m) for name, m in new_modules.items()}
    ok = True
    print("module      instances  cells (text)  tiehi read  tielo read  tiehi unread  tielo unread  non-tie logic")
    for name in old_modules:
        o, n = old[name], new[name]
        same = isomorphic(o, n)
        ok &= same
        high, low = TIES
        unread_o, unread_n = o.counts - o.read_ties, n.counts - n.read_ties
        print("%-11s %d -> %-2d %6d -> %-6d %5d -> %-5d %5d -> %-5d %7d -> %-7d %7d -> %-7d %s" % (
            short(name), old_mult[name], new_mult[name], sum(o.counts.values()), sum(n.counts.values()),
            o.read_ties[high], n.read_ties[high], o.read_ties[low], n.read_ties[low],
            unread_o[high], unread_n[high], unread_o[low], unread_n[low],
            "isomorphic" if same else "DIFFERENT"))
    text = [Counter(), Counter()]
    elab = [Counter(), Counter()]
    for side, (built, mult) in enumerate(((old, old_mult), (new, new_mult))):
        for name, module in built.items():
            text[side].update(module.counts)
            elab[side].update({t: v * mult[name] for t, v in module.counts.items()})
    types = set(elab[0]) | set(elab[1])
    changed = sorted(t for t in types if text[0][t] != text[1][t] or elab[0][t] != elab[1][t])
    others = sorted(t for t in types if t not in changed)
    rows = [(t, text[0][t], text[1][t], elab[0][t], elab[1][t]) for t in changed]
    if others:
        rows.append(("%d other types, unchanged" % len(others),
                     sum(text[0][t] for t in others), sum(text[1][t] for t in others),
                     sum(elab[0][t] for t in others), sum(elab[1][t] for t in others)))
    rows.append(("all cells", sum(text[0].values()), sum(text[1].values()), sum(elab[0].values()), sum(elab[1].values())))
    print()
    print("cell                        textual old -> new    elaborated old -> new")
    for label, t_old, t_new, e_old, e_new in rows:
        print("%-26s %9d -> %-9d %12d -> %-10d (%+d)" % (label, t_old, t_new, e_old, e_new, e_new - e_old))
    print("RESULT: " + ("every module isomorphic, tie cells aside" if ok else
                       "NOT PROVEN: a module's non-tie logic differs or does not match uniquely"))
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValueError as exc:
        sys.exit("cannot compare netlists: %s" % exc)
