# Plan: source and path tests on the NI source (hammer, force plate, operating runs)

Drafted 2026-12-15 on the office computer (no hardware). Branch to work on:
`site-characterization`, cut from `viblog-parity-and-bench-fixes` (07dc16c).

**Status, 2026-12-15 evening (office computer, simulated chassis only):**
steps 1 and 2 of section 4 are coded and tested (67 tests pass): channel
quantity, unit, role and position; force channels (IEPE hammer; NI-9237
bridge); a simulated hammer; `nidaq-viblog impacts`; the presets
`source_operating.yaml` and `source_impact.yaml`. **None of the DAQmx calls
for force or bridge channels has run on hardware.** Order agreed with the
owner: core functions, then the modal hammer, then the NI-9237 input last;
DAQExpress stays the fallback for recording.

This file is also the hand-off to the Claude session on the hardware computer:
read sections 4 to 6 first.

## 1. What the job needs, in general terms

A "source and path" job measures three kinds of record with one channel table:

| Kind | Excitation | What is wanted from it |
|---|---|---|
| ambient | none | background band levels, per sensor |
| operating | a machine running | band levels 1 Hz to about 2 kHz, VC rating 1 to 80 Hz, response-to-response ratios (machine body to slab, near to far) |
| impact | hammer or force plate on one channel | hits accepted or rejected on site; FRF and coherence per response; near-to-far ratio from the same hits |

Nothing in that list is specific to one site. The first job is 2026.6462
Anechoic (shaker beside a chamber); the next one may be a pump beside a
microscope with other sensors.

## 2. What nidaq-viblog does today, and what stops it

Works (simulated chassis; one module, three channels, 2048 S/s on the bench):
record mode with full raw capture, gap ledger, named samples with marks and
notes, live page with raw traces, spectrum, 1/3-octave centiles and VC curves,
clipping shown on the module card, sensor table with model, serial number,
axis, location and group, several modules in one DAQmx task.

Gaps for this kind of job:

1. **No force channel.** Every channel is built with `add_ai_accel_chan` in g
   (`backends.py`), and viblog treats every column as g.
2. **No hit check on site.** Phase 1 lost 24 of 30 hits at Location 2 to a
   clipped force channel, found afterwards. vibcore has `impact.compute_frf`
   (hit detection, clipped and double hits, H1, coherence); nothing here calls it.
3. **No record of what a sample is** (ambient, operating, impact; which tip;
   where the hit was) or of where a sensor is (distance from the source).
   Samples have only location, test name and note.
4. **Never run on hardware** with two modules, eight channels, or above
   2048 S/s. The job needs 5120 S/s (51200/10, native).
5. **Reports stop at 80 to 100 Hz** and know nothing of force, FRF or ratios
   between sensors (viblog `report.py`, `vc.band_velocity` in vibcore).

## 3. Design

Kept general: the config says what each channel measures and where; samples say
what kind of record they are; the analysis works from those two things.

### 3.1 Channel quantity (nidaq table)

```yaml
- physical: ai3
  quantity: force                  # acceleration (default) | force | voltage
  unit: lbf                        # g | lbf | N | V
  sensor: {model: "<hammer model>", sn: "", sensitivity_mv_per_unit: 0.98}
  iepe: true
  group: H                         # its own "sensor" on the live page
  role: excitation                 # excitation | response (default) | reference
```

- `sensitivity_mv_per_g` stays valid for acceleration channels.
- A force plate of load cells is on a third module, an **NI-9237** (bridge),
  in the same task:

  ```yaml
  - device: cDAQ1Mod3
    model: NI-9237
    channels:
      - physical: ai0
        quantity: force
        unit: lbf
        iepe: false
        bridge: {config: full, excitation_v: 10, nominal_ohm: 350,
                 rated_output_mv_per_v: 2.0, capacity: 1000}
        group: P                   # several load cells in one group are summed
  ```

  Built with `add_ai_force_bridge_two_point_lin_chan` (0 to rated output = 0
  to capacity). The values above are placeholders: take them from the plate's
  load-cell sheet.
- Range in the channel's unit is 5000 / sensitivity, as now.
- Backend: `add_ai_force_iepe_chan` for an IEPE force sensor. **To check on the
  bench** (section 5). Fallback that needs no new DAQmx call: an accel channel
  whose sensitivity is the mV/lbf value, so the stored number is lbf.
- The column is written to raw Parquet in its own unit. The unit, quantity and
  role go into the module snapshot, and from there into `session.json`
  (`sensors[].channels[].unit`).
- Sensors may also carry `position:` (free text) and `distance_ft:` with
  `distance_from:` (name of the reference point), written to `session.json`.

