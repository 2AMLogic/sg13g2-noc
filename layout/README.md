# layout

- [`pdk.json`](pdk.json) pins the IHP-Open-PDK release; [`tools.json`](tools.json) pins the toolchain.
- [`tile/`](tile/requests/synthesize.json) holds the per-tile synthesis request and report behind decision 0005.
- [`smoke/`](smoke/README.md) is a throwaway toolchain smoke fixture (synth, P&R, DRC, LVS, STA on a placeholder counter). It is not design.
- [`mesh/`](mesh/run.sh) holds the 2 x 2 mesh synthesis request, the committed gate-level netlist and its pre-route timing estimate.
- [`tile/revision.py`](tile/revision.py) binds each routed-tile output to one digest, in Git or in the fleet artifact store: see [Store-held tile outputs](#store-held-tile-outputs-issue-268).

Design layout lands here later. See the repo README for scope.

## Mesh synthesis: regenerated under klt 0.10.9 (issue #227)

[`mesh/run.sh`](mesh/run.sh) is the only writer of the committed netlist ([`mesh/netlist/noc_mesh.v`](mesh/netlist/noc_mesh.v)), its klt envelope ([`mesh/reports/synthesize.json`](mesh/reports/synthesize.json)) and [`mesh/netlist/sources.sha256`](mesh/netlist/sources.sha256), which it writes together; the netlist is never hand-edited. It was re-run on 2026-12-21 because `mesh/run.sh --check` exited 3 under the klt 0.10.9 pin (issue #228) against the netlist klt `0.8.1.dev413+g9165bae2fc5e` had synthesized: on the same RTL and the same pinned yosys the two klt versions emit different tie cells, and the hash-only [`mesh/check.sh`](mesh/check.sh) passes either way. Run record: crew-1 dispatch worker, klt 0.10.9 (klayout wheel 0.30.14), Yosys `0.67+post` (git sha1 `b8e7da6f40ae8f552c116bf6c359b07c6533e159`, Release, GNU /usr/bin/c++ 13.3.0), PDK stamp `fetched:0.3.0`; `mesh/run.sh` took 49.9 s wall clock at a starting load of 11.52 (one-minute host load average on `/proc/loadavg` sampled immediately before the command), then `mesh/run.sh --check` 60.0 s at a starting load of 8.80 and exit 0, and `mesh/check.sh` exit 0. `sources.sha256` came out byte-identical: no RTL changed.

| | [`synthesize-klt0.8.1.dev413.json`](mesh/reports/synthesize-klt0.8.1.dev413.json) | [`synthesize.json`](mesh/reports/synthesize.json) |
|---|---|---|
| klt | `0.8.1.dev413+g9165bae2fc5e` | `0.10.9` |
| Netlist sha256 | `ad4187963c...1e9a30d6` | `7ed4c6b1...8e95519` |
| Instances | 98,999 | 96,848 |
| `sg13g2_tiehi` / `sg13g2_tielo` | 18,260 / 2,151 | 17,968 / 292 |
| the other 27 cell types | 78,588 | 78,588, identical per type |
| Flip-flops (`sg13g2_dfrbpq_1`) | 17,964 | 17,964 |
| Cell area | 1,668,711.0888 um2 | 1,653,099.9912 um2 |
| of which sequential | 880,034.8032 um2 | 880,034.8032 um2 |
| Leakage | 18,555.3266276 nW | 18,430.8318944 nW |
| Abc critical path estimate | 3,279.95 ps | 3,279.95 ps |

**The whole difference is 2,151 tie cells that nothing read.** The netlist is hierarchical (`noc_mesh` instantiates four `noc_tile`; each tile a `noc_tchk`, a `noc_tgen` and a `noc_router`), so the reports' counts are the instance statements in the text multiplied out, everything inside a tile by four. Textually there are 4,568 `sg13g2_tiehi` and 888 `sg13g2_tielo` in the dev413 netlist and 4,495 and 292 in the 0.10.9 one. Per module the tie cells split into those a cell or a tile input reads, the same in both, and those whose net nothing reads, which only the dev413 netlist has:

| module | cells, dev413 -> 0.10.9 | tie cells something reads | tie cells nothing reads, dev413 -> 0.10.9 |
|---|---|---|---|
| `noc_tchk` | 2,695 -> 2,627 | 453 `sg13g2_tiehi` on flip-flop `RESET_B` | 68 `sg13g2_tielo` -> 0 |
| `noc_tgen` | 16,258 -> 16,120 | 2,963 `sg13g2_tiehi` on flip-flop `RESET_B` | 25 `sg13g2_tiehi`, 113 `sg13g2_tielo` -> 0 |
| `noc_router` | 5,386 -> 5,098 | 935 `sg13g2_tiehi` on flip-flop `RESET_B` | 48 `sg13g2_tiehi`, 240 `sg13g2_tielo` -> 0 |
| `noc_tile` | 293 -> 293 | 140 `sg13g2_tiehi` on flip-flop `RESET_B` | 0 |
| `noc_mesh` | 471 -> 296 | 4 `sg13g2_tiehi`, 292 `sg13g2_tielo` on tile inputs | 175 `sg13g2_tielo` -> 0 |

The three submodules lose 494 tie cells per tile (73 `sg13g2_tiehi`, 421 `sg13g2_tielo`), which is 1,976 elaborated, and the top 175: 2,151 in all. Every other cell type has the same count in both reports.

The comparator starts from every module port bit and non-tie cell pin. It follows continuous assignments back to their sources, keeping the source and destination distinct for each bit. It labels nets with each port’s name, direction and position in the module header, and with constant values from literals and tie drivers. After colour refinement, it checks that each matched net has the same labels and each matched cell has the same type and pin connections. This permits wire and instance renumbering, which accounts for much of the 51,000-line textual diff. [Mesh netlist comparator](mesh/compare_netlists.py)

All five modules match, including 2,174 non-tie instances in `noc_tchk`, 13,157 in `noc_tgen`, 4,163 in `noc_router`, 156 in `noc_tile` and the four tile instances in `noc_mesh`. The removed tie cells account for the whole area and leakage change. The Liberty area of both types is 7.2576 um2, so 2,151 removals save 15,611.0976 um2. Using the dev413 report's leakage per cell, 292 x 0.0580661 nW + 1,859 x 0.057848 nW gives 124.4947332 nW.

Renaming the generated wires and cells in the 0.10.9 netlist still passes. Moving one flip-flop's `D` to another net, changing a read tie-high to tie-low, or replacing an inverter with a buffer each fails the affected module. Run `python3 -I layout/mesh/selftest_compare_netlists.py` to check escaped pin connections, positional port order, assignment direction, tie-driven outputs, literal inputs and elaborated counts when a tile instance is removed.

The dev413 envelope stays as append-only evidence at [`mesh/reports/synthesize-klt0.8.1.dev413.json`](mesh/reports/synthesize-klt0.8.1.dev413.json), byte for byte the file that was `synthesize.json` before (sha256 `f1ff0ea2...62df96`); no check reads it. The item-1 attestation, the block manifest's item-1 hash and the verdict were regenerated from the new netlist in that order, and the pre-route estimate was re-run on it (next section).

## Mesh pre-route timing estimate (issue #96)

[`mesh/run.sh --sta`](mesh/run.sh) times the committed mesh netlist with `klt sta`'s DEF-free `verilog` mode ([request](mesh/requests/sta-preroute.json), [report](mesh/reports/sta-preroute.json)) at the three ratified signoff corners, 10.0 ns on `clk`. It refuses to start unless [`mesh/check.sh`](mesh/check.sh) passes, and it asserts that the envelope's `provenance.input.content_hash` equals the `netlist_sha256` in [`mesh/reports/synthesize.json`](mesh/reports/synthesize.json), so a committed report always describes the committed 96,848-instance netlist (`7ed4c6b1...8e95519`).

The regeneration test, [`mesh/run.sh --check`](mesh/run.sh), is host-independent too (issue #167): it re-synthesizes and compares the netlist's body with yosys's `/* Generated by Yosys ... */` build banner on line 1 removed (`netlist_body_sha256` in [`lib.sh`](lib.sh)), because that line names the compiler of the host that built yosys and differs between hosts on the pinned git sha1. The committed netlist keeps its banner; `check.sh` still hashes the whole file against `synthesize.json`.

**Run record (issue #120, on the dev413 netlist under klt 0.9.1).** One live run of `mesh/run.sh --check`, 2026-12-04 04:47:46 to 04:48:35 UTC on the crew-3 dispatch worker (16 CPUs, GNU-built yosys on the pinned sha1): klt version 0.9.1 from [`tools.json`](tools.json) (klayout wheel 0.30.14); starting load 31.76, the one-minute host load average on `/proc/loadavg` sampled immediately before the command started; elapsed wall time 49.63 s for the whole command, of which yosys's own script took 43.67 s and peaked at 2,664 MB by its own report; exit status 0. The fresh netlist was byte-identical to the committed one, banner included (`ad4187963c...1e9a30d6`, body `9306375335...506b3a`), because this host's yosys carries the same GNU banner as the committed netlist. Nothing tracked was written. (That netlist is no longer the committed one; the `--check` record for the 0.10.9 netlist is in the synthesis section above.)

**Slack on the committed 0.10.9 netlist** ([`sta-preroute.json`](mesh/reports/sta-preroute.json), klt 0.10.9, 2026-12-21, netlist `7ed4c6b1...8e95519`):

| corner | worst setup slack | worst hold slack | fmax | setup / hold violations |
|---|---|---|---|---|
| `slow_1p08V_125C` | +3.895 ns | +0.289 ns | 163.8 MHz | 0 / 0 |
| `typ_1p20V_25C` | +6.127 ns | +0.184 ns | 258.2 MHz | 0 / 0 |
| `fast_1p32V_m40C` | +7.425 ns | +0.123 ns | 388.4 MHz | 0 / 0 |

Total negative slack is 0 at every corner, and every corner reports `timing_status: "constrained"`.

The dev413 netlist's estimate, kept as [`sta-preroute-klt0.9.1.json`](mesh/reports/sta-preroute-klt0.9.1.json) (klt 0.9.1, netlist `ad4187963c...1e9a30d6`), holds the same slacks, violation counts and fmax values to the last digit, as the isomorphic non-tie logic predicts; in its path reports only the instance names differ, with the renumbering (`u_tile0/u_router/_7907_/Q` to `u_tile0/u_tchk/_4411_/D` on the slow corner became `u_tile0/u_router/_7619_/Q` to `u_tile0/u_tchk/_4343_/D`).

**This is an estimate, not signoff.** The report labels itself `geometry_source: "netlist_estimate"`: `klt sta`'s `verilog` mode links the gate-level netlist against liberty and times it on the clock constraint alone. It never places, routes or runs CTS, so there are no routing parasitics (`spef_path` is `null`, `power_basis.parasitics` reads `estimate_only`, and the `electrical_checks` block, `null` in the klt 0.9.1 envelope, now reports `parasitics_source: "none"` with 0 nets under its max-capacitance and max-transition checks, so nothing was measured there; no SPEF is read) and the clock is ideal (`clock_mode: "ideal"`, `clock_skew_ns` 0). Wire load is OpenSTA's own ideal estimate; `wire_load_model` and `wire_load_mode` are deliberately unset and echo as `null`, because inventing a wire-load model would make the estimate look better founded than it is. This is **not** item-5 evidence — item 5 is post-route multi-corner STA over routed geometry (issue #29) — and it is not cited in `manifests/sg13g2-noc.json`.

**The number this run exists to produce is the slow-corner setup margin: +3.90 ns at the 10 ns target.** Interconnect delay that a netlist-level estimate cannot see will eat into it, so positive pre-route margin is a necessary and not a sufficient condition for 100 MHz; what it does establish is that the slow corner does not start from a deficit.

**The hold column is not predictive, and is reported only for completeness.** With an ideal clock there is no clock tree and no skew, and real hold violations are both *created* by clock skew and *fixed* during CTS and routing. A pre-route hold number therefore says nothing about the routed design.

**What the constraint set covers.** `constraint_completeness.status` is `"incomplete"` at every corner: 660 endpoints are unconstrained, all of them primary output ports carrying no output-delay constraint, while `unclocked_registers` is 0 — so every register-to-register path is timed. The worst setup path is inside a single tile at all three corners (`u_tile0/u_router/.../Q` to `u_tile0/u_tchk/.../D`), not across a link.

The run is cheap: 75.5 s wall clock for the whole of `mesh/run.sh --sta` on the committed 0.10.9 netlist, one corner at a time on one core, with klt 0.10.9, OpenROAD 26Q3-1510-g6cb3f2b704 and PDK stamp `fetched:0.3.0` (82.5 s for a second run on a busier host, which reproduced every number and the whole `provenance` block; the two envelopes differ only in the `engine_log` invocation ids). The klt 0.9.1 runs on the dev413 netlist took about 70 s for all three corners and peaked at 438 MiB of RSS in `openroad`; repeated runs gave identical slacks.

## Tile synthesis: `TCHK_KEY_SRC_ONLY=1` (issue #156)

[`tile/requests/synthesize.json`](tile/requests/synthesize.json) sets `"parameters": {"TCHK_KEY_SRC_ONLY": 1}`, the value `rtl/noc_mesh.v` passes to all four `noc_tile` instances (issue #40), so the standalone tile synthesizes to the same checker the mesh uses: `noc_tchk` keyed on `src` only (16 x 16 = 256 bits of `exp_seq`) instead of the RTL default's `{src, dst}` table (256 x 16 = 4,096 bits). Only the many-to-one loopback bench needs the full table, and it instantiates `noc_tchk` directly ([`verification/endpoints/loopback.v`](../verification/endpoints/loopback.v)). `KEY_SRC_ONLY=1` is valid only while `cfg_check_dst` is 1, which is the mesh configuration. No RTL changed.

The report the tile netlist gate is anchored to is [`tile/reports/synthesize-klt0.10.9-src-only.json`](tile/reports/synthesize-klt0.10.9-src-only.json) (klt 0.10.9, about 30 s, netlist sha256 `9fa4ba9f...24c6dff`). The earlier reports stay as append-only evidence and are not edited: [`tile/reports/synthesize-klt0.9.1-src-only.json`](tile/reports/synthesize-klt0.9.1-src-only.json) (klt 0.9.1, netlist sha256 `1d403e58...27450300`; the gate's baseline until the pin moved to 0.10.9 for the batch route, and the report decision 0007's figures were taken from), [`tile/reports/synthesize.json`](tile/reports/synthesize.json) (klt `0.8.1.dev413`) and [`tile/reports/synthesize-klt0.9.1.json`](tile/reports/synthesize-klt0.9.1.json), the last two synthesized with `parameters: {}`, i.e. the RTL default `TCHK_KEY_SRC_ONLY = 0`.

| | `synthesize-klt0.9.1.json` (`{}`) | `synthesize-klt0.9.1-src-only.json` (`TCHK_KEY_SRC_ONLY=1`) | `synthesize-klt0.10.9-src-only.json` (`TCHK_KEY_SRC_ONLY=1`) | per tile in [`mesh/reports/synthesize.json`](mesh/reports/synthesize.json) |
|---|---|---|---|---|
| `noc_tchk` elaborated memory bits | 4,096 | 256 | 256 | 256 |
| Flip-flops (`sg13g2_dfrbpq_1`) | 8,331 | 4,491 | 4,491 | 4,491 (17,964 / 4) |
| Instances | 43,709 | 24,757 | 24,263 | 24,138 ((96,848 - 296) / 4) |
| Cell area | 754,725.4218 um2 | 416,760.0066 um2 | 413,174.7522 um2 | 412,737.94 um2 |
| of which sequential | 408,125.6928 um2 | 220,008.7008 um2 | 220,008.7008 um2 | 220,008.70 um2 (880,034.80 / 4) |
| Leakage | 8,372.85 nW | 4,637.20 nW | 4,608.60 nW | 4,603.43 nW |
| Abc critical path estimate | 3,865.98 ps, in `noc_tchk` | 3,026.52 ps, in `noc_router` | 3,026.52 ps, in `noc_router` | 3,279.95 ps |

The per-tile column is the 0.10.9 mesh report divided by four with the 296 cells of the `noc_mesh` top taken out first; they are all tie cells (4 `sg13g2_tiehi`, 292 `sg13g2_tielo`: 2,148.25 um2, 17.12 nW). Read from the dev413 report before the mesh was regenerated (first section), the same rows gave 24,632 instances ((98,999 - 471) / 4), 416,323 um2 and 4,638.83 nW (18,555.33 / 4, top included).

The 0.9.1 and 0.10.9 `TCHK_KEY_SRC_ONLY=1` columns are the same RTL through the same pinned yosys; the only difference in `instance_counts_by_type` is the constant-tie cells (`sg13g2_tiehi` 4,564 to 4,491, `sg13g2_tielo` 421 to 0), so flip-flops, sequential area and the critical-path estimate are unchanged. Against decision 0007's 840 um outline that is 58.56 % by synthesized area (0007 states 59.06 % from the 0.9.1 report) and 60.04 % of the rowed core. The two reports' `provenance.input.content_hash` values differ on the same sources because klt changed the digest scheme between them (digests sorted by source path through 0.10.0, by digest from #9036); `tile/selftest.sh` reproduces both from the committed sources.

That removes 3,840 flip-flops, 18,952 cells (43.4 %) and 337,965 um2 of cell area (44.8 %) from what tile place-and-route has to place, clock and route. Flop count and sequential area match the mesh per tile exactly, and the checker is the same elaboration (`$paramod$4ee556fd...noc_tchk`); the standalone tile carries 125 more cells and 437 um2 (0.1 %) because its `my_x`/`my_y` are input ports where the mesh ties them to constants. The critical-path estimate moved out of the checker (the 256-way `exp_seq` read mux; `noc_tchk` drops to 2,901.68 ps) into the router. A routed tile built this way matches the four `noc_tile` instances in `rtl/noc_mesh.v` and `mesh/netlist/noc_mesh.v`, which a `TCHK_KEY_SRC_ONLY=0` macro would not.

`klt synthesize --check` on either `TCHK_KEY_SRC_ONLY=1` report exits 0 under its own pin (`parameters` is one of the fields it compares; the two `{}` reports report `drifted` against this request), a second synthesis reproduced the netlist hash, and `mesh/check.sh` is unaffected. The mesh netlist and the item-1 attestation were regenerated under 0.10.9 on 2026-12-21 (issue #227, first section) and show the same tie-cell shift per tile as the standalone tile: 73 `sg13g2_tiehi` and 421 `sg13g2_tielo` gone from the three submodules.

## Tile place-and-route (issue #45): routed on the fleet

[`tile/run.sh`](tile/run.sh) places and routes one `noc_tile` (request generated by [`tile/gen_request.py`](tile/gen_request.py): 840 um x 840 um outline per decision 0007, 4 um core margin, `power.preset: sg13g2`, `target_stage: route`, `threads: 2`) and abstracts it with `klt lef-abstract --obs-mode detailed` ([`tile/gen_socket.py`](tile/gen_socket.py) writes the socket descriptor from the response; decision 0006, item 4).

**How it runs.** The route is one job on the batch backend (operator ruling 2026-12-20, option a): `klt place-and-route --backend batch` on a single-unit request runs the whole flow as one fleet job and copies its stage outputs back, so the route no longer dies with the session that started it. The two earlier in-session attempts were stopped at about 2 h by the session cap (klayout-tools#4436: `--resume` cannot re-enter `route`). `run.sh --submit` records the live job in `tile/.klt/batch/par-submit.json`. It keeps klt’s submit-time deck hash along with the full and banner-independent hashes of the uploaded netlist. Copy this file to the same relative path to collect on another host. `run.sh --attach` checks the current synthesized body against the submitted body and the returned job ID and full netlist hash against the manifest before installing the artifacts. A bare `run.sh` submits and collects. An uncollected submission blocks another launch unless explicitly replaced with `--fresh` (which leaves the fleet job running). After collection the driver archives the receipt at [`tile/reports/par-submit.json`](tile/reports/par-submit.json). The receipt committed for the December 21 run is its original submission summary. `--local` is the in-session route (`--resume` applies only there). The batch backend uploads the request directory minus `.klt/`, so the request names the netlist at `requests/netlist/noc_tile_synth.v`, where `run.sh` copies the gate-verified netlist. OpenROAD runs with two threads because the fleet's heavy profile powers a job off after 7200 s. Only `--pdk`, never `$PDK`, reaches the fleet runner, which resolves its own PDK copy; klt fails the job if the runner's liberty deck is not the submitter's.

**Result** ([`tile/reports/place-and-route.json`](tile/reports/place-and-route.json); job `klt-par-cc6ec3753857`, launched 2026-12-21T04:20:41Z, Spot `m6i.4xlarge`, 16 vCPU, 1812 s): `status: ok`, `stage_reached: route`, **`route_drc_violation_count: 0`**, 25,203 signal nets with 0 unrouted and 0 partially routed, `setup_violation_count`/`hold_violation_count` 0/0, worst setup slack +1.97 ns and worst hold slack +0.09 ns at the 10 ns clock (`fmax_mhz` 198.5, clock skew 0.11 ns), wirelength 1,008,312 um, `antenna_violation_count: 1` after repair. Die 705,600 um2, core 688,216 um2 (0007's 219 x 1732 sites). Utilization against the rowed core by stage: 60.04 % at floorplan, 60.83 % after placement, 66.17 % after CTS, 66.19 % after route; by synthesized area the netlist is 58.56 % of the outline. The runner was klt `0.10.0` (the fleet image's; submitted by 0.10.9, `runner_compatibility: match`) on OpenROAD `26Q4-1310-g98c6045c72`, not the worker's pinned `26Q3-1510-g6cb3f2b704`; its liberty deck hash equals this host's (`sha256:7677a891...`), and the netlist it placed hashes to the committed `TCHK_KEY_SRC_ONLY=1` netlist (`sha256:9fa4ba9f...`). The response carries no GDS digest: the committed GDS is pinned by [`tile/reports/lef-abstract.json`](tile/reports/lef-abstract.json) (`provenance.input.content_hash`, role `layout`) and by `out/SHA256SUMS`. `klt place-and-route --check` on the committed response exits 0.

**Artifacts** ([`tile/out/`](tile/)): `noc_tile.gds` (29,957,298 bytes, sha256 `cb91e642...c513d4`) and `noc_tile.lef` (58,777,840 bytes, sha256 `7c09c465...946dcf1`): `MACRO noc_tile`, `CLASS BLOCK`, `SIZE 840 BY 840`, no `SYMMETRY` statement, 494 pins (280 link, 212 cfg/status and node-id, `VDD`/`VSS` on TopMetal2 as POWER/GROUND) and 284,937 obstruction shapes over Metal1 to TopMetal2 (100,010 rectangles, 184,927 polygons; 160,189 of them on Metal1). The LEF is large because `detailed` keeps the tile's own routing as obstructions, which is what leaves the free tracks a crossing net needs (0006); 2,448 obstruction lines repeat a line already emitted on the same layer, and some pins repeat a rectangle, as `klt lef-abstract` writes them. Two `--attach` runs of the same job produced byte-identical GDS and LEF.

**Link pins abut.** Pins are placed as interleaved out/in pairs so that the sender's pin on edge d and the receiver's pin on edge (d+2)%4 share a coordinate; [`tile/check_abut.py`](tile/check_abut.py) checks it. On the routed tile's response: **280 pairs checked, 0 problems**. (Before this run, on the CTS DEF of the 1120 um attempt: [`tile/reports/partial-run/abut-check-cts-def.txt`](tile/reports/partial-run/abut-check-cts-def.txt).) This holds for translation placement only, which is what the mesh needs: mirrored placement (R0, MY, MX, R180, decision 0004) puts the same edge of two copies against each other, where an out pin would meet an out pin. Decision [0006](../spec/decisions/0006-tile-orientation-pin-exit.md) settles it — all four tiles at R0, and the cfg/status band stays on the west edge, so for the two x=1 tiles it is an interior edge and exits by top-level routing over the macro (the feedthrough fallback of decision 0004).

The earlier 1120 um attempt's stage metrics stay in [`tile/reports/partial-run/`](tile/reports/partial-run/) (klt 0.8.1.dev442, one core, the 43,709-instance netlist): utilization 61.3 % at floorplan and 67.5 % after CTS, setup slack +3.0 ns after CTS. They are not evidence for 840 um.

Re-run with `layout/tile/run.sh`; the netlist is checked against the `TCHK_KEY_SRC_ONLY=1` synthesis above in two parts (issue #161): the fresh envelope's sources, parameters and defines must match `tile/reports/synthesize-klt0.10.9-src-only.json`, and the netlist's body, hashed with yosys's `/* Generated by Yosys ... */` build banner on line 1 removed, must match [`tile/reports/netlist-body.sha256`](tile/reports/netlist-body.sha256). The envelope's `netlist_sha256` is a whole-file hash, and line 1 names the compiler of the host that built yosys, so it differs between hosts on the same pinned git sha1 (the crew-1 GNU build gives `1d403e58...`, the crew-8 Clang build `a12a6b88...`, the other 148,488 lines byte-identical); it stays as evidence and no longer gates the run. [`tile/selftest.sh`](tile/selftest.sh) holds the gate's negative controls. (The earlier klt 0.9.1 report, `tile/reports/synthesize-klt0.9.1.json`, has instance count 43,709, area 754,725.4218 um2 and leakage 8,372.85 nW matching `tile/reports/synthesize.json` from klt `0.8.1.dev413`; both stay as evidence, only the netlist hash differs.) `route` is one OpenROAD process and `--resume` cannot resume inside it, which is why the route is a fleet job rather than an in-session run. klt is pinned to the PyPI release 0.10.9 in `layout/tools.json` and resolved with `uvx`; there is no fallback to the `klt` on `PATH`.

**The tile outline was oversized; decision [0007](../spec/decisions/0007-tile-outline-shrink.md) shrinks it to 840 um.** Decision 0005 derived the 1120 um x 1120 um outline from the pre-#40 synthesis at 743,441 um2 and a 60 % target (59.3 % resulting); at 416,760 um2 the same outline is 33.2 % by synthesized area. By operator ruling (2026-12-01), 0007 shrinks the outline to 840 um x 840 um — 59.06 % by synthesized area, 840 = 2000 x 0.42 = 1750 x 0.48 um, on both track pitches — before the next `route` attempt, because the outline is baked into the routed GDS and changing it afterwards is a full re-run. Everything that depended on 1120 um moved with it: the pin ranges in `gen_request.py` (`--die` 840, `--band-hi` 820; the 212-pin cfg/status band needs 212 x 0.84 = 178.08 um and its range is now `[200, 820]`, still past the link range and 20 um below the top edge as before), the regenerated `place-and-route.json`, the 0003 abutment figures and the 0006 feedthrough budget (212 / 4000 = 5.3 % demand over the Metal3/Metal5 tracks of an 840 um edge, a static estimate). The rowed core at 840 um is 219 rows x 1732 sites, so OpenROAD's floorplan utilization was predicted to read about 60.6 %; the 840 um run read 60.04 %, the 0.10.9 netlist being 3,585 um2 smaller than the 0.9.1 one this record's figures come from. A route that fails on congestion at this outline comes back with its measurement for a ruling; the outline is not widened without one.

## Tile DRC and antenna read (issue #245)

[`tile/drc.sh`](tile/drc.sh) checks `out/noc_tile.gds` against `out/SHA256SUMS` and runs `klt drc --deck sg13g2` on it at the pinned klt, on this host. This is the tile alone: the mesh, and T1 item 3, are issue #27, and the manifest does not cite this report.

**Result** ([`tile/reports/drc.json`](tile/reports/drc.json); 2026-12-25, klt 0.10.9, klayout 0.30.14, PDK stamp `fetched:0.3.0`): `status: clean`, 0 violations, 60 rules checked against geometry. Deck `sha256:bcfa8067...01d208`; input `sha256:cb91e642...c513d4`, the `SHA256SUMS` value. Run time 4627 s wall clock, one single-threaded process on a shared 8 vCPU worker that was also running other work. A few rules dominate it (`metal1.space.1` alone took about 35 min).

"Clean" covers only what this curated deck checks. The three coverage fields, from the report:

- `coverage.layers_in_stream_without_rules`: `8/2`, `8/25`, `10/2`, `10/25`, `30/2`, `30/25`, `99/31`, `134/2`, `134/25`, `189/4`.
- `coverage.rules_skipped`: `metal5.enclosing.mim.1`, `mim.enclosing.topvia1.1`, `nwell.enclosing.nactiv.1`, `nwell.enclosing.nactiv.dig.1`, `nwell.enclosing.nactiv.hv.1`, `nwell.space.nactiv.1`, `nwell.space.nactiv.dig.1`, `nwell.space.nactiv.hv.1`.
- `coverage.deck_scope`: `Act`, `Cnt`, `Cont upper-landing containment (curated)`, `Gat`, `M1`, `M2`, `M3`, `M4`, `M5`, `MIM`, `NW`, `Offgrid`, `TM1`, `TM2`, `TV1`, `TV2`, `V1`, `V2`, `V3`, `V4`, `Via1 upper-landing containment (curated)`, `Via2 upper-landing containment (curated)`, `Via3 upper-landing containment (curated)`, `Via4 upper-landing containment (curated)`, `pSD`.

A group in `deck_scope` is not a complete group. The report's `coverage.unchecked_rules` (`Cnt.g1`, `Cnt.g2`, `NW.b1`, `pSD.c`, `pSD.c1`, `pSD.d`, `pSD.d1`) and `coverage.unmodeled_rules` name what was not run; the latter includes every antenna rule (`Ant.*`), latch-up (`LU.*`), fill and slit rules.

**Negative control** ([`tile/reports/drc-negative-control.json`](tile/reports/drc-negative-control.json), `tile/drc.sh --negative-control`): a scratch copy of the GDS with two TopMetal1 squares drawn 0.5 um apart ([`tile/drc_inject.py`](tile/drc_inject.py)). The hash gate refuses the copy (exit 2); the same `klt drc` call on it then exits 3 with `rule_counts: {"topmetal1.space.1": 1}`, in 9 s. It is restricted to that one rule with `--rules`, so it shows that this path reads the tile and fails on a drawn violation, not that each of the other rules does.

**Batch does not work at this pin.** `tile/drc.sh --batch` asserts the pinned deck hash on the fleet runner. The one job whose result was collected (`klt-drc-1f7072cb7fb5`, 2028 s) failed because the runner's `sg13g2` deck is `sha256:9ba87a3f...22e3d1`, so it produced no report ([klayout-tools#11120](https://github.com/2AMLogic/klayout-tools/issues/11120)).

### The router's one antenna violation

| net | pin | layer | cumulative area ratio | limit |
|---|---|---|---|---|
| `u_router/_0350_` | `u_router/_8101_/D` (`sg13g2_dfrbpq_1`) | Metal3 | 858.44 | 200.00 |

The full per-layer block for that net is [`tile/reports/antenna-violation.txt`](tile/reports/antenna-violation.txt), and [`tile/antenna_router.sh`](tile/antenna_router.sh) reproduces it.

**How it was obtained** (2026-12-25). The route job's own log holds only the counts (1 net, 1 pin), because `klt place-and-route` runs `check_antennas` without `-verbose` ([klayout-tools#11119](https://github.com/2AMLogic/klayout-tools/issues/11119)). The outputs of job `klt-par-cc6ec3753857` were still retained, so they were re-collected with `klt place-and-route --attach` (no new route), and `check_antennas -verbose` was run on the job's routed DEF with the PDK's `sg13g2_tech.lef` and `sg13g2_stdcell.lef`. The GDS collected with that DEF has the committed sha256. The local run used the pinned OpenROAD `26Q3-1510-g6cb3f2b704`, not the fleet's `26Q4-1310-g98c6045c72` (the pinned one cannot read the job's `.odb`); it counts the same 1 net and 1 pin violation as the job's log. The script depends on the fleet still retaining the job; the committed report does not.

`klt erc` was also run ([`tile/antenna.sh`](tile/antenna.sh), spec [`tile/requests/erc-antenna.json`](tile/requests/erc-antenna.json), result [`tile/reports/erc-antenna-summary.json`](tile/reports/erc-antenna-summary.json)). It is a different check from the router's: it reports 171 of 79,167 gate nets over the IHP without-diode limit (`Ant_b`, 200), first exceeding it on Metal2 (49), Metal3 (89), Metal4 (20) or Metal5 (13); 15 of them carry a port label. It models no protection diode or driver diffusion, so these findings are not 171 violations of the PDK rules, and none is matched to the router's violation here.

For [`ROADMAP.md`](../ROADMAP.md) open question 3: the router counts one violation after repair, on the net above. Nothing has been re-routed or changed.

## Tile gate-level LVS (issue #246)

[`tile/lvs.sh`](tile/lvs.sh) runs `klt extract` (`--abstract-cells "sg13g2_*" --def-net-names`) on the committed `tile/out/noc_tile.gds`, then `klt lvs` ([`tile/requests/lvs.json`](tile/requests/lvs.json), `reference.form: gate-level-verilog`) against the as-built netlist `tile/out/noc_tile.v`. It exits 0 only if `status` and `power_connectivity.status` are both `match`, 1 if either is not, and 2 if the run could not be made.

**Where the netlist comes from.** It is the `verilog_path` file of the route that produced the committed GDS: job `klt-par-cc6ec3753857`, runner klt `0.10.0`, OpenROAD `26Q4-1310-g98c6045c72` (submitted by klt 0.10.9). The job's outputs were still retained on 2026-12-25 and were collected with `klt place-and-route --attach` under klt 0.10.9, using [`tile/reports/par-submit.json`](tile/reports/par-submit.json) as the manifest; no new route was run. The collected GDS has the committed sha256 (`cb91e642...c513d4`), and the response names the committed input netlist (`sha256:9fa4ba9f...`). `tile/run.sh --attach` could not be used for this, because that receipt predates the two digests it requires. From now on `tile/run.sh` installs `noc_tile.v` with the GDS and LEF and pins all three in `out/SHA256SUMS`. After a new route the committed LVS reports are stale and `tile/selftest.sh` fails until `tile/lvs.sh` is run again.

**Result** ([`tile/reports/lvs.json`](tile/reports/lvs.json), klt 0.10.9, klayout 0.30.14): `status: match`, `power_connectivity.status: match` over 93,973 instances (`VDD`, `VSS`), `error_count: 0`. Standard cells are compared as black boxes, so nothing inside a cell is checked (`body_verification: unchecked`), and `power_connectivity` checks each instance's supply pins, not rail continuity or IR drop.

**Warnings.** `lvs.json` has an empty `warnings` list and 142 entries of severity `warning` in `mismatches`:

| count | category | meaning |
|---|---|---|
| 1 | `topology.power_only_pruned` | `sg13g2_fill_1` and `sg13g2_fill_2` have only supply pins and were removed from the layout side before comparing |
| 140 | `topology.reference_port_alias_joined` | output ports the netlist drives with `assign <port> = <net>;` were joined to that net |
| 1 | `topology.top_level_pins_anchored` | 352 top-level pins present on both sides were matched by name |

`pin_set_difference` also lists 25,473 layout-only pins: with `--def-net-names` the extracted netlist declares named nets as pins, which the reference does not. [`tile/reports/extract.json`](tile/reports/extract.json) carries four warnings:

- 695 hierarchical net names containing `.` were renamed with `_`.
- 79,238 Metal1 (8/0) clusters join no extracted net. They were not examined individually.
- The deck's `hv` MOS flavour marker layer (44/0) has no shapes.
- 55 shapes on layers 134/2 and 189/4 are outside the deck's connectivity graph.

**Negative control.** In a scratch copy of the netlist the nets on pins `A0` and `S` of the mux `\u_router/_4322_` were swapped. `tile/lvs.sh --reference <copy> --reuse-extract` exited 1 with `status: mismatch`, one error (that instance could not be matched). The hermetic verdict cases are in [`tile/selftest_driver.py`](tile/selftest_driver.py).

**Cost** ([`tile/reports/lvs-run.json`](tile/reports/lvs-run.json)): extract 578 s wall and 1.18 GB peak RSS, LVS 28 s and 0.35 GB, on a shared 16-CPU worker with a one-minute load of 22 at the end. An earlier run the same day took 552 s and 47 s. Extraction dominates; the mesh has four copies of this tile, so expect several times this.

The committed reports leave out the bulk lists: `net_correspondence` from `lvs.json`, `nets` and `dead_metal` from `extract.json` (each replaced by an `_omitted` count). The full envelopes and the extracted netlist (about 10 MB) stay under `tile/.klt/lvs/`; `extract.json` records that netlist's sha256 and `lvs.json` names the same one.

## Store-held tile outputs (issue #268)

From 2027-01-01 the fleet requires a generated file over 5 MB **as produced** to go to the fleet artifact store instead of Git; compressing it, splitting it or Git LFS does not get it under the limit. Read 5 MB as 5,000,000 bytes: the limit may only be lowered, and that is the lower of the two readings. Of the tile outputs, `noc_tile.gds` (29,957,298 bytes) and `noc_tile.lef` (58,777,840 bytes) are over it and `noc_tile.v` (3,595,311 bytes) is not.

**Nothing has been stored or moved.** The three outputs of the December 21 route stay tracked, all three are pinned by `tile/out/SHA256SUMS`, and every check reads them as before. No `tile/out/REVISION` and no `tile/revisions/` exist yet. This section is what the next route over the limit lands in: the checks already accept a tile whose GDS and LEF are in the store, whether the tracked paths are then empty or still hold the older files.

### One binding per output

[`tile/revision.py`](tile/revision.py) says which bytes are the tile. Each of `noc_tile.gds`, `noc_tile.lef` and `noc_tile.v` is bound to one sha256 in exactly one place:

| | bound by | the checks read |
|---|---|---|
| Git output | its row in `tile/out/SHA256SUMS` | the tracked file, which must hash to the row |
| store-held output | the entry of the selected manifest whose `name` is the output's repository path (`layout/tile/out/noc_tile.gds`) | offline: the entry's digest, and no file. With the store: bytes fetched by `klt artifact get`. Never the file under `tile/out/`, which if present is an older revision |

The selected revision is the one line of `tile/out/REVISION`, naming a directory `tile/revisions/<id>/`. A revision gets a new directory and earlier ones are kept. It holds:

- `manifest.json`, the `klt artifact` manifest as `klt artifact put --manifest` writes it, with `name`, `sha256` and `media_type` on every entry;
- `summary.json` (`revision.py summary`): the design revision, `tools.json` and `pdk.json` as they were, the producing command, the checks run, and each output's digest and where it is held;
- `noc_tile.pins.lef`, if the LEF is store-held: the LEF up to its obstructions, which is every `PIN` block (106 kB for the current LEF). The hermetic driver and pin tests read it in place of a LEF they cannot open.

`revision.py` refuses the record (exit 2) rather than guess: an output bound by both `SHA256SUMS` and the manifest, by two rows or two entries, or by neither; an entry for an output under any other name (a bare `noc_tile.gds`, a `..` path, an absolute path); a digest that is not 64 lowercase hex digits or that the entry's `uri` does not end in; an entry without `media_type`; a `REVISION` naming no record; a summary that is absent, lacks a required field or disagrees with the bindings; a PIN cut that is absent, altered, or recorded for another LEF digest. Whether a consistently recorded cut really is the stored LEF's is not an offline question; `tile/pins.sh` answers it from the stored bytes.

### Four questions, four commands

| question | command | needs | does not show |
|---|---|---|---|
| Do the committed records agree? Git outputs hash to their rows; `reports/lef-abstract.json` and `reports/extract.json` are of the bound GDS; `reports/lvs.json` compares that extraction with the bound `noc_tile.v` | `python3 -I layout/tile/revision.py check`, run by [`tile/selftest.sh`](tile/selftest.sh) and so by CI | nothing: no klt, no store | that the store holds anything |
| Is a regenerated layout the committed one? | `python3 -I layout/tile/revision.py regen DIR [REF]` | git | custody |
| Does the store hold the bytes the manifest names (**custody**)? | [`layout/tile/custody.sh`](tile/custody.sh) | the broker (`KLT_ARTIFACT_BROKER`) | |
| Do the checks pass on those bytes? | [`tile/drc.sh`](tile/drc.sh), [`tile/lvs.sh`](tile/lvs.sh), [`tile/antenna.sh`](tile/antenna.sh), [`tile/pins.sh`](tile/pins.sh) | the broker, klt, the PDK | |

**Offline.** `revision.py check` is what hosted CI runs. For a store-held output it compares digests only, so it passes with the file absent and with an older file at the path, and it fails on a report that names another GDS or another netlist. It never reads a store-held output from the checkout. A missing or altered Git output fails as before.

**Regeneration.** `revision.py regen DIR` hashes `DIR/noc_tile.{gds,lef,v}` and compares each with the binding **committed at `REF`** (default `HEAD`): the manifest entry for a store-held output, the `SHA256SUMS` row for a Git output, both read with `git cat-file` and not from the working tree. `tile/run.sh` writes a fresh `SHA256SUMS` beside what it installs, so after a re-run the working tree agrees with itself whatever came out; the commit does not move. Exit 0 if all three match, 1 if any differs or is absent. On today's tree `revision.py regen layout/tile/out` matches all three.

**Custody.** A store-held output counts as committed only when the broker-backed `klt artifact verify MANIFEST` (stat, fetch and re-hash; never `--local`) exits 0 and reports `ok` for that output's exact entry: same name, sha256 and size, in a report for the selected manifest. `custody.sh` runs it and exits 1 on anything else: a refusal, an unreachable or unconfigured broker, another object, missing bytes, a digest mismatch. It exits 4 when nothing is store-held, as today, because nothing was verified. It writes no file. Nothing offline stands in for it: not `revision.py check`, not `klt artifact verify --local`, not the summary, not a layout regenerated to the same digest, not a release download.

**Replay.** Each check opens its inputs through `select_output` in [`tile/selected.sh`](tile/selected.sh). A Git output is the tracked file, hash-gated against its row as before. A store-held output is fetched on every run with `klt artifact get MANIFEST#NAME`, which writes only bytes that verify against the entry, into scratch space, and is hashed again against the binding. If the fetch is refused or fails, or the bytes do not hash to the binding, the check exits 2: it does not fall back to the file under `tile/out/`. `drc.sh` stages a fetched GDS at its manifest name in a scratch git checkout, so the report names `layout/tile/out/noc_tile.gds` as it does for the tracked file and `--batch` has a tracked file to upload; the `--gds` hash gate, the report's input-hash check and the negative control are unchanged. `lvs.sh` still checks every row of `SHA256SUMS`, extracts from the selected GDS, reuses an extraction only if it is of that GDS, and decides on `status` and `power_connectivity.status`; a store-held `noc_tile.v` is fetched and named in a scratch request. `antenna.sh` now also requires the envelope's input hash to be the selected GDS. `pins.sh` fetches a store-held LEF, requires its cut to equal the committed `noc_tile.pins.lef` byte for byte and runs `check_abut.py` on the whole LEF. [`tile/antenna_router.sh`](tile/antenna_router.sh) compares the GDS it re-collects with the binding, not with a checkout file.

### Recording a revision

After `tile/run.sh` has installed a route in `tile/out/`, with `klt` the pinned one (`uvx --from "klayout-tools==$(jq -r .klayout_tools.version layout/tools.json)" klt`) on a host the broker admits:

```
id=2027-02-03-klt-par-0123456789ab          # a new directory per revision
rec=layout/tile/revisions/$id && mkdir -p "$rec"
# 1. every output over the limit as produced, under its repository path
klt artifact put layout/tile/out/noc_tile.gds --name layout/tile/out/noc_tile.gds --media-type application/octet-stream --manifest "$rec/manifest.json"
klt artifact put layout/tile/out/noc_tile.lef --name layout/tile/out/noc_tile.lef --media-type text/plain --manifest "$rec/manifest.json"
# 2. the PIN blocks of a store-held LEF stay in Git
python3 -I layout/tile/revision.py pins layout/tile/out/noc_tile.lef > "$rec/noc_tile.pins.lef"
# 3. SHA256SUMS keeps the Git outputs only; REVISION selects the record
(cd layout/tile/out && sha256sum noc_tile.v > SHA256SUMS)
echo "$id" > layout/tile/out/REVISION
# 4. the summary: design revision, producing command, checks run
python3 -I layout/tile/revision.py summary "<commit routed>, job <id>" "layout/tile/run.sh" layout/tile/lvs.sh layout/tile/drc.sh layout/tile/antenna.sh > "$rec/summary.json"
# 5. the store-held bytes do not enter Git: put the tracked files back, or `git rm` them
git restore layout/tile/out/noc_tile.gds layout/tile/out/noc_tile.lef
# 6. custody, then the checks on the fetched bytes, then the records
layout/tile/custody.sh && layout/tile/lvs.sh && layout/tile/drc.sh && layout/tile/antenna.sh && layout/tile/pins.sh
python3 -I layout/tile/revision.py check
```

Commit `tile/revisions/$id/`, `tile/out/SHA256SUMS`, `tile/out/REVISION` and the regenerated reports together. Step 5 either way leaves the checks passing; the files of the December 21 route already in Git are not rewritten.

### Publication, with the first stored layout

The change that first stores a layout also publishes its GDS, because the store is private and the manifest resolves only for callers the broker admits:

1. Attach the GDS to a GitHub release of this repository, as produced or compressed (`gzip -k`; compression is fine here, it is not a way around the limit).
2. State the **uncompressed** SHA-256 in the release notes and beside the link. It is the manifest entry's `sha256`; check it on the downloaded asset (`gzip -dc noc_tile.gds.gz | sha256sum`).
3. Link the asset from the top-level [`README.md`](../README.md), which today mentions the GDS without a link. That file is in item 10's hygiene inventory, so the same commit regenerates `evidence/item10.json` ([`CLAUDE.md`](../CLAUDE.md)).
4. Render any layout preview from the release asset's bytes, not from a checkout file.

A release download is a copy for readers. It establishes no custody; `custody.sh` does.

### What has been run

[`tile/selftest_driver.py`](tile/selftest_driver.py), part of `tile/selftest.sh` and of `verification/hermetic.sh`, covers all of the above on fixtures, with a stand-in for klt and for the store: tracked outputs missing or altered; store-held GDS and LEF absent and with older copies; each refusal listed above; each stale report hash; regeneration of a Git output and of a store-held output (a match, a one-byte change, and the change with fresh checksums or a fresh manifest written beside it); custody under a refusal, an unreachable broker, another object, missing bytes, a digest mismatch, a `--local` report and an `ok` for some other entry; DRC, its negative control, LVS, antenna ERC and the pin check on fetched bytes with an older GDS left in `tile/out/`; and the same checks stopping, with nothing run, when the fetch fails or yields other bytes.

With the real tools, on 2027-01-01 (crew-12 dispatch worker, klt 0.10.9, klayout 0.30.14, PDK stamp `fetched:0.3.0`), on the tracked tile: `tile/antenna.sh` reproduced the committed `erc-antenna-summary.json` byte for byte; `tile/drc.sh --negative-control` tripped (`klt drc` exit 3, `topmetal1.space.1`, 11 s); `tile/lvs.sh` exited 0 (`status: match`, `power_connectivity.status: match`, 0 errors; extract 508 s, LVS 23 s) and extracted a netlist with the committed sha256 (`e87a2ba8...`), its reports differing from the committed ones only in the PDK `synced` stamp and the timings; `tile/pins.sh` checked 280 pairs with 0 problems on the tracked LEF. None of these reports was re-committed. One `klt drc --rules topmetal1.space.1` on the tracked GDS staged in a scratch git checkout at `layout/tile/out/noc_tile.gds` reported that path with `scope: repo` and the tracked digest, which is the staging `drc.sh` uses for a fetched GDS.

With the real broker, only the failing side could be run, because **no object of this repository is in the store**: on a fixture record whose objects were never uploaded, `custody.sh` exited 1 (`klt artifact verify` exit 3, both entries `missing`), and again exit 1 with the broker unreachable; `antenna.sh` and `drc.sh` exited 2 on the refused `klt artifact get` (HTTP 404) with an older GDS sitting at the checkout path, unread. `custody.sh` exiting 0 and a replay from fetched bytes have been run against the stand-in only, and are first run for real by the change that stores a layout.
