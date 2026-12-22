# verification

`run.sh` is the single entry point; it dispatches on its first argument
(`endpoints`, `endpoints-selftest`, `router`, `mesh`, `mesh-gl`, `all`).
cocotb is never installed on the host: `run.sh` provisions it per run in a
throwaway `uvx` environment at the version pinned in `layout/tools.json`, and
refuses a mismatch with Icarus or cocotb. Icarus and Yosys are worker tools.

The three drivers -- `endpoints/run_bench.py`, `router/runner.py` and
`mesh/run_bench.py` -- share `lib_bench.py`, which owns the cocotb-launch
invariants every bench must get right: Icarus with `-g2005` and one timescale
for all three, `always=True` with a per-run build directory, deleting the
per-build results file *before* the run so a failed build or import can never
be read as the previous run's results, reporting a failed build or run as the
harness's own verdict rather than a traceback, and counting a run as passing
only if it ran at least one test and none failed. Each driver keeps only what
is its own: which sources it builds, which test module it runs, and how it
shapes and reports its results. This mirrors `layout/lib.sh` on the shell side.

One layer up, the two endpoint-side benches -- `endpoints/test_endpoints.py` and
`mesh/test_mesh.py` -- share `common/bench_vocab.py`, which owns the scoreboard
vocabulary they must agree on: the five sticky error flags of `rtl/noc_tchk.v`
with their text, the sweep grid (`RATES`, `LENGTHS`, `NPKTS`, `WATCHDOG`), and
`thresh()` / `drain_bound()`. A check added to `noc_tchk.v` is added there once,
not once per bench. Each bench keeps what is genuinely its own -- its patterns,
its node geometry, and its own failure-message prefix (the mesh names every
check in brackets, the endpoints bench does not). `common/` holds only that
module, and each driver puts `common/` on `sys.path` rather than
`verification/`, which would shadow installed packages inside the simulator
(`requests/`); `lib_bench.py`'s docstring records why.