viblog is not changed in the first pass. Consequence, accepted for now: the
1 s log and the live VC and RMS panels compute nonsense for a force channel
(they assume g). It is its own group, so it does not mix into a sensor's
plots; the trigger is off in record mode. The proper fix is viblog's plan step
A7 (per-channel unit and quantity): skip non-acceleration channels in metrics,
trigger and the heel-drop test.

### 3.2 What a sample is

Sample fields today: location, test name, note. Convention added, with no
viblog change: the test name starts with the kind and, for impacts, the tip and
hit point.

```
ambient | operating: <condition> | impact: <tip> @ <point> | plate: @ <point>
```

`nidaq-viblog impacts` and the later report read the kind from that prefix.
Later (viblog): a `kind` field and a dropdown on the sample panel.

### 3.3 Hit check on site: `nidaq-viblog impacts`

```
nidaq-viblog impacts [session] [--sample s007] [--force H] [--min-force 50]
                     [--block 4] [--fmax 2000] [--min-coherence 0.8]
```

For the last sample (or the one named), from the raw Parquet through
`vibcore.io` and `vibcore.impact.compute_frf`:

- one line per hit: time, peak force, accepted, or rejected (force clipped,
  double hit, cut off by the end of the sample, **a response channel at its
  range**: the range comes from the sensor table);
- accepted count against the target (default 15);
- per response channel: the band where coherence is at least 0.8, and the peak
  response as a fraction of the sensor's range;
- one PNG per sample: force pulses, force spectrum (shows how far the tip
  reaches), FRF magnitude and coherence per response;
- exit text that says plainly: **repeat** or **enough**.

Works on a session being recorded (reads closed raw segments; use
`raw.segment_seconds: 10` in the presets so a sample is readable seconds after
Stop). A panel on the live page comes later, in viblog.

### 3.4 Rehearsal without hardware

`SimBackend` gets a force channel: a half-sine pulse of set peak and width every
`impact_every_s`, and the acceleration channels answer with the floor modes
scaled per channel (a near and a far sensor differ by a set ratio). The FRF is
then known in closed form, so `impacts` is tested against a known answer, and
a clipped and a double hit can be simulated.

### 3.5 Presets

- `source_operating.yaml`: two modules, eight acceleration channels, 5120 S/s,
  `project.type: equipment`, `raw_from_start: false`, 10 s raw segments.
- `source_impact.yaml`: the same with `ai3` of each module a force channel.

They are templates with placeholders for serial numbers and sensitivities, not
the Anechoic channel list. The job's own YAML files live with the job.

### 3.6 Analysis and report (after the visit, on real data)

`nidaq-viblog survey <session...> --out <folder>`, a module that depends only on
vibcore, so it also takes DAQExpress TDMS files:

1. Band levels per sensor and sample, 1 Hz to 2 kHz (velocity, acceleration,
   displacement), Leq, L2 and loudest 1 s; VC rating for 1 to 80 Hz.
2. Operating minus ambient on an energy basis, with the margin over ambient.
3. Ratio between two sensors per band in an operating sample (body to slab,
   near to far), with coherence.
4. Impact samples pooled per hit point and tip: FRF and coherence per response;
   near-to-far ratio from the same hits.
5. Prediction at a receiver: operating level at the near point, times the
   near-to-far ratio of the impact tests at the other place; compared with a
   measured far level where there is one (closure check).
6. Workbook and PDF.

Each step is first written here as a plain function over `vibcore.Recording`
and moves to vibcore when it has settled (section 7).

## 4. Who codes what, and when to commit

| Step | Where | Content | Commit |
|---|---|---|---|
| 1 | office computer | 3.1 config, backend, snapshot; 3.4 simulated force channel; 3.5 presets; tests | C1, push |
| 2 | office computer | 3.3 `impacts` with tests against the simulated floor | C2, push |
| 3 | hardware computer | pull; `uv sync`; bench checks of section 5; fix what the hardware shows | C3 "bench findings", push |
| 4 | hardware computer, on site | only fixes needed to keep recording; field notes into `docs/HARDWARE_NOTES.md` | C4 after the visit, push |
| 5 | either | 3.6 `survey` on the recorded sessions | C5 |

Rules for the hand-off:

- The office computer pushes C1 and C2 before the hardware computer starts.
  One writer at a time on the branch.
- `pyproject.toml` points at viblog by a relative path that differs between
  the two computers (and viblog points at vibcore the same way). **Do not
  commit a path that only works on one of them.** Check `uv sync` first thing
  on each computer; if the path is wrong, fix it locally and leave the change
  out of the commit, or switch both to the git source.
- Nothing is done to viblog or vibcore for steps 1 to 4. Wanted changes are
  listed in section 7.

## 5. Bench checks on the hardware computer (step 3)

