# Work plan — nidaq-viblog

Status legend: ☐ not started · ◐ in progress · ✅ done
(Planned 2026-08-02 in the viblog session; coded in its own session.)

## Phase 0 — Bootstrap + upstream chunk path ✅ (coded 2026-08-02)

- ✅ Repo scaffold: pyproject (uv; Python 3.13 pinned to match viblog), package
  `nidaq_viblog`, viblog
  as an **editable local path dependency** (`[tool.uv.sources] viblog = { path
  = "../../hbk_viblog-main/hbk_viblog-main", editable = true }`; swap for the git source for off-machine repro)
- ◐ **Upstream PR to hbk_viblog** (chunk-native source path): **deferred, not
  required.** `NidaqSource` emits per-sample `SweepData` and viblog's existing
  runner does its own `contiguous_runs` regrouping — this works with *unmodified*
  viblog, and at the default 2560 S/s the per-sample overhead is negligible
  (proven: 7.5k sweeps/3 s, 0 gaps). Keep the chunk PR as a throughput
  optimization for sustained 51.2 kS/s × 4 ch runs (see ARCHITECTURE §3), not a
  blocker. Revisit in phase 6 if the drain benchmark (spike 03) shows the
  per-sample path is the bottleneck.
- ✅ `nidaqmx` dependency + driver check command: `nidaq-viblog devices`
  enumerates NI-DAQmx devices and prints the `python -m nidaqmx installdriver`
  hint when the runtime is absent (degrades cleanly — verified without a driver)
- ✅ Simulated end-to-end proof: **both** paths run through this repo's CLI —
  `--simulate` (viblog's own SimSource, the dependency-wiring proof) and
  `--sim-nidaq` (this project's `NidaqSource` + simulation backend). Automated
  in `tests/test_end_to_end.py`; full suite green (20 tests)

## Parity with viblog ✅ (2026-11-09)

Brought level with the current hbk_viblog (phases 4–6 there: monitor mode,
runtime control, live web UI, review, report, 1 s DG11/VC summary, profiles,
`--tz`/`--units`). Accelerometer configuration (the `nidaq:` table) is the only
intended difference.

- ✅ Dependency repointed to the on-machine hbk checkout (the old `../mscl` path
  did not exist, so the project could not install)
- ✅ CLI: `serve`, `ctl`, `review`, `report`, `summary` passed through to viblog
  unchanged alongside `run` / `init-config` / `devices`
- ✅ Config template mirrors viblog's (profile, `ch6_prediction`, accel+vel for the
  1 s summary, 300 s metrics segments); `bench.yaml` + new `monitor.yaml` presets
- ✅ Sim-verified: monitor run → live UI/API + `ctl set`; review, report and
  summary built from NI sessions (`tests/test_cli_parity.py`; 29 tests green)
- ✅ `docs/GETTING_STARTED.md` for the wired kit

## Parity with viblog, second round ✅ (2026-12-12; simulated chassis only)

Brought level with hbk_viblog as of 2026-12-12 (session format 2, project
types, DG11 ESPA every second, heel-drop test, samples, reports by sample,
site time zone, samples list, two samples side by side). Most of it arrived
through the dependency; what did not:

- ✅ Config template and presets: `project:`, `time_zone:`, `bands`, `espa`;
  `floor_human.yaml` (three vertical accelerometers, heel drop then comfort
  samples). A test fails when the shared sections drift from viblog's template
- ✅ Rehearsal without hardware: `--simulate` and `--sim-nidaq` both take the
  whole of `simulate.nodes` (a floor that rings when hit), `--simulate` by
  viblog's `specs_from_config`, `--sim-nidaq` by the same signal in blocks
- ✅ Sensor facts: model, serial number, `axis:` and `location:` of each
  connector reach `session.json`'s `sensors` (viblog completes its table from
  the module snapshot); a `sensors:` table works as in viblog
- ✅ Health card of a wired module (was phase 4): no RSSI; buffer overflows,
  clipped channels, IEPE bias. Clipping is counted in the source
- ✅ `tests/test_floor_parity.py`: the floor workflow through `NidaqSource` on
  the simulated chassis (heel-drop test over two modules, samples and marks,
  reports by sample, comparison, site time)
- ✅ `docs/QUICKSTART_FLOOR.md`, reports section of `docs/GETTING_STARTED.md`
- ☐ **On the real chassis:** none of the above has run on hardware. First:
  the heel-drop test with the sensors on a floor (does a drop beside a
  10 V/g sensor clip; is 20 s of settling enough before the first drop)
- ☐ A drop that clipped is still used by the heel-drop test: the card says
  so, the test does not leave it out
- Not carried over, wireless only: `battery`, `compare` (against a
  SensorConnect export), node settings

Changes this needed in viblog (small, all optional for a source):
`acquisition.sim.specs_from_config`; `sessionfmt` completes the sensor table
from `snapshot["sensors"]`; `SweepSource.health_notes`; and a fix to
`compare_samples` (floor frequencies of a heel-drop test made in the same
session).

## Phase 1 — Hardware bench spike ☐ (needs cDAQ + NI-9234 + one IEPE sensor)

Mirrors viblog's `spike/` pattern: small scripts, each printing pass criteria,
findings recorded in HARDWARE_NOTES.

