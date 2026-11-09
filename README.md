# nidaq-viblog — wired vibration logging & monitoring (NI DAQ / NI-9234)

Logging and near-real-time processing for **IEPE accelerometers** (e.g. PCB
393B05) on an **NI-9234** C-Series module in a **cDAQ** chassis, driven through
nidaqmx-python, for:

- **Sensitive equipment evaluation** — AISC Design Guide 11 Chapter 6, generic VC
  curves and manufacturer criteria (velocity modality)
- **Traditional footfall evaluation** — DG11 Chapters 3/4 (acceleration modality)

This is the wired sibling of **viblog** (`C:\Temp\hbk_viblog-main\hbk_viblog-main`,
github.com/gpburdell/hbk_viblog). It has the same features and the same UI: record
and monitor modes, live web UI, runtime control, interactive review, DOCX report
and 1 s DG11/VC summary, evaluation profiles. **The only difference is how the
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
| `docs/GETTING_STARTED.md` | **Start here:** start the monitor on the chassis (sensor table, trigger, viewer) |
| `docs/ARCHITECTURE.md` | Reuse strategy, wireless→wired concept mapping, NidaqSource design |
| `docs/WORKPLAN.md` | Phased work plan and status |
| `docs/HARDWARE_NOTES.md` | NI-9234 / nidaqmx essentials (flagged where bench verification is required) |
| `spike/` | Phase 1 hardware bench-validation harness (run these first) |
| `src/nidaq_viblog/` | NI source, wired config schema, CLI |
| `viewer/` | Standalone real-time VC demo viewer (no session pipeline) |

## Quick start

```
uv sync
uv run pytest                                # 32 tests, no hardware needed

uv run nidaq-viblog init-config session.yaml # write a commented config template
uv run nidaq-viblog devices                  # enumerate NI-DAQmx devices
uv run nidaq-viblog run --config session.yaml --sim-nidaq --duration 10   # no hardware needed
uv run nidaq-viblog run --config session.yaml                             # live chassis
uv run nidaq-viblog serve                    # web UI at http://127.0.0.1:8080 (live + sessions)
uv run nidaq-viblog ctl status               # runtime control from a terminal
uv run nidaq-viblog review                   # interactive HTML review of the latest session
uv run nidaq-viblog review sessions/<dir>    # ...or any earlier session
uv run nidaq-viblog report                   # matplotlib/DOCX appendix + CSV tables
uv run nidaq-viblog summary                  # 1 s DG11 time history + VC percentiles (DOCX/PNG/CSV)
```

`--sim-nidaq` runs this project's NI source on a simulated chassis; `--simulate`
uses viblog's generic simulator instead (pipeline wiring proof).

Review, report and summary all take `--tz` and `--units`. Times default to the
**recording host's** wall clock and shift with `--tz America/Chicago`, `--tz utc`,
`--tz local` or a fixed offset such as `--tz -05:00`. Spectra default to **mips**
(µin/s RMS, with acceleration in in/s²); `--units metric` puts every plotted and
tabulated quantity in SI (µm/s, m/s²). The web UI takes the same choices as query
parameters: `/api/sessions/<name>/review?tz=America/Chicago&units=metric`.

Evaluation profiles (`profile:` in the config): `ch34-footfall` — DG11 Ch. 3/4,
peak-acceleration %g vs Table 4-1 limits (live panel, review panel, report
figure) alongside the spectra; `ch6-sensitive-equipment` — DG11 Ch. 6, velocity
modality with VC curves and optional predicted-V₃ overlay (Eq. 6-3 via
`ch6_prediction:`).

Modes: `record` (`bench.yaml`, full raw capture) and `monitor` (`monitor.yaml`,
windowed metrics + triggered raw capture around peak-acceleration exceedances —
long-term logging).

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
  cli.py           run / init-config / devices; serve, ctl, review, report and
                   summary are passed through to viblog unchanged
```

Updates to viblog (UI, DSP, reports) arrive here with no code change. If the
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
- **Live UI health card.** The node card is viblog's; on a wired module its RSSI
  field reads 0 dBm (there is no radio).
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
