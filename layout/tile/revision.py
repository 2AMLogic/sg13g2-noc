"""Which bytes the tile checks read: the bindings of the selected tile revision (issue #268).

Each output under layout/tile/out is bound to one sha256 in exactly one place:

  Git output    a row of out/SHA256SUMS; the file is tracked and must hash to its row.
  store-held    an entry of the selected revision's `klt artifact` manifest,
                layout/tile/revisions/<id>/manifest.json, whose `name` is the output's
                repository-relative path. <id> is the one line of out/REVISION. The
                checkout file is never read for it: absent or an older copy, the
                manifest's digest is the output's.

An output bound twice or not at all, a name that is not the output's path, or a malformed
digest is refused (exit 2): no check guesses. Everything here is offline. It shows that the
records agree with each other; it cannot show that the store holds the bytes. Custody is
layout/tile/custody.sh, which asks the broker.

Usage:  python3 -I layout/tile/revision.py check                 committed reports are of the bound outputs
        python3 -I layout/tile/revision.py binding NAME           "git|store SHA256 PATH|MANIFEST#NAME"
        python3 -I layout/tile/revision.py manifest               the selected manifest, if one is selected
        python3 -I layout/tile/revision.py regen DIR [REF]        DIR's regenerated outputs against the
                                                                 bindings committed at REF (default HEAD)
        python3 -I layout/tile/revision.py custody EXIT REPORT    verdict on a `klt artifact verify` run
        python3 -I layout/tile/revision.py pins LEF               header and PIN blocks of a tile LEF
        python3 -I layout/tile/revision.py summary DESIGN COMMAND CHECK...
                                                                 the selected record's summary.json
Exit:   0 holds; 1 does not; 2 the record cannot be used; 4 (custody) nothing is store-held.
"""
import hashlib
import json
import posixpath
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = "layout/tile/out"
REVISIONS = "layout/tile/revisions"
REPORTS = "layout/tile/reports"
OUTPUTS = ("noc_tile.gds", "noc_tile.lef", "noc_tile.v")
PINS = "noc_tile.pins.lef"
SHA = re.compile(r"[0-9a-f]{64}")
ENTRY = {"sha256", "size", "kind", "producer", "uri", "name", "media_type"}
PRODUCER = {"tool", "version", "loom.repo", "commit"}
SUMMARY = ("design_revision", "tools", "pdk", "command", "checks")


class Unusable(Exception):
    """The committed record does not bind every output exactly once."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def worktree(root=ROOT):
    """Read a repository-relative path from the checkout; None if it is not a file."""
    def read(rel):
        path = Path(root, rel)
        return path.read_bytes() if path.is_file() else None
    return read


def committed(ref, root=ROOT):
    """Read a repository-relative path as committed at ref: never the working tree."""
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    if git("rev-parse", "--verify", "--quiet", ref + "^{commit}").returncode:
        raise Unusable(f"{ref} is not a commit of this checkout")

    def read(rel):
        blob = git("cat-file", "blob", f"{ref}:{rel}")
        return blob.stdout if blob.returncode == 0 else None
    return read


def text(read, rel):
    data = read(rel)
    try:
        return None if data is None else data.decode()
    except UnicodeDecodeError:
        raise Unusable(f"{rel} is not text") from None


def load(read, rel):
    raw = text(read, rel)
    if raw is None:
        raise Unusable(f"no {rel}")
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise Unusable(f"{rel} is not JSON: {exc}") from None


def at(doc, *keys):
    """doc[k1][k2]..., or None where a level is missing."""
    for key in keys:
        doc = doc.get(key) if isinstance(doc, dict) else None
    return doc


def entry_problem(entry):
    """klt's manifest entry shape (docs/cli/artifact.md), with name and media_type required."""
    if not isinstance(entry, dict) or set(entry) != ENTRY:
        return "must carry exactly " + ", ".join(sorted(ENTRY))
    sha, producer, uri, name = entry["sha256"], entry["producer"], entry["uri"], entry["name"]
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        return "sha256 must be 64 lowercase hex digits"
    if type(entry["size"]) is not int or entry["size"] < 1:
        return "size must be a positive integer"
    if entry["kind"] != "evidence":
        return "kind must be evidence"
    if (not isinstance(producer, dict) or set(producer) != PRODUCER
            or not all(isinstance(producer[k], str) and producer[k] for k in ("tool", "version", "loom.repo"))
            or not isinstance(producer["commit"], (str, type(None)))):
        return "producer must carry exactly tool, version, loom.repo and commit"
    if not isinstance(uri, str) or not re.fullmatch(r"artifact:[^/\s]\S*", uri) or uri.rsplit("/", 1)[-1] != sha:
        return "uri must be artifact:<key> with a key ending in the entry's sha256"
    if (not isinstance(name, str) or not name or "\\" in name or name.startswith(("/", "../"))
            or name in (".", "..") or posixpath.normpath(name) != name):
        return f"name {name!r} is not a repository-relative path"
    if not isinstance(entry["media_type"], str) or not re.fullmatch(r"[\w.+-]+/[\w.+-]+", entry["media_type"]):
        return "media_type must be a type/subtype string"
    return None


