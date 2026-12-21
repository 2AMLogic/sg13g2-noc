# Roadmap

sg13g2-noc carries a 2 x 2 narrow-link network-on-chip mesh on IHP SG13G2 from
ratified spec to routed, signed-off layout, and files every tool gap it meets
on the way against [klayout-tools](https://github.com/2AMLogic/klayout-tools).
The deliverable is all eleven T1 evidence items graded `met` or
`not_applicable` by `klt signoff` (tracker #3), for the ratified target in
[`spec/noc.md`](spec/noc.md): a 2 x 2 mesh closing post-route STA at 100 MHz at
the slow, typ and fast corners, DRC and LVS clean.

Status as of 2026-12-21, `main` @ `76496eb`.

`WORK_PLAN.md` is the generated label-state view; this file is the reasoned
plan. It orders the work; the evidence of record is
[`manifests/sg13g2-noc.signoff.json`](manifests/sg13g2-noc.signoff.json) and
the files it cites. The tracker for the whole gap is #3.

## Where it stands

Verdict of record (`manifests/sg13g2-noc.signoff.json`, graded by klt 0.10.9):
**3 of 11 T1 items met, 1 not applicable, 7 unmet** (all seven `no_evidence`).

| Item | State | Evidence or open issue |
|---|---|---|
| 1 Design sources | met | `manifests/attest/item1.json`; RTL in `rtl/`, mesh netlist `layout/mesh/netlist/noc_mesh.v`, regenerated under klt 0.10.9 (#227, PR #230) |
| 2 Layout | unmet | #26; parts a and b closed (#44, #45), part c open (#46, PR #232) |
| 3 DRC clean | unmet | #27 |
| 4 LVS clean | unmet | #28 |
| 5 Corner verification | unmet | #29; the functional half is recorded (`evidence/item5-functional-verification-mesh-*.json`) but not cited in the manifest |
| 6 Monte Carlo | not applicable | `spec/noc.not-applicable.json` |
| 7 Post-layout verification | unmet | #31 |
| 8 Characterization report | unmet | #32 |
| 9 Testbenches shipped | met | `evidence/item9.json` |
| 10 Repo hygiene | met | `evidence/item10.json` |
| 11 Power delivery | unmet | #34 |

On the README's maturity ladder the block has **one tile placed and routed**;
the rung is not complete until that tile is DRC/LVS-clean, and the mesh is not
yet assembled on `main`.

- Spec ratified (`spec/noc.md`, PR #6); decisions 0001 to 0007 in
  [`spec/decisions/`](spec/decisions/README.md): one tile master with the node
  id as a port (0004), all four tiles at R0 with the cfg/status band exiting
  by top-level routing (0006), an 840 um x 840 um tile (0007, shrinking 0005's
  1120 um).
- Router, endpoint loopback and 2 x 2 mesh benches with negative controls, all
  driven by `verification/run.sh`. The mesh bench also runs, zero delay, on
  the committed gate-level netlist (`mesh-gl`, #69, PR #231): 76 runs clean,
  with a fault-injection control
  ([`verification/README.md`](verification/README.md)).
- Mesh pre-route timing estimate at the three ratified corners (#96): +3.895 ns
  worst setup slack at the slow corner against the 10 ns clock. It is a
  netlist estimate with no parasitics and an ideal clock, and is not item-5
  evidence ([`layout/README.md`](layout/README.md)).
- **Routed tile committed** (#45, PR #228): `layout/tile/out/noc_tile.gds` and
  `noc_tile.lef`, pinned in `layout/tile/out/SHA256SUMS`. The route ran as one
  job on the batch backend. `layout/tile/reports/place-and-route.json` records
  0 route DRC violations, 0 unrouted nets, +1.97 ns worst setup slack at
  10 ns, and 1 antenna violation after repair. The [tile abutment checker](layout/tile/check_abut.py)
  matches named link pins on opposite edges. It checked 280 pairs with 0
  problems on each input (the P&R report and the tile LEF).
- klt is pinned once, at 0.10.9, in `layout/tools.json`; the second pin
  (`.github/klt-version`) is gone (#87). Reports graded under 0.8.x and 0.9.1
  stay beside the current ones as append-only evidence.

## Now

1. **2 x 2 mesh from tile macros, mesh GDS and the item-2 envelope** (#46, in
   progress as PR #232, changes requested). Four R0 instances of the committed
   tile at the 840 um pitch, per decisions 0006 and 0007. Done per #46's
   acceptance criteria: the routed mesh response and GDS committed,
   `klt place-and-route --check` exits 0, a fresh run reproduces the committed
   GDS hash, the manifest cites the item-2 envelope and item 2 reads `met`.
   Closing #46 closes #26.

Nothing else in the T1 chain is dispatchable today; see Blocked and waiting.

## Next

Closing #26 unblocks DRC (#27), LVS (#28) and STA (#29).

- **DRC on the routed tile and the assembled mesh** (#27). Done when item 3
  reads `met`, with DRC deck coverage quoted. The SG13G2 deck in klayout-tools
  is starter-grade ([`CLAUDE.md`](CLAUDE.md)): a rule it cannot check is a
  deck gap to file upstream, not something to route around.
- **LVS of the routed mesh against its gate-level netlist** (#28). Done when
  item 4 reads `met` with `power_connectivity` checked.
- **STA at the three ratified corners at 100 MHz** (#29). Done when item 5
  reads `met`, citing the STA reports and the functional envelopes already in
  `evidence/`.
- **Power delivery** (#34). Needs #28 as well as #26. Done when item 11 reads
  `met`.

## Later

- **Post-layout simulation** (#31), then **the characterization report** (#32,
  which needs #29 and #31). Question first: does the SDF-annotated mesh suite
  run in Icarus in a practical time? The zero-delay gate-level sweep already
  takes about 22 min for DEPTH 4 alone (`verification/README.md`).
- **Stretch targets in the spec** (4 x 4 mesh, 200 MHz, 64-bit links, AXI4-Lite
  endpoint). Not before the 2 x 2 closes at 100 MHz post-route
  ([`CLAUDE.md`](CLAUDE.md)).
- **Shuttle seat and measured silicon**, the last two rungs of the README's
  ladder. Nothing in this repository schedules them.

## Blocked and waiting

- **Items 3, 4, 5, 7, 8 and 11** (#27, #28, #29, #31, #32, #34) are
  `loom:blocked` behind #26, which is itself held open by #46. Closing #26
  unblocks #27, #28, #29 and #31. Power delivery (#34) requires both #26
  and #28. Characterization (#32) requires both #29 and #31.
- No operator decision is outstanding in the tracker. The three blockers of
  the previous revision have cleared: the tile route now runs as one batch
  job (operator ruling 2026-12-20, recorded in `layout/tools.json`), #69
  merged, and #87 removed the second klt pin.

## Not planned

- Wide links, compute or memory at the endpoints, a processor, clock-domain
  crossings and the pad ring (README, Scope).
- Flat place-and-route of the whole mesh (decision 0003 keeps it
  hierarchical). A channel fallback instead of abutment would need a new
  decision under 0003 (#46).
- Relaxing the ratified spec, or hand-editing generated output, to make a
  result pass.
- Measured latency or throughput: simulated until silicon (`measurements/`).
- Any evidence beyond T1 under the tracker (#3 puts T2 and above out of
  scope).

## Open direction questions

1. Once the 2 x 2 mesh reaches T1, does the block stop there, or does it go on
   to the README ladder's "shuttle seat" and "measured silicon" rungs? The
   repository names the rungs and schedules neither.
2. After the 2 x 2 closes at 100 MHz post-route, are any of the spec's stretch
   targets (4 x 4 mesh, 200 MHz, 64-bit links, AXI4-Lite endpoint) to be
   pursued, and which first?
3. The routed tile reports 1 antenna violation after repair
   (`layout/tile/reports/place-and-route.json`). Should the tile be re-routed
   to clear it before the mesh is assembled around it, or is it left for item
   3 (#27) to rule on, given that a tile change means a full mesh re-run?
4. `spec/decisions/README.md` lists decisions 0001 to 0006 as `Proposed` while
   the committed tile is built on them. Are they to be marked decided, and by
   whom?
