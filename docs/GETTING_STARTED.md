# Getting started — start the monitor

For a floor's comfort (heel-drop test, then named samples), start from
`docs/QUICKSTART_FLOOR.md` instead; the Reports section below applies to both.
For impact tests with the hammer or the heel-drop plate (FRF), start from
`docs/GETTING_STARTED_FRF.md`.

Run all commands from the repo folder (`C:\Temp\nidaq-viblog-main\nidaq-viblog-main`)
in PowerShell. First time on a machine: `uv sync` (needs the viblog checkout at
the path in `pyproject.toml`), and install the NI-DAQmx runtime if
`nidaq-viblog devices` asks for it (`python -m nidaqmx installdriver`).

## 1. Hardware check

1. Plug in the cDAQ chassis (USB or Ethernet) with the NI-9234 module seated and
   the accelerometers connected.
2. Confirm the driver sees it:
   ```
   uv run nidaq-viblog devices
   ```
   You should see the chassis and the module, e.g. `cDAQ1Mod1  NI 9234`. The names
   come from **NI MAX**. If nothing is listed, check the cable and NI MAX. No
   software fix will help.

## 2. Configure the accelerometers

Unlike the wireless kit, nothing is stored on the sensors: the `nidaq:` table in
`monitor.yaml` is the sensor configuration. Edit it to match what is plugged in:

```yaml
nidaq:
  chassis: cDAQ1
  rate_hz: 2048                    # native NI-9234 rate only: 51200/n
  bias_check: false                # not possible on the NI-9234
  settle_s: 20                     # seconds discarded after start (IEPE settling)
  modules:
    - device: cDAQ1Mod1            # module name from NI MAX
      channels:
        - physical: ai0            # the BNC the sensor is plugged into
          sensor: {model: triaxial IEPE (test), sn: "", sensitivity_mv_per_g: 1022.5281}
          iepe: true
          excitation_a: 0.002
          coupling: ac
          orientation: "x"
```

- **Sensitivity** comes from the sensor's calibration sheet, in **mV/g**. A wrong
  value scales every result. The load step refuses an IEPE channel without one.
- **Range.** The NI-9234 input is ±5 V, so a sensor clips at 5000 / sensitivity g
  (±4.9 g for the ~1 V/g test triaxial, ±0.5 g for a 10 V/g PCB 393B05). The
  range is passed to DAQmx per channel. The config warns if the trigger threshold is
  close to that.
- **Rate** must be on the NI-9234 ladder (2048, 2560, 3200, 5120, 12800, 25600, 51200 …).
  An off-ladder rate is rejected with the rate the driver would have used.
- **More than one sensor:** give every channel a `group:` label, e.g. `A` for the
  first triaxial and `B` for the second (a group may span modules, e.g. ai3 on
  module 1 plus ai0/ai1 on module 2). The viewer then shows a **sensor** selector
  and one sensor at a time. With one sensor, leave `group:` out and the view is
  unchanged. Note the cDAQ-9171 holds a single module (4 channels); more than
  four channels needs a multi-slot chassis such as a cDAQ-9174/9178.
- **Which sensor is which.** `group:` is the sensor's name (A, B, C) on the live
  page, in the heel-drop test and in the reports; `sensor.sn` its serial number
  there. `axis: x | y | z` says what a channel measures where the orientation
  note does not, and `location:` where the sensor is. All of it is written to
  `session.json` (`sensors`).
- **More than one module:** repeat the `- device:` block. Each module appears as
  one "node" (address 1, 2, … in order) in the UI and reports.

| Module | Channel | Sensor | Sensitivity |
|---|---|---|---|
| cDAQ1Mod1 | ai0 / ai1 / ai2 | triaxial IEPE, test (x, y, z) | 1022.5281 / 939.7713 / 1083.3009 mV/g |
| (later) | | PCB 393B05 | 10000 mV/g each — update the table when it is installed |