def bindings(read, summarized=True):
    """({output: {kind, sha256, ...}}, selected record or None); Unusable unless each is bound once."""
    bound, record = {}, None
    for line in (text(read, f"{OUT}/SHA256SUMS") or "").splitlines():
        row = re.fullmatch(r"([0-9a-f]{64})  (\S+)", line)
        if not row or row[2] not in OUTPUTS:
            raise Unusable(f"out/SHA256SUMS: {line!r} is not '<sha256>  <{'|'.join(OUTPUTS)}>'")
        if row[2] in bound:
            raise Unusable(f"{row[2]}: ambiguous, out/SHA256SUMS has two rows for it")
        bound[row[2]] = {"kind": "git", "sha256": row[1], "source": f"{OUT}/SHA256SUMS"}

    pointer = text(read, f"{OUT}/REVISION")
    if pointer is not None:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\n", pointer):
            raise Unusable("out/REVISION must be one line naming a directory of layout/tile/revisions")
        rev = pointer.strip()
        path = f"{REVISIONS}/{rev}/manifest.json"
        manifest = load(read, path)
        if (not isinstance(manifest, dict) or manifest.get("schema_version") != 1
                or not isinstance(manifest.get("entries"), list)):
            raise Unusable(f"{path} is not {{schema_version: 1, entries: [...]}}")
        seen, stored = set(), []
        for index, entry in enumerate(manifest["entries"]):
            problem = entry_problem(entry)
            if problem:
                raise Unusable(f"{path} entry {index}: {problem}")
            name = entry["name"]
            if name in seen:
                raise Unusable(f"{path}: ambiguous, two entries are named {name}")
            seen.add(name)
            base = posixpath.basename(name)
            if base not in OUTPUTS:
                continue  # another store-held file of this revision; not a tile output
            if name != f"{OUT}/{base}":
                raise Unusable(f"{path}: entry name {name} is not the output's path {OUT}/{base}")
            if base in bound:
                raise Unusable(f"{base}: ambiguous, bound by out/SHA256SUMS and by {path}")
            bound[base] = {"kind": "store", "sha256": entry["sha256"], "size": entry["size"],
                           "source": path, "ref": f"{path}#{name}"}
            stored.append(base)
        if not stored:
            raise Unusable(f"out/REVISION selects {path}, which binds no tile output")
        record = {"revision": rev, "manifest": path, "dir": f"{REVISIONS}/{rev}"}

    missing = [name for name in OUTPUTS if name not in bound]
    if missing:
        raise Unusable(f"{', '.join(missing)}: bound by neither out/SHA256SUMS nor a selected manifest")
    if record:
        facts = summary_facts(read, record, bound)
        if summarized:
            check_summary(read, record, facts)
    return bound, record


