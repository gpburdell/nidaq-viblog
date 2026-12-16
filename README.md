# nidaq-viblog — wired vibration logging & monitoring (NI DAQ / NI-9234)

Logging and near-real-time processing for **IEPE accelerometers** (e.g. PCB
393B05) on an **NI-9234** C-Series module in a **cDAQ** chassis, driven through
nidaqmx-python, for:

- **Sensitive equipment evaluation** — AISC Design Guide 11 Chapter 6, generic VC
  curves and manufacturer criteria (velocity modality)
- **Occupant comfort (human annoyance)** — DG11 Chapters 3/4: a heel-drop test
  for the floor's frequencies, named samples, the DG11 ESPA against the Table
  4-1 limit, reports by sample and two samples side by side

This is the wired sibling of **viblog** (`C:\Temp\hbk_viblog-main\hbk_viblog-main`,
github.com/gpburdell/hbk_viblog). It has the same features and the same UI: record
and monitor modes, project types, live web UI with the heel-drop test and
samples, runtime control, interactive review, DOCX reports by sample, the 1 s
DG11/VC summary, site time zone. **The only difference is how the
accelerometers are configured.** viblog reads G-Link node config back from
EEPROM (set in SensorConnect). Here the `nidaq:` table in the session YAML *is*
the sensor configuration: physical channel, sensitivity, IEPE, coupling and
orientation.

## Core principles

1. **Logging is the critical path.** In *record* mode the entire raw dataset is
   written to disk; processing is secondary and queued. Nothing in the live/processing
   path may jeopardize capture.
2. **Two modes, one pipeline.** *Record* (short-term measurement, full raw capture)
   and *monitor* (long-term, windowed metrics only + trigger-based raw capture) are
   sink presets over the same acquisition core.
3. **Configure sensors in the YAML; acquire here.** The `nidaq:` table declares the
   chassis, a native NI-9234 rate, and per channel: sensor model/SN/sensitivity,
   IEPE excitation, coupling, orientation. It is validated at load time (off-ladder
   rate, missing sensitivity, trigger threshold vs. sensor range) and recorded in
   session metadata together with the device identity and the actual rate.
4. **Prove completeness.** Per-module sample-counter gap ledger (a DAQmx buffer
   overflow becomes a recorded gap) and buffer watermarks
   are first-class outputs, live and persisted.

## Layout

| Path | Contents |
|---|---|
| `docs/GETTING_STARTED_FRF.md` | **Start here for impact tests:** hammer or heel-drop plate, from the chassis check to the FRF of each set of hits |
| `docs/WRITING_SETUPS.md` | How to write a setup file (which sensor on which input, field notes), key by key, with the rules, the kit's numbers and examples in `docs/setup_examples/` |
| `docs/SETUPS.md`, `docs/IMPACT_TEST.md` | The setup form and the impact test page |
| `docs/NOTE_HEEL_DROP_FRF_20261215.md` | A worked reading of a heel-drop FRF: why it slopes up (the floor as a spring), where the modes are, plate against hammer |
| `docs/GETTING_STARTED.md` | **Start here for monitoring:** start the monitor on the chassis (sensor table, trigger, viewer), and the reports |
| `docs/QUICKSTART_FLOOR.md` | A floor's comfort: heel-drop test, samples, reports (`floor_human.yaml`) |
| `docs/ARCHITECTURE.md` | Reuse strategy, wireless→wired concept mapping, NidaqSource design |
| `docs/WORKPLAN.md` | Phased work plan and status |
| `docs/HARDWARE_NOTES.md` | NI-9234 / nidaqmx essentials (flagged where bench verification is required) |
| `spike/` | Phase 1 hardware bench-validation harness (run these first) |
| `src/nidaq_viblog/` | NI source, wired config schema, CLI |
| `viewer/` | Standalone real-time VC demo viewer (no session pipeline) |

## Quick start