- **Settle time.** When IEPE power comes on, the sensor output swings and takes
  time to settle (the test triaxial's x axis starts at −0.3 g and needs ~15 s).
  `settle_s` discards that much data at the start of every run, so it never
  reaches the files or the trigger. `--duration` includes the settle time.

## 3. Set the trigger before you start

`trigger.threshold_g` in `monitor.yaml` is **0.005 g**. If the site background is
higher than that, the trigger fires within seconds and stays open. Before
starting, choose one:

- Raise `threshold_g` above the background, to the level you actually want to
  capture. **Or**
- Set `trigger.enabled: false` if you only want metrics plus raw recording that
  you switch on yourself.

You can also change the threshold while the monitor runs, in the viewer or with
`uv run nidaq-viblog ctl set --threshold-g 0.05`. That change applies only to the
current run. The next start reads the file again.

## 4. Start (two PowerShell windows)

Window 1, acquisition:
```
uv run nidaq-viblog run --config monitor.yaml
```
Window 2, viewer:
```
uv run nidaq-viblog serve --port 8081
```
Open **http://127.0.0.1:8081**. If you see error 10013, the port is in use: pick
another number.

**Healthy start:** the log says `Discarding the first 20.0 s after start`, the
first health line shows `SILENT` (still settling — normal), then the run window
prints lines like `health | n1:OK 2060sw/s ... gaps=0 ... dropped=0`. (The
sw/s figure jitters a little around 2048 because the cDAQ delivers data in
bursts; the recorded data is exactly 2048 S/s.)

The live spectra show percentile statistics (Max/L1/L10/L50/L90) that
accumulate over the selected interval. **Starting continuous raw resets them**, so
they describe exactly the recorded stretch; the **Reset statistics** button (or
`uv run nidaq-viblog ctl reset`) restarts them at any time. Each reset is noted in
the session journal.

Continuous raw recording is **off** at start in monitor mode. Turn it on and off
from the viewer, and add a note so it's clear later why raw was recorded. The
1-second DG11/VC summary is saved the whole time, whether raw is on or off.

To rehearse without hardware, add `--sim-nidaq` to the run command.

## 5. Stop

1. In the viewer, **turn raw off**. This writes the current raw segment to disk.
2. Press **Ctrl+C** in window 1. This stops cleanly and saves everything. Then
   press Ctrl+C in window 2.

If the run was started in the background, Ctrl+C does not reach it. The only way
to stop it is `taskkill /T /F`, which loses up to 5 minutes of metrics. Starting
it in its own window, as above, avoids this.

## 6. Reports

```
uv run nidaq-viblog summary      # DG11 time history + VC percentiles (latest session)
uv run nidaq-viblog report       # full appendix: raw envelope, spectra, tables
uv run nidaq-viblog review       # interactive HTML
uv run nidaq-viblog samples      # the samples and heel-drop tests of every session
uv run nidaq-viblog heeldrop     # a heel-drop test's report, written again
```
Output goes into the session folder under `sessions\`. `summary`, `report` and
`review` take `--units metric` and `--tz`. These are viblog's commands; its
`docs/GETTING_STARTED.md` (section 6) describes them in full. In short:

**Sessions and samples.** A session is one run of `nidaq-viblog run`: one
folder under `sessions\`. Everything recorded between Start sample and Stop on
the live page is a sample of it (`s001`, `s002`, ...), with the location, test
name and note typed there. Samples are not separate files: the raw data is in
`raw\node_<module>\seg_*.parquet`, and every program takes a sample by its
number. `uv run nidaq-viblog samples` lists them with their start and finish.

**Clock times.** Data is stored in UTC. Reports, the samples list and the live
page show the site's time if the config names its zone, else this computer's:

```
time_zone: America/Denver
```

For a session recorded without it, give `--tz America/Denver` to each command.

**Reports by sample.** `summary` lists the samples and gives the ESPA of each
by itself (max and when, L1, L10, L50) with a time history a sample, the
largest second circled and timed. `report` gives the one-third octave band
spectra of each sample by itself, made from its raw data with band filters,
ahead of those of the whole session. Read a test from its own figures: a
session holds tests of different kinds.

**Two samples side by side** (before and after a change to the floor):

```
uv run python -m viblog.compare_samples sessions\<session> s003 s004 --labels off on --bpm 108
```

It writes `<session>\compare_s003_s004\`: a Word document with the ESPA levels,
the RMS at the harmonics of the walking pace and at the floor's frequencies
(from the session's heel-drop test), the vibration dose values, and both time
histories.

**vibflow** reads the sessions of this kit as it reads viblog's: `heel_drop`,
`logger_human`, `logger_two_tests` and `logger_check` (see the vibflow README).

## Troubleshooting

| Symptom | Meaning / fix |
|---|---|
| `could not import nidaqmx` / driver error | NI-DAQmx runtime missing: `python -m nidaqmx installdriver`, then reboot. |
| `rate_hz=… is not a native NI-9234 rate` | Pick a rate of 51200/n (e.g. 2560, 12800, 25600). |
| `aiN clipped: reached its ±… g range` in red on the module card, `CLIPPED` in the run window | The motion exceeded what the sensor can read on the ±5 V input (±0.5 g for a 10 V/g sensor). What was recorded there is cut off. Use a less sensitive sensor, or move away from the source. |
| One channel flat (rms ≈ 0) or stuck near its range | Cable or sensor fault on that channel. Check the BNC, then the sensor. (The NI-9234 cannot run an IEPE bias check, so there is no automatic open/short warning.) |
| `DAQmx_AI_Min` / `-200077` at start | A channel's sensitivity in the YAML gives a range the ±5 V input can't represent; check the mV/g value. |
| `DAQmx buffer OVERFLOW` and `gaps=` rising | The host fell behind and samples were lost (recorded as a gap). Close other heavy programs; lower `rate_hz` if it persists. |
| Device error mid-run | USB unplugged or chassis lost power. Reconnect and start a new run. (Automatic recovery is not built yet — WORKPLAN phase 6.) |
| `event_open: true` right after start | Trigger threshold is below the background level. See step 3. |
| `dropped=` keeps rising | Processing can't keep up. Raw recording is unaffected, but metrics and the summary will have gaps. |
