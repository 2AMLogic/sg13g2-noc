#!/usr/bin/env python3
"""Compare two hierarchical gate-level netlists written by layout/mesh/run.sh.

    python3 -I layout/mesh/compare_netlists.py OLD.v NEW.v

For each module of both netlists this prints the cell instances as written in
the text, the same counts elaborated over the hierarchy (noc_mesh instantiates
noc_tile four times), and how many sg13g2_tiehi / sg13g2_tielo instances
drive a net that another cell reads. It then drops the tie cells and checks
that what is left is the same logic: nets joined by an `assign` are merged,
nets driven by a tie cell become constants, and colour refinement anchored on
module ports and constant values must split the cells and nets of both
netlists into singletons that map onto each other pin for pin. Renumbered
wires and cells do not matter; a changed gate, a changed connection or a
changed constant does. Nets no cell pin touches (nets only a dropped tie cell
or a dead `assign` named) are ignored.

Exits 0 when every module is isomorphic, 1 otherwise.
"""
import re
import sys
from collections import Counter, defaultdict

TIES = ("sg13g2_tiehi", "sg13g2_tielo")
DECL_RE = re.compile(r"^\s+(input|output|inout|wire)\s+(?:\[(\d+):(\d+)\]\s+)?(\\.+?\s|[A-Za-z_$][\w$]*)\s*;\s*$")
CELL_RE = re.compile(r"^\s+(\\?\S+)\s+(\S+)\s*\(\s*$")
MODULE_RE = re.compile(r"^module\s+(\S+?)\s*\(")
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
    if cur.strip():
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
        return [("const", (val >> i) & 1) for i in range(int(width))][::-1]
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


def parse_module(lines):
    ranges, ports, assigns, cells = {}, [], [], []
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        m = DECL_RE.match(line)
        if m:
            d, hi, lo, name = m.groups()
            name = name.strip()
            name = name[1:].rstrip() if name.startswith("\\") else name
            if hi is None:
                bits = [(name, None)]
            else:
                hi, lo = int(hi), int(lo)
                bits = [(name, b) for b in (range(hi, lo - 1, -1) if hi >= lo else range(hi, lo + 1))]
            ranges[name] = bits
            if d != "wire":
                ports.append((d, name))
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
            typ = m.group(1)
            typ = typ[1:].rstrip() if typ.startswith("\\") else typ
            body = []
            while not lines[i].startswith("  );"):
                body.append(lines[i])
                i += 1
            i += 1
            cells.append((typ, re.findall(r"\.(\w+)\(([^()]*)\)", "\n".join(body))))
            continue
        raise ValueError("cannot read line %r" % line)
    return ranges, ports, assigns, cells


def load(path):
    lines = open(path, encoding="utf-8").read().split("\n")
    modules = {}
    i = 0
    while i < len(lines):
        m = MODULE_RE.match(lines[i])
        if not m:
            if lines[i].strip() and not lines[i].startswith("/*"):
                raise ValueError("cannot read %s:%d" % (path, i + 1))
            i += 1
            continue
        j = i
        while not lines[j].rstrip().endswith(");"):
            j += 1
        k = j + 1
        while not lines[k].startswith("endmodule"):
            k += 1
        name = m.group(1)
        modules[name[1:] if name.startswith("\\") else name] = parse_module(lines[j + 1:k])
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


class Nets:
    def __init__(self):
        self.parent = {}

    def root(self, net):
        self.parent.setdefault(net, net)
        while self.parent[net] != net:
            self.parent[net] = self.parent[self.parent[net]]
            net = self.parent[net]
        return net

    def join(self, a, b):
        ra, rb = self.root(a), self.root(b)
        if ra < rb:
            ra, rb = rb, ra
        self.parent[ra] = rb


def build(mod):
    ranges, ports, assigns, raw = mod
    nets = Nets()
    for bits in ranges.values():
        for bit in bits:
            nets.root(bit)
    for a, b in assigns:
        nets.join(a, b)
    consts, cells, text, ties = {}, [], Counter(), Counter()
    for typ, pins in raw:
        if typ in TIES:
            consts[nets.root(bits_of(pins[0][1], ranges)[0])] = "C1" if typ == TIES[0] else "C0"
            ties[typ] += 1
            continue
        if typ.startswith("sg13g2_"):
            text[typ] += 1
        pin_bits = []
        for pin, expr in pins:
            expanded = [nets.root(b) for part in parts_of(expr) for b in bits_of(part, ranges)]
            pin_bits.extend(((pin, j) if len(expanded) > 1 else pin, b) for j, b in enumerate(expanded))
        cells.append((typ, pin_bits))
    touched = {b for _, pins in cells for _, b in pins}
    live = {b for b in (nets.root(x) for x in nets.parent) if b in touched}
    read = {n: v for n, v in consts.items() if n in touched}
    port_map = {nets.root(b): (d, b) for d, name in ports for b in ranges[name] if nets.root(b) in live}
    return cells, live, read, port_map, text, ties