`selftest_lib_bench.py` is the committed guard on the two anti-false-pass
invariants in that list -- deleting the per-build results file before the run,
and refusing a run that executed no tests (issue #92). It stubs
`cocotb_tools.runner`, so it needs neither cocotb nor Icarus and does not go
through `run.sh`:

```
python3 -I verification/selftest_lib_bench.py   # exit 0 = both invariants hold
```

It runs on every pull request (`.github/workflows/signoff.yml`), which the
benches themselves cannot: item 9's cold start is `local_only`.

`selftest_run_sh.py` is the committed guard on the verdict one layer up: how
`run.sh` itself judges a negative control. It runs the real dispatcher
(`run.sh all`, `run.sh endpoints-selftest`) with `iverilog` and `uvx` replaced
by stand-ins on PATH that report the pinned versions and play each bench launch
from a scenario, so it needs no simulator, no cocotb and no network, and what
is under test is the shell itself -- the bench chain and the two control
loops, exactly as the cold start runs them:

```
python3 -I verification/selftest_run_sh.py   # exit 0 = every case holds
```

Both control loops use one rule (`expect_trip` in `run.sh`): a control counts
as tripped only if it exits 1 *and* prints a line `tripped: <check>` naming a
check that invocation observed, which is what both drivers print. Before
issue #181 the mesh loop in `run.sh all` discarded the output and took any
non-zero status as a trip, so a launcher that died with exit 2 before the
bench started passed all three mesh controls -- and the item-9 cold start with
them. The self-test plays that case and its siblings for both loops (a control
that exits 0, one that exits 1 without naming a check, one that never
launches) plus the positive benches, and runs on every pull request beside the
`lib_bench` selftest.

The same stand-ins record each version probe, so every case also asserts the
preflight runs once per `run.sh` invocation: one Icarus probe and one cocotb
probe, however many drivers the dispatch launches (issue #222 -- `run.sh all`
runs its benches as shell functions and no longer re-enters itself as a child
script per bench and control, which probed each version eight times). Two
cases play a stand-in reporting an unpinned version: `run.sh` must exit 2
naming the pin, before any bench launch.

`check_mesh_build_agreement.py` is the committed guard on the other
duplication in this directory: the mesh build is declared twice -- by
`mesh/run_bench.py` (its `SOURCES` plus what `run()` passes to
`build_and_run`, together with `lib_bench.py`'s `TIMESCALE`/`BUILD_ARGS`) for
the cocotb path, and by `mesh/klt-request-common.json` for the `fv.sh` path --
and a source file or launch option added to one and not the other would leave
`klt functional-verification` elaborating a different design than the bench of
record builds (issues #109, #114). It imports the bench with `cocotb_tools`
stubbed, records the keyword arguments `run()` actually passes to
`build_and_run`, and compares all seven fields the request JSON declares
(`sources`, `hdl_toplevel`, `testbench.module`, `testbench.search_path`,
`options.includes`, `options.timescale`, `options.build_args`), failing on any
disagreement and on any JSON key it does not compare. Like the selftest it
needs neither cocotb nor Icarus:

```
python3 -I verification/check_mesh_build_agreement.py   # exit 0 = all seven fields agree
```

`hermetic.sh` is the CI step behind all of these: one `check` line per command
that needs no simulator, klt or network -- this directory's three selftests and
two drift checks, `spec/check-rows.py`, `layout/tile/selftest.sh` and
`layout/mesh/selftest_compare_netlists.py`, the regression controls of the
comparator behind the isomorphism claim in `layout/README.md` (unguarded until
issue #237). Every check runs even after one fails, and each failure is named.
The list lives in the script rather than in `signoff.yml` because the workflow
is in item 10's hygiene inventory, so each edit to it costs a regenerated
`evidence/item10.json` from a simulator host, while the script is in no
inventory. It is not a mode of `run.sh`: that file is in item 9's inventory and
probes Icarus and cocotb before any dispatch.

```
verification/hermetic.sh   # exit 0 = every check passed; the hermetic half of CI, locally
```

## Endpoints loopback (issue #19)

```
verification/run.sh endpoints                 # exit 0 = every run clean; writes endpoints/results.json
verification/run.sh endpoints --neg corrupt   # negative control: exits non-zero, names the check
verification/run.sh endpoints --neg skipseq
verification/run.sh endpoints-selftest        # both controls; exit 0 only if each exits 1 and names its check
```

`endpoints/` holds `loopback.v` (generator -> link register -> checker, credit
back through its own register), the cocotb bench `test_endpoints.py` and the
driver `run_bench.py`. About 20 s end to end.

What it runs (all simulated, 64 packets per run):

- **Sweep**: 3 patterns x 7 rates (0.05 .. 1.0) x lengths 1, 4, 16, at node (0, 1)
  of a 2 x 2 mesh with `DEPTH` 4, plus rate 1.0 with a random-stall checker
  (`stall_max` 8).
- **Depth 1**: rate 1.0, every pattern and length, with and without stall.
- **Coordinates**: every node of a 2 x 2 and a 4 x 4 mesh, every pattern, so
  transpose and hotspot are exercised from all positions.

Scoreboard per run (`spec/noc.md` §5): no loss, no duplication, in order per
(src, dst), payload integrity (the checker's own flags), the generator log
equal to the head flits on the link, destinations inside the pattern, and drain
within `npkts * length * (stall_max + 4 + depth) + 1000` cycles after
injection ends. A watchdog fails the run if no flit is accepted for 400 cycles
after injection ends. 64 packets per node keeps every (src, dst) sequence
number far below the 65536 wrap.

`results.json` records, per run: pattern, rate, length, node, stall, depth,
packets sent and received, errors, drained, the drain bound, achieved offered
rate and latency (generation to last flit accepted, cycles, simulated). It is
regenerated by each run; commit a new one only as new evidence.

Not covered here: the router and the mesh top (see below); latency or throughput
through a network is measured by the mesh bench.

## Router (issue #18)

```
verification/run.sh router                       # DEPTH=4, then DEPTH=1; exit 0 = all pass
NEG=NEG_YX_TURN verification/run.sh router       # negative control, must exit 1
NEG=NEG_DROP_CREDIT verification/run.sh router   # negative control, must exit 1
```

Same cocotb provisioning as the endpoints bench (per-run `uvx` environment, no
venv in the repo).

## `router/`

`test_noc_router.py` drives `rtl/noc_router.v` in isolation at (X, Y) = (1, 1) of
a notional 4 x 4 mesh. The bench plays the tile edge: one link register per
direction (forward flit, reverse credit), so the credit round trip is the 4
cycles 0002 sizes depth 4 for. Sources obey credits; sinks buffer `DEPTH` flits
and return a credit when they consume, optionally with random bounded stalls.

Checks, named in every failure message:

- `[scoreboard]` (spec section 5): no loss, no duplication, in order per
  (source input, destination), payload and `last` intact (which also catches
  interleaving), packet leaves the output XY says, injected equals delivered.
- `[credit-conservation]`: every cycle, for all ten links, source/router credits +
  flits in flight or buffered + credits in flight = `DEPTH`.
- `[watchdog]`: no flit accepted at any output for 100 cycles while flits are in
  the system.
- `[drain]`: everything accepted within 200 + 4 x (max stall + 2) x (flits still
  in the network when injection ends) cycles.

Tests: a packet from every input to every output it can legally reach (1 and 4
flits); zero-load latency; back-to-back packets; two inputs contending for one
output; random legal traffic at rates 0.05 / 0.3 / 0.7 / 1.0 with lengths 1, 4,
16; the adversarial test (all five inputs, 16-flit packets, rate 1.0, random
sink stalls, then a four-neighbour hotspot to the local output); uncontended
throughput. `run.sh` runs the whole set at `DEPTH=4` and `DEPTH=1`.

Latency and throughput lines are labelled SIMULATED and carry their pattern,
length and DEPTH. In the packet header the source field `[27:24]` holds the
input port number here, standing in for the source node.

Not covered here: reset applied mid-traffic and the rate x length sweeps
(mesh/endpoint benches), and the watchdog has no negative control of its own
(the credit-drop control is caught first by the credit assertion).

## Mesh (issue #25)

```
verification/run.sh mesh                          # DEPTH=4 then DEPTH=1; exit 0 = every run clean; ~3.5 min
NEG=NEG_DROP_CREDIT verification/run.sh mesh      # negative control, must exit 1 and name the check
NEG=NEG_CORRUPT     verification/run.sh mesh
NEG=NEG_SKIPSEQ     verification/run.sh mesh
verification/run.sh all                           # every bench plus the mesh controls (item-9 cold start);
                                                  # each control must exit 1 and name its check
```

`mesh/` holds the cocotb bench `test_mesh.py` and the driver `run_bench.py`. The
DUT is the shipped `rtl/noc_mesh.v` (four tiles: router, generator, checker, edge
link registers), configuration broadcast to all four endpoints, 64 packets per
node per run, results in `mesh/results.json` (regenerated by each run; simulated).

Checks, named in every failure message (`spec/noc.md` section 5):

- `[scoreboard]`: every generated (src, dst, seq) arrives exactly once at its
  destination, in order per pair; the generation log is dense per pair; flit and
  packet totals match.
- `[checker]`: the endpoints' sticky flags (payload, sequence, destination, framing).
- `[pattern]`: transpose destinations, hotspot share near 0.5, never self.
- `[credit-conservation]`: for every tile-edge link and both endpoint ports, from
  register state, sender credits + flit in the router register + flit in the link
  register + receiver buffer + credit in the credit register = `DEPTH`. Checked
  every cycle in the adversarial, depth-1, reset and negative runs, every 16th
  cycle in the sweep (a lost or duplicated credit persists, so sampling catches it).
- `[watchdog]`: no flit accepted anywhere for 400 cycles while packets are outstanding.
- `[drain]`: all packets accepted within `total_flits * (stall_max + 4 + depth) + 1000`
  cycles after the last packet is generated.
- `[reset]`: reset applied mid-traffic really interrupted traffic, and leaves
  buffers, link registers and credit counters clean.

Runs (DEPTH=4): uniform / transpose / hotspot x rates 0.05 .. 1.0 x lengths 1, 4,
16; adversarial rate-1.0 runs (diagonal, transpose, uniform, hotspot; lengths 16 and
4; sink stalls up to 15); reset mid-traffic. DEPTH=1: hotspot at lengths 1, 4, 16
with and without stalls, plus diagonal, transpose and uniform with long packets;
reset mid-traffic.

The diagonal-opposite pattern (every node sends to the node across the mesh) is
not one of the generator's three patterns. The bench pins each generator's
destination to the opposite node over VPI (`DiagonalPin` in `test_mesh.py`: here,
the RTL's `dst_id` net); no RTL is changed. Transpose covers
only the (1,0) <-> (0,1) pair, since the diagonal nodes idle.

Negative controls reuse the RTL `ifdef`s: `NEG_DROP_CREDIT` (router swallows a
credit; trips `[credit-conservation]`), `NEG_CORRUPT` (trips `[checker]`),
`NEG_SKIPSEQ` (trips `[checker]` and `[scoreboard]`). `NEG_YX_TURN` is not offered
here: in a 2 x 2 mesh no packet continues in Y after a Y hop, so the turn it injects
never occurs; the isolated router bench covers it.

## Mesh at gate level (issue #69)

```
verification/run.sh mesh-gl                        # exit 0 = every run clean; writes mesh/results-gl.json; ~22 min
verification/run.sh mesh-gl --inject-fault         # negative control: exits 1 and names the check; ~20 s
```

`mesh-gl` runs the same `mesh/test_mesh.py` bench, zero delay, on the committed
gate-level netlist `layout/mesh/netlist/noc_mesh.v` (the Yosys `sg13g2_stdcell`
netlist of the 2 x 2 mesh, #24) together with the PDK's Verilog cell models
(`sg13g2_udp.v`, `sg13g2_stdcell.v`) from the IHP-Open-PDK release pinned in
`layout/pdk.json`, looked up under `$PDK_ROOT` (default `~/share/pdk`, as
`layout/lib.sh` resolves it). No RTL is compiled into the run and no cell model is
hand-written. DEPTH 4 set only (`sweep`, `adversarial`, `reset`): the netlist is
synthesized at DEPTH 4 and takes no `-PDEPTH`. cocotb and Icarus are pinned as for
every other mode. Three guards exit 2 before anything is simulated:
`layout/mesh/check.sh` (the RTL has not changed since the netlist was generated, and
the netlist is the bytes the synthesis report hashed), both installed cell models
match the SHA-256 pins in `layout/pdk.json`,
and the netlist's sha256 equals `netlist_sha256` in `layout/mesh/reports/synthesize.json`.

The committed gate-level sweep took 1320.6 s (about 22 min) for DEPTH 4 alone.
The whole RTL `mesh` mode takes about 3.5 min. Item 9's cold start (`run.sh all`)
runs the RTL benches, so the longer gate-level sweep is a separate command.

What the committed run found: every one of the 76 runs clean, 16512 packets sent and
as many received, no checker error, and all 72 non-diagonal runs identical to the
RTL's `results.json` on every recorded field (packets, errors, drain, latency mean
and max, offered and accepted throughput, hot fraction). The records contain
aggregate timing metrics. The four diagonal runs pass the same checks and differ
in timing metrics because the pin below changes the generator's LFSR sequence.

The bench does two things differently on the netlist, each where it arises:

- **The diagonal pin.** The RTL's `dst_id` net does not survive synthesis: the
  destination selection is anonymous gate logic, and the wires Yosys kept
  (`rnd_dst`, `u1_r`, `u1_p`, `tr_id`) are aliases nothing reads. `DiagonalPin` falls
  back to the register the selection reads, `rng`, and holds its `rnd_dst` byte
  `[15:8]` at the smallest value whose uniform pick is the opposite node (the same
  `cfg_pattern 0`, so the same destination). cocotb 2 cannot force one bit of a
  packed vector, so the whole register is forced with the byte held, from the start
  of the run, and re-forced after every falling edge, a release first letting the
  flop's own update through; bit 7 of the byte is forced separately on `u2_r`, the
  net Yosys rooted that flop's output at (`rng[15]` is the alias). Everything that
  samples `rng` does so at a rising edge, so this is what forcing those eight flops
  would give: the destination stays pinned and the rest of the LFSR runs free. The
  `[pattern]` check reads the pinned destinations back off the `gen_dst` port, so a
  pin that missed is a failure, not a quieter test. The RTL path is unchanged
  (`dst_id` is forced for the run), so `results.json` is untouched.
- **X as data.** A gate-level netlist holds X on state a fault leaves unreset, and
  Icarus is X-pessimistic through gates. A probe that raised on it would end the run
  without naming the check. The Probe reads a register holding X/Z as `None` and its
  check fails naming the register (`[credit-conservation]`, or `[reset]` when the
  mesh is held in reset); a top-level port the bench logs from does the same through
  `port()` (`[checker]` for the error-flag ports, `[scoreboard]` for the logs).

Negative control (`--inject-fault`): a temp copy of the netlist with every
`sg13g2_xor2_1` swapped for `sg13g2_or2_1` (same pins, other function; the driver
refuses a copy whose instance count is not a whole number of tile copies of the
synthesis report's). It trips `[checker]` (`error flag: payload`),
`[credit-conservation]` (a generator's credits do not add up to `DEPTH`) and
`[scoreboard]` (X on `rx_pkt_valid`); all 76 runs fail. A named check in the
results of a failed test gives exit 1. A build or simulation failure without
that evidence gives exit 2.

`results-gl.json` records the netlist's sha256, the PDK release tag and tarball
sha256, the cell models' sha256, the wall-clock seconds and the same per-run points
as `results.json` (simulated). Regenerated by each run; commit a new one only as new
evidence. Any gate-level vs RTL divergence is filed as its own issue: the bench is
not loosened to pass.

## Mesh through `klt functional-verification` (issue #64)

```
verification/fv.sh    # exit 0 = DEPTH 4 and DEPTH 1 pass AND the negative control fails
```

Runs the same `mesh/test_mesh.py` bench as `run.sh mesh`, but through
`klt functional-verification` requests (one per build, since `DEPTH`
is a build parameter): `depth4` (sweep, adversarial, reset), `depth1` (depth1, reset)
and `neg` (`NEG_CORRUPT`, DEPTH 4, must fail). `fv.sh` assembles each request at run
time from `verification/mesh/klt-request-common.json` — the shared compile units,
toplevel, testbench and launch options — plus the per-request file in `requests/`,
which carries only what distinguishes the runs: `engine`, `parameters.DEPTH`,
`options.random_seed`, the `MESH_*` bench inputs in `env`, and `options.defines` for
the negative control. The envelopes are written to
`evidence/item5-functional-verification-mesh-{depth4,depth1,neg}.json`; these are the
functional half of T1 item 5 and need no routed layout. About 3 min.

- klt is fetched per run by uvx at the PyPI release pinned in `layout/tools.json`
  (`klayout-tools[functional-verification]==<version>`) through the shared
  `layout/lib.sh` preamble; `fv.sh` exits 2 if `klt --version` reports anything
  else. Nothing is installed host-wide and there is no fallback to `klt` on PATH.
- klt's `functional-verification` extra selects cocotb 2.1.0; `run.sh` uses the
  cocotb 2.0.1 pinned in `layout/tools.json`. Both pass the bench; the envelope's
  `environment.cocotb_version` records which one produced it.
- The envelope's one test (`run_all`) fails with only the count of failed runs; the
  tripped check (`[checker]`) is read by `fv.sh` from the bench's own results file and
  committed as the sidecar `evidence/item5-functional-verification-mesh-neg.tripped.json`
  (`{"define": ..., "checks": [...]}`). `fv.sh` fails if the negative control names no check.
  The bench results file is a per-run temp file (the request is copied with `MESH_OUT`
  overridden), so concurrent runs do not collide.
- Re-running reproduces every verdict, every `sim_time_ns` and the run counts.
  Four fields differ on every run, measured from two back-to-back `fv.sh` runs
  (a leaf-by-leaf comparison of the two fresh envelopes per request finds these
  four paths and nothing else, on all three envelopes): the wall-clock
  `tests[].real_time_s`; `environment.env.MESH_OUT` (the per-run temp path the
  bullet above describes); and `environment.results_xml.sha256` /
  `environment.test_log.sha256`, since both logs embed timestamps and that temp
  path. Strip the per-run fields — `jq -S 'del(.tests[].real_time_s, .environment.env.MESH_OUT, .environment.results_xml.sha256, .environment.test_log.sha256)'`
  on each envelope — and what remains is byte-identical, the committed
  envelopes included.
- What the envelopes record of their logs (klt 0.9.1-schema envelopes,
  produced under the 0.9.1 pin; `fv.sh` has not been re-run under the 0.10.9
  pin, so no claim is made about a schema transition there):
  `environment.results_xml`/`test_log`/`build_log` are each
  `{"path": null, "scope": "external", "sha256": ...}` with the hash populated —
  `path` is null because the artifacts live only in the per-run temp dir the
  bullet above describes, so only their hashes are recorded. `environment.tools`
  is present on every envelope and always the empty array `[]`. The `build_log`
  hash is the sha256 of the empty string — the build log is empty on every
  recorded run — so it is constant and reproduces trivially; it is not evidence
  of build byte-reproducibility.
- Nothing else runs `fv.sh` (item 9's cold start is `local_only`), so the path carries a
  hermetic guard: `fv.sh --emit-requests` prints its own request assembly and Python path
  as one JSON object on stdout, and `check_fv_requests.py` (run by `signoff.yml` on every
  PR, issue #122) asserts the assembled paths and the bench's imports resolve -- no
  simulator, no klt -- so a hoist like `ecf7ae5` fails CI instead of standing on `main`.

## Item-9 inventory

`attest/item9.json` lists every bench behind a claimed number with its cold-start
command (`verification/run.sh all`) and the PDK and tool pins. Regenerate and check:

```
uvx --from "klayout-tools==$(jq -r .klayout_tools.version layout/tools.json)" klt signoff --attest 9 --inventory attest/item9.json -o evidence/item9.json
uvx --from "klayout-tools==$(jq -r .klayout_tools.version layout/tools.json)" klt signoff --attest 9 --inventory attest/item9.json --check evidence/item9.json
```

The cold start is `local_only` (CI has no Icarus or cocotb worker), so `--check`
carries its committed outcome and re-verifies the file hashes and pins.
