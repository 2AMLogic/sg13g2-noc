# layout

- [`pdk.json`](pdk.json) pins the IHP-Open-PDK release; [`tools.json`](tools.json) pins the toolchain.
- [`tile/`](tile/requests/synthesize.json) holds the per-tile synthesis request and report behind decision 0005.
- [`smoke/`](smoke/README.md) is a throwaway toolchain smoke fixture (synth, P&R, DRC, LVS, STA on a placeholder counter). It is not design.
- [`mesh/`](mesh/run.sh) holds the 2 x 2 mesh synthesis request, the committed gate-level netlist and its pre-route timing estimate.

Design layout lands here later. See the repo README for scope.

## Mesh pre-route timing estimate (issue #96)

[`mesh/run.sh --sta`](mesh/run.sh) times the committed mesh netlist with `klt sta`'s DEF-free `verilog` mode ([request](mesh/requests/sta-preroute.json), [report](mesh/reports/sta-preroute.json)) at the three ratified signoff corners, 10.0 ns on `clk`. It refuses to start unless [`mesh/check.sh`](mesh/check.sh) passes, and it asserts that the envelope's `provenance.input.content_hash` equals the `netlist_sha256` in [`mesh/reports/synthesize.json`](mesh/reports/synthesize.json), so a committed report always describes the committed 98,999-instance netlist (`ad4187963c...1e9a30d6`).

| corner | worst setup slack | worst hold slack | fmax | setup / hold violations |
|---|---|---|---|---|
| `slow_1p08V_125C` | +3.895 ns | +0.289 ns | 163.8 MHz | 0 / 0 |
| `typ_1p20V_25C` | +6.127 ns | +0.184 ns | 258.2 MHz | 0 / 0 |
| `fast_1p32V_m40C` | +7.425 ns | +0.123 ns | 388.4 MHz | 0 / 0 |

Total negative slack is 0 at every corner, and every corner reports `timing_status: "constrained"`.

