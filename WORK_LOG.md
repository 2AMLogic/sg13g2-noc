# Work Log

Chronological record of merged PRs and closed issues. Maintained by the Guide role; newest first.

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)

## Entries

### 2026-12-25

- **PR #248**: layout: signoff DRC on the routed tile; record what is known about its antenna violation
- **PR #249**: feat(layout): commit the tile's as-built netlist and run gate-level LVS on it
- **Issue #245** (closed): Run signoff DRC on the committed routed tile now and identify its one antenna violation
- **Issue #246** (closed): Commit the routed tile's as-built netlist and run gate-level LVS on the tile

### 2026-12-24

- **PR #240**: Bump Repo Skills 0.29.20 -> 0.29.29
- **PR #241**: chore(loom): resync installed Loom to v0.20.176

### 2026-12-22

- **PR #238**: chore: move signoff's hermetic checks into one script
- **Issue #237** (closed): Collapse signoff.yml's six hermetic steps into one script call: each new self-test costs an item-10 re-attestation, and one is unwired again
- **PR #235**: chore(loom): resync installed Loom to v0.20.165
- **PR #234**: chore(loom): resync installed Loom to v0.20.164

### 2026-12-21

- **PR #233**: docs: refresh the roadmap to 2026-12-21
- **PR #231**: feat(verification): run the mesh bench on the gate-level netlist
- **PR #230**: fix(layout): regenerate mesh netlist and evidence under klt 0.10.9
- **PR #228**: build: repin klt to 0.10.9 and commit the batch-routed tile GDS, LEF
- **Issue #69** (closed): Run the 2x2 mesh scoreboard bench on the committed gate-level netlist (zero delay)
- **Issue #227** (closed): layout/mesh/run.sh --check exits 3 under klt 0.10.9: the committed mesh netlist predates the pin (tie cells only)
- **Issue #45** (closed): T1 item 2 (layout) part b: one-tile place-and-route and LEF abstract

### 2026-12-17

- **PR #224**: Bump Repo Skills 0.26.1 -> 0.29.20

### 2026-12-16

- **PR #223**: refactor(verification): run the pin preflight once per run.sh invocation
- **PR #221**: chore(loom): resync installed Loom to v0.20.144
- **PR #219**: chore(loom): resync installed Loom to v0.20.136
- **Issue #222** (closed): Reuse the toolchain preflight across the item 9 cold start

### 2026-12-13

- **PR #217**: chore(loom): resync installed Loom to v0.20.125

### 2026-12-10

- **PR #216**: ci: rely on item 10 to validate committed JSON
- **Issue #107** (closed): Remove the inline JSON-parse step from signoff.yml: a second, already-stale copy of the item-10 attested check

### 2026-12-08

- **PR #214**: chore(loom): resync installed Loom to v0.20.112

### 2026-12-07

- **PR #213**: chore(loom): resync installed Loom to v0.20.108
- **PR #212**: chore(loom): resync installed Loom to v0.20.103
- **PR #210**: chore(loom): resync installed Loom to v0.20.101

### 2026-12-05

- **PR #205**: chore(loom): resync installed Loom to v0.20.92

### 2026-12-04

- **PR #200**: docs: record a dated run of the mesh regeneration check
- **Issue #120** (closed): Record a dated run of the pinned mesh regeneration check
- **PR #203**: chore(loom): resync installed Loom to v0.20.87
- **PR #202**: chore(loom): resync installed Loom to v0.20.86
- **PR #197**: chore(loom): resync installed Loom to v0.20.84

### 2026-12-03

- **PR #188**: chore: drop .github/klt-version; re-grade signoff under klt 0.9.1
- **Issue #87** (closed): Remove .github/klt-version: second klayout-tools pin that has drifted from layout/tools.json

### 2026-12-02

- **PR #184**: ci: drop redundant Grade the manifest step from signoff workflow
- **Issue #183** (closed): Remove the redundant Grade the manifest step from signoff.yml
- **PR #182**: fix(verification): require a named trip from every negative control in run.sh
- **Issue #181** (closed): Use one negative-control verdict in verification/run.sh so a mesh launcher error fails the cold start
- **PR #179**: chore: wire tile netlist gate self-test into signoff workflow
- **Issue #176** (closed): Wire layout/tile/selftest.sh into CI or delete it: a 101-line hermetic netlist-gate self-test with no caller
- **PR #171**: feat(layout): shrink the tile outline to 840 um per decision 0007
- **Issue #158** (closed): Decide decision record 0007: the 1120 um tile outline is now 33.2 % utilized after TCHK_KEY_SRC_ONLY=1 (#156)

### 2026-12-01