```
uv sync
uv run pytest                                # no hardware needed (about 2.5 minutes)

uv run nidaq-viblog init-config session.yaml # write a commented config template
uv run nidaq-viblog devices                  # enumerate NI-DAQmx devices
uv run nidaq-viblog run --config session.yaml --sim-nidaq --duration 10   # no hardware needed
uv run nidaq-viblog run --config session.yaml                             # live chassis
uv run nidaq-viblog serve                    # web UI at http://127.0.0.1:8080 (live + sessions)
                                             # and the setup form at /setup: the sensor table and
                                             # field notes of each setup (docs/SETUPS.md), and the
                                             # referenced impact test at /impact: hammer or heel-drop
                                             # plate, FRF and coherence (docs/IMPACT_TEST.md)
uv run nidaq-viblog ctl status               # runtime control from a terminal
uv run nidaq-viblog review                   # interactive HTML review of the latest session
uv run nidaq-viblog review sessions/<dir>    # ...or any earlier session
uv run nidaq-viblog report                   # matplotlib/DOCX appendix + CSV tables
uv run nidaq-viblog summary                  # 1 s DG11 time history + VC percentiles (DOCX/PNG/CSV)
uv run nidaq-viblog samples                  # the samples and heel-drop tests of every session
uv run nidaq-viblog heeldrop                 # a heel-drop test's report, written again
uv run python -m viblog.compare_samples sessions/<dir> s003 s004   # two samples side by side
uv run nidaq-viblog impacts                  # hit check of the last impact sample (hammer, plate)
uv run nidaq-viblog session-report           # session_report.html: what a session holds, sensor
                                             # by sensor and sample by sample, with plots
uv run nidaq-viblog export                   # the samples of a session as single files: named
                                             # columns with units, and what each column is
uv run nidaq-viblog check-setup              # check the files in setups/ without the chassis
```

Source and path tests (a machine running, hammer or force-plate hits; force
channels, `source_operating.yaml`, `source_impact.yaml`):
`docs/SITE_CHARACTERIZATION_PLAN.md`.

`--sim-nidaq` runs this project's NI source on a simulated chassis; `--simulate`
uses viblog's generic simulator instead (pipeline wiring proof). Both take
their signal from `simulate.nodes` of the config, including a floor that rings
when hit, so the heel-drop test can be rehearsed (`floor_human.yaml`).

Review, report and summary all take `--tz` and `--units`. Times are the
**site's** where the config names its zone (`time_zone: America/Denver`), else
the recording host's wall clock, and shift with `--tz America/Chicago`, `--tz utc`,
`--tz local` or a fixed offset such as `--tz -05:00`. Spectra default to **mips**
(µin/s RMS, with acceleration in in/s²); `--units metric` puts every plotted and
tabulated quantity in SI (µm/s, m/s²). The web UI takes the same choices as query
parameters: `/api/sessions/<name>/review?tz=America/Chicago&units=metric`.

Project types (`project.type:` in the config; they choose the panels of the
live page and the limits): `human` — occupant comfort on demand: heel-drop
test, samples, the DG11 ESPA of every second against the Table 4-1 limit
(`floor_human.yaml`); `equipment` — DG11 Ch. 6, velocity with VC curves and
optional predicted-V₃ overlay (Eq. 6-3 via `ch6_prediction:`); `monitor-human`
— long-term monitoring for comfort; `basic` — raw samples, FFT and PSD. The
older `profile: ch34-footfall | ch6-sensitive-equipment` still works.

Modes: `record` (`bench.yaml`, `floor_human.yaml`: full raw capture) and
`monitor` (`monitor.yaml`, windowed metrics + triggered raw capture around
peak-acceleration exceedances — long-term logging).

## How it is built

viblog's acquisition protocol (`viblog.acquisition.types.SweepSource`) is
source-agnostic: everything downstream — Parquet sinks, session dirs, gap
ledger, streaming DSP, metrics, trigger engine, runtime control, live web UI,
review, report and summary — consumes that protocol. viblog is therefore a
**library dependency** (editable local path in `pyproject.toml`), not a copy, and
this repo contributes only the NI-specific parts:

```
src/nidaq_viblog/
  rates.py         NI-9234 native rate ladder (51200/n) + coercion prediction
  config.py        wired YAML → (viblog SessionConfig, NidaqConfig) + validation
  backends.py      ReaderBackend: NidaqmxBackend (real, lazy nidaqmx) + SimBackend
  nidaq_source.py  NidaqSource — viblog SweepSource over one DAQmx task
  htmlreport.py    impacts.html (a hit check as a page) and session_report.html
                   (what a session holds: setup, sensors, samples, plots)
  export.py        a sample as one file that stands on its own (csv, parquet, mat)
                   with a text file describing its columns
  setups.py        a setup (sensor table + field notes) as the form's document
                   and as the YAML a run takes; checks; comparison with the
                   chassis and with the recording that is running
  setup_page.py    viblog's service with the setup form added (/setup)
  impact_page.py   the referenced impact test (/impact): starts and stops a
                   sample, then shows the hit check of impacts.py with its FRF
  cli.py           run / init-config / devices / serve; ctl, review, report,
                   summary, samples and heeldrop are passed through to viblog
                   unchanged
```

Updates to viblog (UI, DSP, reports) arrive here with no code change. Three
things are kept level by tests rather than by hand: the commands passed
through (`tests/test_cli_parity.py`), the shared sections of the config
template (`tests/test_wired_extras.py`), and the floor workflow run through
this project's source (`tests/test_floor_parity.py`: sensor table, heel-drop
test, samples, reports by sample, two samples side by side, site time). If the
viblog checkout moves, update `[tool.uv.sources]` in `pyproject.toml` (or switch
to the git source noted there) and re-run `uv sync`.

Design notes worth knowing:

- **Overflow → gap with no special-casing.** The per-module sample index is the
  device's own cumulative counter (`total_acquired − avail`), so a DAQmx buffer
  overflow (-200279) jumps the index → the synthesized uint16 tick jumps → the
  existing tick ledger records the gap. Proven deterministically in tests.
- **Units.** Channels are configured in **g** (DAQmx applies the sensitivity), so
  raw Parquet, trigger thresholds and metrics mean exactly what they do in viblog.
  A 10 V/g sensor on the ±5 V input clips at ±0.5 g; the config warns when the
  trigger threshold approaches a sensor's range.
- **Sensor table.** What the `nidaq:` table says of each connector (model, serial
  number, axis, location, group) is written to the module's snapshot, and viblog
  completes `session.json`'s `sensors` from it: the heel-drop test, the reports
  and vibflow name sensors and show serial numbers from there.
- **Live UI health card.** The card is viblog's; a source says what it shows
  (`NidaqSource.health_notes`). A wired module shows no radio signal strength
  but its buffer overflows, any channel that reached its sensor's range
  ("clipped", in red: the input saturates there) and an IEPE bias that is not
  healthy.
- **Bench-verified (2026-11-09, cDAQ-9171 + NI-9234, triaxial IEPE at 2048 S/s):**
  zero gaps, exactly 2048 S/s with uniform spacing, review and summary built from
  the real session. See `docs/HARDWARE_NOTES.md` § Bench findings.

## Stack

Python 3.13 (uv-managed) · nidaqmx (needs the NI-DAQmx driver/runtime —
`python -m nidaqmx installdriver`) · viblog (numpy/scipy, polars + Parquet,
FastAPI + Plotly UI, matplotlib + python-docx reports).

Methodology (1 s Hann windows, 50 % overlap, percentile ladders Max/L1/L10/L50/L90,
ANSI S1.11 1/3-octave, √2 peak→RMS, VC curves with 8 Hz corner) is viblog's,
carried over from the validated NIH pipeline — whose wired datasets were 2560 S/s
IEPE recordings, a native NI-9234 rate (13.1072 MHz / 256 / 20).