- ☐ 01: enumerate devices (`nidaqmx.system.System.local()`), module identity,
  verify chassis/module names vs NI MAX
- ☐ 02: rate ladder validation — request 2560/25600/51200 and off-ladder rates;
  confirm what DAQmx coerces (read back `task.timing.samp_clk_rate`)
- ☐ 03: drain benchmark — continuous accel task, poll `avail_samp_per_chan` +
  `read_many_sample` at ~100 ms cadence for 10 min at 51.2 kS/s × 4 ch;
  measure poll p95, buffer high-water, Parquet write cost; **verify zero
  overflow at max rate** (the wired analog of viblog's spike 03)
- ☐ 04: forced-overflow drill — stall reads deliberately; confirm error
  -200279 surfaces, task state afterward, and the recover-with-gap path
- ☐ 05: IEPE bias check — DC-coupled read per channel with sensor attached /
  detached / shorted; record bias voltages for the health classifier
- ☐ 06: TEDS probe — if sensors support TEDS, read sensitivity electronically
- ☐ 07: disconnect drill — pull USB mid-acquisition; document the exception,
  device re-enumeration time, task restart procedure
- ☐ Timing: log host-vs-timebase drift over an hour (expect ≤ ~50 ppm)

Exit: rates/throughput/overflow/IEPE behavior verified; NidaqSource design
assumptions confirmed or corrected in HARDWARE_NOTES.

## Phase 2 — NidaqSource + config (record mode) ◐ (code landed ahead of the hardware gate, sim-verified)

- ✅ Config schema (`source: nidaq`, chassis/modules/channels/sensor table) with
  validation (`config.py`): native-rate check (rejects off-ladder, names the
  coerced rate), sensitivity sanity, range-vs-threshold warning for 10 V/g
  sensors on ±5 V inputs, unique module indices
- ✅ `NidaqSource` (`nidaq_source.py`) implementing viblog's per-sample source
  protocol via an injectable `ReaderBackend` (`backends.py`: real `NidaqmxBackend`
  + hardware-free `SimBackend`): startup IEPE bias check → task build → drain →
  per-sample `SweepData`; sample index from the device's own cumulative counter
  (`total_acquired − avail`) → synthesized uint16 tick feeding the existing gap
  ledger; overflow → ledger gap + loud health flag (unit-tested deterministically)
- ✅ Device identity + sensor table + IEPE bias + requested/actual rate readback
  into session.json (verified in the sim run)
- ✅ `nidaq-viblog run` CLI (thin wrapper choosing source; `--simulate` /
  `--sim-nidaq` / real)
- ☐ **Bench validation (needs hardware): 30-min record session, tick ledger
  clean, `viblog review` renders.** This is the remaining phase-2 gate.
- **Field-usable wired logger pending only the bench validation above**

## Phase 3 — Monitor mode + trigger validation ◐ (works in sim; hardware drills ☐)

Expected ~free (all viblog code): monitor preset, metrics sink, trigger with
pre/post-roll event capture, runtime control. Work here is validation only:
- ☐ Bench drill: tap test → event captured across all modules; thresholds vs
  the ±0.5 g range of 10 V/g sensors documented
- ☐ Long soak (overnight): metrics-only monitor run, zero overflow, interval
  statistics reset on schedule

## Phase 4 — Live UI adaptation ☐

- ✅ Health cards (2026-12-12): no RSSI on a wired module; buffer overflows,
  clipped channels and IEPE bias state, through viblog's optional
  `health_notes` of a source. Not there: buffer fill %, drift
- ☐ Verify live raw + resetting-interval spectra in-browser against hardware

## Phase 5 — Profiles + reports ✅ inherited (viblog phase 6; sim-verified, wired-specific report fields ☐)

DG11 Ch. 6 / Ch. 3-4 profiles and matplotlib/DOCX reporting are planned as
viblog phase 6 and land there; this project inherits them through the
dependency. Only wired-specific report fields (sensor table, IEPE checks)
are added here.

## Phase 6 — Hardening ☐

- ☐ USB-disconnect auto-recovery (restart task, ledger gap, health event)
- ☐ Multi-day soak; disk budget check (51.2 kS/s × 4 ch ≈ 0.8 GB/h raw f32 —
  decide on float32 vs int32 counts, and whether software decimation to
  ~2.5 kS/s is wanted for long record-mode runs)
- ☐ Packaging + operator checklist (NI MAX naming, driver version pinning)

## Open questions for the owner (answer at coding-session kickoff)

1. **Chassis**: which cDAQ (USB 9171/9174/9178 vs Ethernet 9185/9188)? How many
   NI-9234 modules per kit?
2. **Sensor inventory**: PCB 393B05 (10 V/g, ±0.5 g) only, or mixed? TEDS-capable?
3. **Default rate**: 2560 S/s to match the NIH datasets, or higher? (Native
   ladder only; minimum native rate is ~1.65 kS/s — there is no 512 Hz on a
   9234 without software decimation.)
4. **Repo/remote**: GitHub repo name for this project; PR rights on hbk_viblog
   for the phase-0 upstream change.
5. Any need to run wireless + wired **simultaneously in one session** (two
   sources, one session dir)? Currently out of scope; say so if wanted, it
   affects the phase-0 runner change.