- **PR #169**: fix: compare the mesh netlist by body hash in --check, not bytes
- **Issue #167** (closed): layout/mesh/run.sh --check byte-compares a fresh netlist against the committed one, so it fails on a host with a differently-built yosys
- **Issue #164** (closed): Live check: run layout/tile/run.sh on a Clang-built yosys host and confirm the #161 body-hash gate passes
- **PR #166**: chore: drop stale sim/flow/*.raw ignore rules and redundant layout .gitignore files
- **PR #165**: fix: gate the tile netlist on its banner-stripped body hash instead of the klt byte hash
- **PR #162**: fix: pin the klayout wheel klt resolves via uvx --with and assert it in require_klt
- **Issue #163** (closed): Remove stale analog-template rules from .gitignore and redundant layout .gitignore files
- **Issue #161** (closed): [title redacted]
- **Issue #159** (closed): Nothing pins the klayout version uvx resolves: committed synthesis envelopes record 0.30.13 and 0.30.14 while layout/tools.json says 0.30.12
- **PR #157**: fix: set TCHK_KEY_SRC_ONLY=1 in the tile synthesis request
- **Issue #156** (closed): Set TCHK_KEY_SRC_ONLY=1 in layout/tile/requests/synthesize.json: remove 3,840 unused exp_seq flops (~45% of tile area) from tile P&R

### 2026-11-30

- **PR #152**: chore(loom): resync installed Loom to v0.20.59

### 2026-11-29

- **PR #151**: chore: resync installed Loom surfaces

### 2026-11-23

- **PR #148**: chore: make package.json npm scripts honest
- **Issue #103** (closed): package.json: make npm scripts honest — `test` repointed to the attested item-9 command `bash verification/run.sh all`, `check:ci` now fails naming `.github/workflows/signoff.yml` instead of silently running a narrower bench, broken `worktree:return` (targets an untracked script) removed

### 2026-11-18

- **PR #144**: docs: document item-10 hygiene-attestation coupling in CLAUDE.md
- **PR #141**: ci: add merge_group trigger to signoff workflow
- **Issue #142** (closed): Document that editing signoff.yml drifts item 10's attestation (it hashes its own workflow file)
- **Issue #140** (closed): Merge queue: add the merge_group trigger to the required-check workflow(s)

### 2026-11-17

- **PR #136**: chore(loom): resync installed Loom to v0.19.1306

### 2026-11-16

- **PR #133**: chore(loom): resync installed Loom to v0.19.1302

### 2026-11-15

- **PR #130**: docs: name klt-request-common.json as the mesh klt build declaration
- **PR #126**: check: fail when the mesh build's two declarations drift apart
- **PR #124**: Move sanitize.py from the throwaway layout/smoke fixture to layout/
- **PR #121**: docs: correct layout/ line and enumerate all per-run fv envelope diffs
- **Issue #129** (closed): verification/README.md still sends readers to requests/ for the mesh compile-unit list — the shared klt build declaration moved to verification/mesh/klt-request-common.json (#109)
- **Issue #118** (closed): Move sanitize.py out of the throwaway layout/smoke fixture: the tile and mesh runners depend on it
- **Issue #116** (closed): Docs accuracy: correct the README repo-layout line for layout/ and verification/README.md's item-5 reproducibility claim
- **Issue #114** (closed): Nothing compares the two surviving mesh compile-unit lists: run_bench.py's SOURCES vs verification/mesh/klt-request-common.json
- **PR #125**: ci: guard the klt fv.sh path hermetically via an emit-requests mode
- **PR #117**: refactor(verification): give the pinned-toolchain preamble one owner (layout/lib.sh) — drop the hand-rolled copies in the verification runners
- **PR #113**: ci: run spec/check-rows.py drift check in the signoff workflow
- **PR #112**: refactor(verification): assemble klt mesh requests from one shared field file
- **PR #106**: refactor(verification): hoist the shared scoreboard vocabulary into verification/common
- **Issue #127** (closed): fv.sh is broken on main since the bench_vocab split (#99): cocotb regression can't import bench_vocab
- **Issue #123** (closed): fv.sh is broken on main since the #99 hoist: klt fv path cannot import bench_vocab (ModuleNotFoundError)
- **Issue #122** (closed): Add a hermetic CI guard for the klt verification/fv.sh path: nothing checks it, and a silent breakage stood on main until someone ran it by hand
- **Issue #115** (closed): verification/README.md overstates item-5 envelope reproducibility: three more fields differ per run than the one it names
- **Issue #111** (closed): Give the pinned-toolchain preamble one owner: layout/lib.sh's check_pin and klt resolution are re-implemented by hand in both verification runners
- **Issue #109** (closed): Collapse the mesh build recipe duplicated between run_bench.py and the three klt functional-verification requests: #90's invariants are re-declared by hand on an unguarded path
- **Issue #105** (closed): Wire spec/check-rows.py into CI or delete it: a drift check with no caller
- **Issue #99** (closed): Hoist the duplicated scoreboard vocabulary out of the two endpoint benches: #90 consolidated the drivers and left the test modules drifting

