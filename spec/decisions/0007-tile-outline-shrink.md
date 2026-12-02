# 0007 — Tile outline shrunk to 840 um

- **Status**: Decided by operator ruling (rjwalters, 2026-12-01, `/fleet:decide`
  round 20261201-r23); reviewer to confirm at PR review.
- **Issue**: #158
- **Supersedes**: the outline and pitch figures of
  [0005](0005-tile-size-pitch.md) — the 1120 um x 1120 um tile, the 1120 um
  pitch and the 2240 um x 2240 um mesh. 0005's 60 % target utilization is
  restated here, not changed. Under 0005's own revisit rule an outline change
  is a new appended record, so 0005 is not edited.
- **Moves with it**: the pin ranges in `layout/tile/gen_request.py` (0004's
  cfg/status band), the abutment figures of [0003](0003-physical-plan.md) and
  the feedthrough budget of
  [0006](0006-tile-orientation-pin-exit.md), each re-derived below. 0003, 0004
  and 0006 are not edited.
- **Consumed by**: #45 (the tile `route` attempt) and #46 (the mesh envelope).

## Input

Per-tile `klt synthesize` of `noc_tile` with `TCHK_KEY_SRC_ONLY=1`, committed
as `layout/tile/reports/synthesize-klt0.9.1-src-only.json`, 24,757 instances
(issue #156):

| | |
|---|---|
| Cell area | **416,760.0066 um^2** (`jq .area_um2 layout/tile/reports/synthesize-klt0.9.1-src-only.json`), against 743,441 um^2 in 0005 |
| Utilization of the 1120 um x 1120 um outline | 100 x 416,760.0066 / 1120^2 = **33.22 %** |
| Utilization of an 840 um x 840 um outline | 100 x 416,760.0066 / 840^2 = **59.06 %** of 705,600 um^2 |

The same cells in a die 56.25 % the size of 0005's (43.75 % smaller). 0005's
own arithmetic, run on the new area, gives 416,760.0066 / 0.60 = 694,600 um^2
and a side of 833.43 um; 840 um is that side rounded up, as 0005 rounded
1113 um up to 1120 um.

The operator chose the efficient outline before the first route rather than
keep 1120 um for it. The outline is baked into the routed GDS, so changing it
after #45 completes `route` is a full re-run.

## Decision

- **Tile outline: 840 um x 840 um** (705,600 um^2, 0.706 mm^2): 59.06 % by
  synthesized area against the 60 % target.
- **Pitch: 840 um in X and Y.** Links still abut (0003), so pitch equals tile
  size. The 2 x 2 mesh envelope is **1680 um x 1680 um** (2.82 mm^2), where
  0005 had 2240 um x 2240 um (5.02 mm^2).
- **Target utilization stays 60 %** (0005's stated assumption, not measured).
- **1120 um is not kept as a fallback.** A route that fails at 840 um comes
  back with its measurement (see Revisit rule).

## Why 840 um is on the grid

From `sg13g2_tech.lef` and `sg13g2_stdcell.lef` of the pinned PDK
(`layout/pdk.json`, v0.3.0): Metal2 and Metal4 have pitch 0.48 um, Metal3 and
Metal5 0.42 um, and `CoreSite` is 0.48 um x 3.78 um. 840 um is a whole number
of tracks on both signal pitches — **840 = 2000 x 0.42 = 1750 x 0.48** — and
so a multiple of their least common multiple, 3.36 um (250 x 3.36). The tightest
such side at or above 833.43 um would be 836.64 um (249 x 3.36); 840 um is the
round value. 0005's 1120 um was on neither pitch (2666.67 x 0.42, 2333.33 x
0.48), so being on grid is a convenience of the new side, not a condition the
old one met.

## How the core snaps

The core box stays at the 4 um margin, `core_area_um [4, 4, 836, 836]`, as in
0005; it is not extended to whole rows. The box is 832 um square, 832 / 3.78 =
220.1, and the 4 um margin is not on the site grid either, so the rows do not
fill the box. Rows sit on the site grid measured from the die origin: the first
row starts at the first multiple of 3.78 um at or above 4 um, **7.56 um**, and
the first site column at the first multiple of 0.48 um, **4.32 um**. The row and
site counts are what fit between that origin and the core's upper edge.

| | 1120 um (0005) | 840 um (0007) |
|---|---|---|
| Core box | [4, 4, 1116, 1116], 1112 um square | [4, 4, 836, 836], 832 um square |
| Row and site grid origin | (4.32, 7.56) um | (4.32, 7.56) um |
| Rows = floor((core upper edge - 7.56) / 3.78) | 293 | **219** |
| Sites per row = floor((core upper edge - 4.32) / 0.48) | 2316 | **1732** |
| Rowed core | 1107.54 x 1111.68 = 1,231,230 um^2 | 827.82 x 831.36 = 688,216 um^2 |
| Utilization OpenROAD reports against the rowed core | 61.30 % = 754,756 / 1,231,230 (the partial run) | **about 60.6 %** = 416,760.0066 / 688,216 |
| Utilization by outline, the 0005 convention | 59.3 % | 59.06 % |

The 1120 um column is the committed partial run
(`layout/tile/reports/partial-run/floorplan-metrics.json`: `design__rows` 293,
`design__sites` 678,588 = 293 x 2316, `design__core__area` 1.23123e6,
`design__instance__utilization` 0.61301). The 840 um column is the pinned
OpenROAD (26Q3-1510-g6cb3f2b704) running `initialize_floorplan` on the pinned
LEFs with `die_area {0 0 840 840}`, `core_area {4 4 836 836}` and `-site
CoreSite`, on an empty top — a probe of the grid, not a tile run. The same probe
at `1120 / 1116` reproduces the 1120 um column, which is what makes the 840 um
column a prediction rather than a guess. OpenROAD reports utilization against
the rowed core, so #45's floorplan metrics will read about 60.6 %, not 59.06 %;
0005 had the same gap (61.3 % against 59.3 %). #45's `floorplan-metrics.json`
is where the 219 x 1732 count is confirmed.

## Pin ranges

`layout/tile/gen_request.py` moves with the outline: `--die` 840, `--band-hi`
820, and the docstring. `layout/tile/requests/place-and-route.json` is
regenerated from it, not hand-edited; the regeneration differs from the
committed 1120 um request in `die_area_um`, the margin-derived `core_area_um`
and the band's `range_um` only.

- **Link pins** (280, 70 per edge, 0003): unchanged. They depend on
  `--link-start` alone, not on the side. North and south at 0.96 um slot pitch
  over `range_um [101.04, 167.76]`, slot centres 101.28 to 167.52 um; east and
  west at 0.84 um over `[101.01, 159.39]`, centres 101.22 to 159.18 um.
- **cfg/status band** (212 pins, 0004 and 0006): on the west edge over
  `range_um [200.0, 820.0]`, down from `[200.0, 1100.0]`. At the 0.84 um slot
  pitch the band needs 212 x 0.84 = **178.08 um**, so the 620 um range holds it
  3.5 times over. It starts 40.61 um past the west link range's end at
  159.39 um and ends 20 um below the top edge — the margin 1100 had on the
  1120 um edge.

## Abutment (0003)

The sender/receiver slot-alignment property is a statement about coordinates
**along** an edge, which the side length does not enter, so it holds unchanged
at 840 um. What moves is where the edges are: the east edge is now the line
x = 840 and the north edge y = 840, where both were 1120. At the 840 um pitch,
tile (1,0)'s west edge lies on x = 840, tile (0,0)'s east edge, and slot i of
both sits at y = 101.22 + 0.84 i, sender `out` to receiver `in`; north to
south the same at x = 101.28 + 0.96 i across y = 0 and y = 840. The band is on
no seam pair: it is on the west edge above the link range and below 820 um.

`layout/tile/check_abut.py` takes a P&R response and carries no die size. No
response exists at 840 um (that is #45), so it was run over a response built
from the request's own slot plan — the 280 link pins at the slot centres above,
out first on north and east, in first on south and west, on the 840 um edges —
and reports **280 pairs checked, 0 problems**, as the committed run's CTS DEF
did at 1120 um. That checks the request's pairing, not a placed DEF; the
placed confirmation is #45's.

## Feedthrough budget (0006), re-derived

A static estimate from the tech LEF pitches, as in 0006 — **not** a
measurement, and not a claim that the route closes:

| | 0006 at 1120 um | 0007 at 840 um |
|---|---|---|
| Crossing distance | 1120 um | **840 um** |
| Horizontal layers, Metal3 and Metal5 at 0.42 um | 2666 tracks each, 5332 total | **2000 each, 4000 total** |
| Demand, 212 crossing nets | 212 / 5332 = 4.0 % | **212 / 4000 = 5.3 %** |
| Metal2 to Metal5 track length in the die | about 1.1e7 um | **about 6.3e6 um** |
| 2 x 2 mesh envelope | 2240 um x 2240 um | **1680 um x 1680 um** |

The nominal feedthrough budget is still about an order of magnitude. The risk
0006 names — fragmentation and via congestion, not raw track supply — grows at
the smaller outline, because the tile's own routing has about 56 % of the track
length to sit in. 0006's 1.79e6 um wire estimate is post-CTS global route of
the 43,709-instance netlist and is not re-derived here: the 24,757-instance
netlist has not been routed.

0006's mesh floorplan consequence carries over at the new envelope. A die of
exactly 1680 um x 1680 um covered by four abutting macros has no site rows for
the 471 tie cells, so the mesh die needs its peripheral ring for them, the 703
mesh signal pins and the top-level routing. Sizing it is #46's.

## Revisit rule

The operator ruling of 2026-12-01 stands until a route at this outline is
measured. If #45's first route at 840 um fails on congestion (or utilization or
timing), the failure is reported with the measurement — the stage metrics, the
congestion or DRC count, and the request that produced them — and comes back
for a ruling. **No agent widens the outline.** 0005 is not edited either way: a
further change is a new appended record with the tile run as evidence, as
0005's revisit rule already requires.