def summary_facts(read, record, bound):
    """What the record's summary must say of the bindings: each output's digest and where it is
    held, and for a store-held LEF the committed cut of its PIN blocks (the pin tests read it)."""
    facts = {"outputs": {f"{OUT}/{name}": {"sha256": b["sha256"], "storage": b["kind"]} for name, b in bound.items()}}
    if bound["noc_tile.lef"]["kind"] == "store":
        record["pins"] = f"{record['dir']}/{PINS}"
        pins = read(record["pins"])
        if pins is None:
            raise Unusable(f"no {record['pins']}: the PIN blocks of a store-held LEF are committed (revision.py pins)")
        facts["pins"] = {"sha256": digest(pins), "lef_sha256": bound["noc_tile.lef"]["sha256"]}
    return facts


def check_summary(read, record, facts):
    """The record's summary names this revision and these bindings, and carries the required facts."""
    path = f"{record['dir']}/summary.json"
    summary = load(read, path)
    if not isinstance(summary, dict) or summary.get("schema_version") != 1 or summary.get("revision") != record["revision"]:
        raise Unusable(f"{path} is not the schema_version 1 summary of revision {record['revision']}")
    absent = [key for key in SUMMARY if not summary.get(key)]
    if absent:
        raise Unusable(f"{path} lacks {', '.join(absent)}")
    for key, want in facts.items():
        if summary.get(key) != want:
            raise Unusable(f"{path} {key} differs from the bindings: want {json.dumps(want, sort_keys=True)}")


def write_summary(read, design, command, checks):
    """summary.json of the selected record: the bindings, the pins of record and how it was produced."""
    bound, record = bindings(read, summarized=False)
    if not record or not design or not command or not checks:
        raise Unusable("summary needs out/REVISION to select a record, a design revision, a command and the checks run")
    return {"schema_version": 1, "revision": record["revision"], "design_revision": design, "command": command,
            "checks": checks, "tools": load(read, "layout/tools.json"), "pdk": load(read, "layout/pdk.json"),
            **summary_facts(read, record, bound)}


def cut_pins(lef):
    """A tile LEF up to its obstructions: every PIN block, which is all a pin check reads."""
    kept = []
    for line in lef.splitlines(keepends=True):
        if line.startswith(b"  OBS"):
            break
        kept.append(line)
    return b"".join(kept) + b"END noc_tile\nEND LIBRARY\n"


def selected_pins(read):
    """PIN blocks of the selected LEF: cut from the tracked file, or the store-held LEF's committed cut."""
    bound, record = bindings(read)
    if bound["noc_tile.lef"]["kind"] == "store":
        return read(record["pins"])
    lef = read(f"{OUT}/noc_tile.lef")
    if lef is None:
        raise Unusable("the tracked out/noc_tile.lef is missing")
    return cut_pins(lef)


def check(read):
    """Problems with the committed outputs and reports of the selected revision; [] if there are none."""
    bound, _ = bindings(read)
    problems = []
    for name, b in bound.items():
        if b["kind"] == "git":  # a store-held output is not read here, whatever is at its path
            data = read(f"{OUT}/{name}")
            if data is None:
                problems.append(f"{name}: tracked file is missing; out/SHA256SUMS pins it at {b['sha256']}")
            elif digest(data) != b["sha256"]:
                problems.append(f"{name}: tracked file hashes to {digest(data)}; out/SHA256SUMS pins it at {b['sha256']}")
    gds, netlist = "sha256:" + bound["noc_tile.gds"]["sha256"], bound["noc_tile.v"]["sha256"]
    abstract = at(load(read, f"{REPORTS}/lef-abstract.json"), "provenance", "input")
    extract = load(read, f"{REPORTS}/extract.json")
    lvs = load(read, f"{REPORTS}/lvs.json")
    extracted, spice = at(extract, "provenance", "input", "content_hash"), at(extract, "netlist_sha256")
    if at(abstract, "role") != "layout" or at(abstract, "content_hash") != gds:
        problems.append(f"reports/lef-abstract.json abstracts layout {at(abstract, 'content_hash')}, not the selected GDS {gds}")
    if extracted != gds:
        problems.append(f"reports/extract.json extracted {extracted}, not the selected GDS {gds}")
    if not isinstance(spice, str) or at(lvs, "environment", "layout_sha256") != spice:
        problems.append("reports/lvs.json layout_sha256 is not the netlist reports/extract.json extracted")
    if at(lvs, "environment", "reference_sha256") != netlist:
        problems.append(f"reports/lvs.json reference_sha256 is not the selected noc_tile.v {netlist}")
    if at(lvs, "status") is None or at(lvs, "power_connectivity", "status") is None:
        problems.append("reports/lvs.json carries no verdict")
    return problems