def pin_key(p):
    return p if isinstance(p, tuple) else (p, 0)


def refine(cells, nets, consts, ports):
    pin_id = {p: i for i, p in enumerate(sorted({pin_key(p) for _, pins in cells for p, _ in pins}))}
    type_id = {t: i for i, t in enumerate(sorted({t for t, _ in cells}))}
    port_id = {v: i for i, v in enumerate(sorted(set(ports.values())))}
    cc = [type_id[t] for t, _ in cells]
    nc = {}
    for n in nets:
        if n in consts:
            nc[n] = len(type_id) + {"C0": 0, "C1": 1}[consts[n]]
        elif n in ports:
            nc[n] = len(type_id) + 2 + port_id[ports[n]]
        else:
            nc[n] = len(type_id) + 2 + len(port_id)
    inc = defaultdict(list)
    for i, (_, pins) in enumerate(cells):
        for p, b in pins:
            inc[b].append((i, pin_id[pin_key(p)]))
    prev = None
    while True:
        sig = [(cc[i], tuple(sorted((pin_id[pin_key(p)], nc[b]) for p, b in pins))) for i, (_, pins) in enumerate(cells)]
        rank = {s: k for k, s in enumerate(sorted(set(sig)))}
        cc = [rank[s] for s in sig]
        sig = {n: (nc[n], tuple(sorted((cc[i], p) for i, p in inc[n]))) for n in nets}
        rank = {s: k for k, s in enumerate(sorted(set(sig.values())))}
        nc = {n: rank[sig[n]] for n in nets}
        total = len(set(cc)) + len(set(nc.values()))
        if total == prev:
            return cc, nc
        prev = total


def isomorphic(old, new):
    co, no, ko, po = old[:4]
    cn, nn, kn, pn = new[:4]
    if len(co) != len(cn) or len(no) != len(nn) or Counter(ko.values()) != Counter(kn.values()):
        return False
    if set(po.values()) != set(pn.values()):
        return False
    cco, nco = refine(co, no, ko, po)
    ccn, ncn = refine(cn, nn, kn, pn)
    if Counter(cco) != Counter(ccn) or Counter(nco.values()) != Counter(ncn.values()):
        return False
    if len(set(ccn)) != len(cn) or len(set(cco)) != len(co) or len(set(ncn.values())) != len(nn):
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
    mult = elaboration(old_modules)
    old = {name: build(m) for name, m in old_modules.items()}
    new = {name: build(m) for name, m in new_modules.items()}
    ok = True
    print("module      x  cells (text)  tiehi read  tielo read  tiehi unread  tielo unread  non-tie logic")
    for name in old_modules:
        _, _, ko, _, to, ti_o = old[name]
        _, _, kn, _, tn, ti_n = new[name]
        read_o, read_n = Counter(ko.values()), Counter(kn.values())
        same = isomorphic(old[name], new[name])
        ok &= same
        print("%-11s %-2d %6d -> %-6d %5d -> %-5d %5d -> %-5d %7d -> %-7d %7d -> %-7d %s" % (
            short(name), mult[name], sum(to.values()) + sum(ti_o.values()), sum(tn.values()) + sum(ti_n.values()),
            read_o["C1"], read_n["C1"], read_o["C0"], read_n["C0"],
            ti_o[TIES[0]] - read_o["C1"], ti_n[TIES[0]] - read_n["C1"],
            ti_o[TIES[1]] - read_o["C0"], ti_n[TIES[1]] - read_n["C0"],
            "isomorphic" if same else "DIFFERENT"))
    text = [Counter(), Counter()]
    elab = [Counter(), Counter()]
    for name in old_modules:
        for side, built in ((0, old), (1, new)):
            counts = built[name][4] + built[name][5]
            text[side].update(counts)
            elab[side].update({t: v * mult[name] for t, v in counts.items()})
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
    sys.exit(main())