### 2026-11-14

- **PR #110**: docs: reconcile README status, T1 evidence and repo layout with the verdict of record
- **PR #108**: feat(layout): add a pre-route multi-corner STA step for the mesh netlist
- **PR #104**: test(verification): guard lib_bench's anti-false-pass invariants in CI
- **PR #102**: docs(spec): add decision 0006, uniform R0 tiles with an over-macro pin exit
- **PR #101**: chore(verification): drop the no-op random.seed(25) and two unused random imports
- **Issue #98** (closed): Remove the no-op random.seed(25) and two unused random imports from the cocotb benches
- **Issue #97** (closed): README status and T1 paragraph disagree with the verdict of record
- **Issue #96** (closed): Pre-route timing estimate of the committed mesh netlist at the three ratified corners
- **Issue #95** (closed): Decision 0006: mesh tile orientation and the cfg/status pin exit, settled before the tile is routed again
- **Issue #93** (closed): No committed regression guard for the stale-results false pass in the endpoints bench
- **Issue #92** (closed): Guard the bench harness against stale results.json false passes with a committed test
- **PR #94**: docs: roadmap as of 2026-11-13
- **PR #91**: fix(verification): clear stale bench results before each run via a shared driver preamble
- **Issue #90** (closed): Consolidate the three cocotb bench drivers behind one shared helper: they have drifted, and one drift false-passes a negative control

### 2026-11-12

- **PR #83**: Bump Repo Skills 0.25.10 -> 0.26.1

### 2026-11-10

- **PR #80**: fix(verification): install klt from the PyPI pin in fv.sh
- **Issue #79** (closed): fv.sh breaks after klt repin to PyPI 0.9.1 (expects +g<sha> in the pin)
- **PR #78**: build(layout): repin klt to PyPI 0.9.1, new tile synthesize report

### 2026-11-07

- **PR #73**: Bump Repo Skills 0.25.1 -> 0.25.10

### 2026-11-06

- **PR #70**: refactor(layout): share runner pin-check and klt setup in layout/lib.sh
- **Issue #61** (closed): Consolidate copy-pasted pin-check preamble in layout/{smoke,tile,mesh}/run.sh

### 2026-11-05

- **PR #67**: test: run 2x2 mesh bench through klt functional-verification
- **Issue #64** (closed): Record the mesh regression as a klt functional-verification envelope (item 5, functional half)
- **PR #65**: fix(layout): resolve pinned klt by git commit and fail closed in runners
- **Issue #63** (closed): Resolve the pinned klt by git commit, not by PyPI version, in the layout runners

### 2026-11-01

- **PR #59**: Bump Repo Skills 0.24.7 -> 0.25.1

### 2026-10-29

- **PR #39**: fix: wire test and check:ci to the router and endpoints benches
- **Issue #37** (closed): Replace always-green placeholder check:ci/test scripts in package.json with real verification
- **PR #41**: feat(rtl): key mesh checker sequence table on src only, add mesh bench
- **Issue #40** (closed): Right-size noc_tchk exp_seq table in the mesh build: 4096 flops per checker, ~half the mesh's flops

### 2026-10-27

- **PR #54**: feat(layout): tile place-and-route driver, pin placement and abutment check (route not finished)
- **PR #50**: feat(rtl): make tile node id a port so one noc_tile serves every mesh position
- **Issue #47** (closed): rtl: make noc_tile/noc_router node id a port instead of X/Y parameters
- **PR #48**: docs(spec): decide tile identity and tile size, repin klt, add per-tile synthesis
- **Issue #44** (closed): T1 item 2 (layout) part a: tile identity and size/pitch decisions, resolvable klt pin
- **PR #43**: feat(verification): add 2 x 2 mesh scoreboard bench and attest T1 item 9
- **Issue #25** (closed): T1 item 9 (testbenches shipped): mesh-level traffic bench (spec section 5) and a testbench inventory attested with klt signoff --attest 9
- **PR #36**: feat(rtl): add router tile, 2 x 2 mesh top, synthesized netlist and item-1 attestation
- **Issue #24** (closed): T1 item 1 (design sources): 2 x 2 mesh top RTL and its committed Yosys gate-level netlist on sg13g2_stdcell
- **PR #38**: feat: cite item 6 not_applicable evidence for all spec rows
- **Issue #30** (closed): T1 item 6 (Monte Carlo): bound not_applicable statement accounting for every ratified spec row
- **PR #35**: docs: refresh README and attest T1 item 10 repo hygiene
- **Issue #33** (closed): T1 item 10 (repo hygiene): current README status and reproduction steps, hygiene inventory, klt signoff --attest 10