In order. Each one stops the rest if it fails.

1. `uv run nidaq-viblog devices`: both NI-9234 modules in **one chassis**
   (channels of two separate one-slot chassis cannot share a sample clock in
   one task).
2. `source_operating.yaml`, eight channels, 5120 S/s, 10 minutes with the live
   page open: actual rate 5120.0, gaps 0, buffer overflows 0. (Not yet proven:
   the per-sample path at 8 x 5120 values a second.)
3. A sample started and stopped from the page; `nidaq-viblog samples` lists it;
   vibcore reads it (`vibflow run accel_to_vc` or a two-line script).
4. Force channel: does `add_ai_force_iepe_chan` build on the NI-9234 with the
   hammer's mV/lbf? If not, use the fallback of 3.1 and say so in the notes.
5. Hammer on a bench top beside one accelerometer, five hits:
   `nidaq-viblog impacts` lists five hits with plausible lbf; one deliberate
   hard hit is flagged as clipped; coherence is near 1 where the tip has force.
6. Last, the force plate on the NI-9237 (third module, `model: NI-9237`):
   - does the task build with NI-9234 and NI-9237 channels together, and at
     what rate does it run (`actual rate` in the run window)? The two modules
     have different internal clocks; DAQmx has to run both from one.
   - excitation voltage the module accepts for the plate's bridge resistance;
   - stand on the plate: the force reads your weight (a bridge is DC), sign
     positive downward (the hit check looks for positive peaks);
   - tap plate and a nearby accelerometer together and note the delay between
     the two kinds of module (their input filters differ). It shifts the FRF
     phase, not its magnitude or coherence.
   If any of this fails, leave the plate out: hammer tests do not depend on it.

Setting up on a computer whose network blocks uv's Python download: use an
installed Python, `uv sync --python 3.14` (set `UV_SYSTEM_CERTS=1` behind a
company proxy). The tests pass on 3.14.

**If check 2 or 3 fails and is not fixed in an hour, record the visit with
DAQExpress at 5120 S/s as in Phase 1.** vibcore reads those TDMS files and the
`survey` step takes them. The hit check on site is then lost: hit lightly and
watch the force trace.

## 6. Limits to tell the operator

- Force channel on the live page: raw trace only. Its VC, RMS and band plots
  mean nothing.
- viblog's own heel-drop panel finds floor modes from the response. On a slab
  on grade it will say none was found. With a force plate, record a
  `plate: @ <point>` sample and run `impacts --min-force` and a longer
  `--force-window`.
- A response channel that reached its range during a hit makes that hit
  useless for that channel. The card shows it in red; `impacts` rejects it.

## 7. Wanted in vibcore and viblog (not done here)

vibcore:

1. Band-level ratio between two channels (transmissibility, attenuation in dB
   per 1/3-octave band) with coherence and a margin-over-noise flag.
2. Run minus ambient per band as a function of its own, with the margin.
3. `vc.band_velocity` decimates to 256 Hz, so VC and the transfer estimate stop
   at about 100 Hz. Take the rate from fmax; band levels to 2 kHz in velocity,
   acceleration and displacement.
4. Impacts: thresholds in the channel's unit (the defaults assume lbf); reject
   a hit when a response is at its range; a preset for a force plate (pulse of
   50 to 150 ms, body weight on the plate before the drop); tip and hit point
   carried with each set; response-to-response ratio from the same hits.
5. Session reader: honour the unit and quantity of each channel in
   `session.json` (raw is assumed g); sensor sensitivity, position and distance
   in the sensor record.
6. Transfer estimate: cases named by sample and sensor, not by file stem; a
   second method, "level at the base times the path", beside method A.
7. Decay with distance: fit of the two models used in `Analysis/decay_rate.py`,
   with the spread when carried to a shorter distance.
8. Upper bound of the sound radiated by a floor from its band velocity
   (`Analysis/above80.py`).
9. Vector sum of the three axes of a sensor, per band.
10. Longer averaging below 4 Hz as an option for the loudest-second level.
11. Word output; a two-sample comparison of VC bands (today's is ESPA only).

viblog:

1. Step A7: per-channel unit and quantity; non-acceleration channels left out
   of metrics, trigger and the heel-drop test.
2. Sample `kind`, tip and hit point as fields, chosen on the sample panel.
3. A hit-check panel on the live page (the `impacts` result after each sample).
4. Sensor position and distance in the sensor table.
5. `compare_samples` refuses a sensor with more than one channel.
6. Report band spectra stop at 80 Hz (`RAW_BAND_FMAX_HZ`).
7. `pyproject.toml`: the vibcore path resolves to `C:\vibflow` from
   `C:\Temp\hbk_viblog`.