def regen(directory, ref, root=ROOT):
    """Regenerated outputs in directory against the bindings committed at ref: rows differing, or None."""
    bound, _ = bindings(committed(ref, root))
    differing = 0
    for name in OUTPUTS:
        path = Path(directory, name)
        got = digest(path.read_bytes()) if path.is_file() else "absent"
        same = got == bound[name]["sha256"]
        differing += not same
        print(f"{'match ' if same else 'DIFFER'} {name}: regenerated {got}, "
              f"baseline {bound[name]['sha256']} ({ref}:{bound[name]['source']})")
    return differing


def custody(read, exit_code, report_path):
    """Problems with a broker-backed `klt artifact verify MANIFEST --format json` run; None if nothing is store-held."""
    bound, record = bindings(read)
    stored = {name: b for name, b in bound.items() if b["kind"] == "store"}
    if not stored:
        return None
    problems = []
    if exit_code != "0":
        problems.append(f"klt artifact verify exited {exit_code}")
    try:
        report = json.loads(Path(report_path).read_text())
    except (OSError, ValueError):
        report = None
    if not isinstance(report, dict) or not isinstance(report.get("entries"), list):
        return problems + ["klt artifact verify printed no report"]
    if "mode" in report or report.get("manifest") != record["manifest"] or report.get("status") != "ok":
        problems.append(f"the report is not a broker-backed 'ok' for {record['manifest']} "
                        f"(mode {report.get('mode', 'broker')}, manifest {report.get('manifest')}, status {report.get('status')})")
    for name, b in stored.items():
        rows = [row for row in report["entries"] if isinstance(row, dict)
                and (row.get("name"), row.get("sha256"), row.get("size")) == (f"{OUT}/{name}", b["sha256"], b["size"])]
        status = [row.get("status") for row in rows]
        if status != ["ok"]:
            problems.append(f"{name}: the store did not verify entry {b['sha256']} (status {status or 'not reported'})")
    return problems


def main(argv):
    read = worktree()
    try:
        if argv == ["check"]:
            problems = check(read)
        elif len(argv) == 2 and argv[0] == "binding" and argv[1] in OUTPUTS:
            b = bindings(read)[0][argv[1]]
            print(b["kind"], b["sha256"], b.get("ref", f"{OUT}/{argv[1]}"))
            return 0
        elif argv == ["manifest"]:
            record = bindings(read)[1]
            print(record["manifest"] if record else "")
            return 0
        elif len(argv) in (2, 3) and argv[0] == "regen":
            differing = regen(argv[1], argv[2] if len(argv) == 3 else "HEAD")
            print("regen: every output matches its committed binding" if not differing
                  else f"regen: {differing} output(s) differ from the committed binding", file=sys.stderr)
            return 1 if differing else 0
        elif len(argv) == 3 and argv[0] == "custody":
            problems = custody(read, argv[1], argv[2])
            if problems is None:
                print("custody: no output of the selected revision is store-held; Git holds all of them", file=sys.stderr)
                return 4
            if not problems:
                print("custody: the store holds every store-held output of the selected revision")
        elif len(argv) == 2 and argv[0] == "pins":
            sys.stdout.buffer.write(cut_pins(Path(argv[1]).read_bytes()))
            return 0
        elif len(argv) >= 4 and argv[0] == "summary":
            print(json.dumps(write_summary(read, argv[1], argv[2], argv[3:]), indent=2))
            return 0
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except Unusable as exc:
        print(f"revision.py: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(f"revision.py: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