**This is an estimate, not signoff.** The report labels itself `geometry_source: "netlist_estimate"`: `klt sta`'s `verilog` mode links the gate-level netlist against liberty and times it on the clock constraint alone. It never places, routes or runs CTS, so there are no routing parasitics (`spef_path` and `electrical_checks` are both `null` and `power_basis.parasitics` reads `estimate_only`; no SPEF is read) and the clock is ideal (`clock_mode: "ideal"`, `clock_skew_ns` 0). Wire load is OpenSTA's own ideal estimate; `wire_load_model` and `wire_load_mode` are deliberately unset and echo as `null`, because inventing a wire-load model would make the estimate look better founded than it is. This is **not** item-5 evidence — item 5 is post-route multi-corner STA over routed geometry (issue #29) — and it is not cited in `manifests/sg13g2-noc.json`.

**The number this run exists to produce is the slow-corner setup margin: +3.90 ns at the 10 ns target.** Interconnect delay that a netlist-level estimate cannot see will eat into it, so positive pre-route margin is a necessary and not a sufficient condition for 100 MHz; what it does establish is that the slow corner does not start from a deficit.

**The hold column is not predictive, and is reported only for completeness.** With an ideal clock there is no clock tree and no skew, and real hold violations are both *created* by clock skew and *fixed* during CTS and routing. A pre-route hold number therefore says nothing about the routed design.

**What the constraint set covers.** `constraint_completeness.status` is `"incomplete"` at every corner: 660 endpoints are unconstrained, all of them primary output ports carrying no output-delay constraint, while `unclocked_registers` is 0 — so every register-to-register path is timed. The worst setup path is inside a single tile at all three corners (`u_tile0/u_router/.../Q` to `u_tile0/u_tchk/.../D`), not across a link.

The run is cheap: about 70 s wall clock for all three corners and 438 MiB peak RSS in `openroad`, one corner at a time on one core, with klt 0.9.1, OpenROAD 26Q3-1510-g6cb3f2b704 and PDK stamp `fetched:0.3.0`. Repeated runs gave identical slacks.

## Tile synthesis: `TCHK_KEY_SRC_ONLY=1` (issue #156)

[`tile/requests/synthesize.json`](tile/requests/synthesize.json) sets `"parameters": {"TCHK_KEY_SRC_ONLY": 1}`, the value `rtl/noc_mesh.v` passes to all four `noc_tile` instances (issue #40), so the standalone tile synthesizes to the same checker the mesh uses: `noc_tchk` keyed on `src` only (16 x 16 = 256 bits of `exp_seq`) instead of the RTL default's `{src, dst}` table (256 x 16 = 4,096 bits). Only the many-to-one loopback bench needs the full table, and it instantiates `noc_tchk` directly ([`verification/endpoints/loopback.v`](../verification/endpoints/loopback.v)). `KEY_SRC_ONLY=1` is valid only while `cfg_check_dst` is 1, which is the mesh configuration. No RTL changed.

The report is [`tile/reports/synthesize-klt0.9.1-src-only.json`](tile/reports/synthesize-klt0.9.1-src-only.json) (klt 0.9.1, about 30 s, netlist sha256 `1d403e58...27450300`). The two earlier reports stay as append-only evidence and are not edited: [`tile/reports/synthesize.json`](tile/reports/synthesize.json) (klt `0.8.1.dev413`) and [`tile/reports/synthesize-klt0.9.1.json`](tile/reports/synthesize-klt0.9.1.json), both synthesized with `parameters: {}`, i.e. the RTL default `TCHK_KEY_SRC_ONLY = 0`.

| | `synthesize-klt0.9.1.json` (`{}`) | `synthesize-klt0.9.1-src-only.json` (`TCHK_KEY_SRC_ONLY=1`) | per tile in [`mesh/reports/synthesize.json`](mesh/reports/synthesize.json) |
|---|---|---|---|
| `noc_tchk` elaborated memory bits | 4,096 | 256 | 256 |
| Flip-flops (`sg13g2_dfrbpq_1`) | 8,331 | 4,491 | 4,491 (17,964 / 4) |
| Instances | 43,709 | 24,757 | 24,632 ((98,999 - 471) / 4) |
| Cell area | 754,725.4218 um2 | 416,760.0066 um2 | 416,323 um2 |
| of which sequential | 408,125.6928 um2 | 220,008.7008 um2 | 220,008.70 um2 (880,034.80 / 4) |
| Leakage | 8,372.85 nW | 4,637.20 nW | 4,638.83 nW (18,555.33 / 4) |
| Abc critical path estimate | 3,865.98 ps, in `noc_tchk` | 3,026.52 ps, in `noc_router` | 3,279.95 ps |

That removes 3,840 flip-flops, 18,952 cells (43.4 %) and 337,965 um2 of cell area (44.8 %) from what tile place-and-route has to place, clock and route. Flop count and sequential area match the mesh per tile exactly, and the checker is the same elaboration (`$paramod$4ee556fd...noc_tchk`); the standalone tile carries 125 more cells and 437 um2 (0.1 %) because its `my_x`/`my_y` are input ports where the mesh ties them to constants. The critical-path estimate moved out of the checker (the 256-way `exp_seq` read mux; `noc_tchk` drops to 2,901.68 ps) into the router. A routed tile built this way matches the four `noc_tile` instances in `rtl/noc_mesh.v` and `mesh/netlist/noc_mesh.v`, which a `TCHK_KEY_SRC_ONLY=0` macro would not.

`klt synthesize --check` on the new report exits 0 (`parameters` is one of the fields it compares; the old reports now report `drifted` against this request), a second synthesis reproduced the netlist hash, and `mesh/check.sh` is unaffected: the mesh request, the mesh netlist and the item-1 attestation are untouched.

## Tile place-and-route (issue #45): partial

[`tile/run.sh`](tile/run.sh) places and routes one `noc_tile` (request generated by [`tile/gen_request.py`](tile/gen_request.py): 1120 um x 1120 um outline per decision 0005, 4 um core margin, `power.preset: sg13g2`, `target_stage: route`) and abstracts it with `klt lef-abstract` ([`tile/gen_socket.py`](tile/gen_socket.py) writes the socket descriptor from the response).

**Not finished.** The one run so far (klt 0.8.1.dev442+gb7bc35b0259f, OpenROAD 26Q3-1510-g6cb3f2b704, one core) completed floorplan, placement and CTS in about 3 minutes, then the `route` stage was still running at 1 h 57 min when the session's 2 h background-job cap stopped it. No routed GDS, LEF, DRC count or response exists, so none is committed. Stage metrics are in [`tile/reports/partial-run/`](tile/reports/partial-run/): instance utilization 61.3 % at floorplan (decision 0005 target 60 %, 59.3 % of the outline by synthesized area), 67.5 % after CTS, setup slack +3.0 ns at the 10 ns target after CTS (OpenROAD estimate, no routing parasitics).

**Link pins abut.** Pins are placed as interleaved out/in pairs so that the sender's pin on edge d and the receiver's pin on edge (d+2)%4 share a coordinate; [`tile/check_abut.py`](tile/check_abut.py) checks it. On the real tile's CTS DEF: 280 pairs checked, 0 problems ([`abut-check-cts-def.txt`](tile/reports/partial-run/abut-check-cts-def.txt)). This holds for translation placement only, which is what the mesh needs: mirrored placement (R0, MY, MX, R180, decision 0004) puts the same edge of two copies against each other, where an out pin would meet an out pin. Decision [0006](../spec/decisions/0006-tile-orientation-pin-exit.md) settles it — all four tiles at R0, and the cfg/status band stays on the west edge, so for the two x=1 tiles it is an interior edge and exits by top-level routing over the macro (the feedthrough fallback of decision 0004). 0006 leaves this pin plan unchanged, so the next route attempt uses the committed request as it stands; what it does require of #45 is that the abstract be generated with `klt lef-abstract --obs-mode detailed` rather than `coarse`, because `coarse` obstructs every routing layer across the whole macro.

The stage figures above describe the earlier 43,709-instance netlist (46,754 post-CTS instances). The next attempt runs on the 24,757-instance `TCHK_KEY_SRC_ONLY=1` netlist above, with the same pin plan: the parameter changes nothing outside `noc_tchk`, so the 280 link pins, the cfg/status band, `gen_request.py` and the committed `place-and-route.json` are unchanged.

Re-run with `layout/tile/run.sh`; the netlist is checked against the `TCHK_KEY_SRC_ONLY=1` synthesis above in two parts (issue #161): the fresh envelope's sources, parameters and defines must match `tile/reports/synthesize-klt0.9.1-src-only.json`, and the netlist's body, hashed with yosys's `/* Generated by Yosys ... */` build banner on line 1 removed, must match [`tile/reports/netlist-body.sha256`](tile/reports/netlist-body.sha256). The envelope's `netlist_sha256` is a whole-file hash, and line 1 names the compiler of the host that built yosys, so it differs between hosts on the same pinned git sha1 (the crew-1 GNU build gives `1d403e58...`, the crew-8 Clang build `a12a6b88...`, the other 148,488 lines byte-identical); it stays as evidence and no longer gates the run. [`tile/selftest.sh`](tile/selftest.sh) holds the gate's negative controls. (The earlier klt 0.9.1 report, `tile/reports/synthesize-klt0.9.1.json`, has instance count 43,709, area 754,725.4218 um2 and leakage 8,372.85 nW matching `tile/reports/synthesize.json` from klt `0.8.1.dev413`; both stay as evidence, only the netlist hash differs.) `route` is one OpenROAD process and `--resume` cannot resume inside it, so the run needs a session that can last the route stage (over 2 h on the 43,709-instance netlist; 2AMLogic/klayout-tools#4436). klt is pinned to the PyPI release 0.9.1 in `layout/tools.json` and resolved with `uvx`; there is no fallback to the `klt` on `PATH`.

**The tile outline is now oversized.** Decision 0005 derived the 1120 um x 1120 um outline from the pre-#40 synthesis at 743,441 um2 and a 60 % target (59.3 % resulting). At 416,760 um2 the same outline is 33.2 % by synthesized area; an 840 um side would give 59.1 %. Whether to shrink is not decided here: under 0005's revisit rule an outline change is a new appended record (0007), not an edit, and until that record lands `gen_request.py` keeps generating 1120 um. It should be settled before the next `route` attempt, because the outline is baked into the routed GDS and changing it afterwards is a full re-run; a 0007 that shrinks the outline also has to move the pin ranges in `gen_request.py` (the cfg/status band runs to 1100 um).
