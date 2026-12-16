# Getting started: impact tests with the hammer and the heel-drop plate

From an empty table to a frequency response (FRF) of a floor: connect the
chassis, say which sensor is on which input, record sets of hammer hits or
heel drops, and read the check of each set before moving on.

For long-term monitoring see `docs/GETTING_STARTED.md`; for a floor's comfort
without a measured force, `docs/QUICKSTART_FLOOR.md`.

## How it fits together

Two programs run, each in its own PowerShell window, both from the repository
folder (`C:\Temp\nidaq-viblog-main\nidaq-viblog-main`):

| Window | Command | What it is |
|---|---|---|
| 1 | `uv run nidaq-viblog serve --port 8081` | the pages in the browser. It can stay up all day. |
| 2 | `uv run nidaq-viblog run --config setups\<name>.yaml` | **the recording**. It holds the chassis. One per setup: stop it and start it again when the sensors change. |

The pages, at `http://127.0.0.1:8081`:

| Page | For |
|---|---|
| **Live page** (`/`) | the signals as they come in, the health of each module, samples by hand |
| **Setup** (`/setup`) | the sensor table and field notes of each arrangement; confirming them against the chassis |
| **Impact test** (`/impact`) | a set of hits or heel drops: start, stop, and the check with the FRF |

**Setup ↗** and **Impact test ↗** in the header of the live page open the
other two in tabs of their own.

Words used below: a **setup** is one arrangement of sensors, kept as a file in
`setups\`. A **session** is one run of the recording, one folder under
`sessions\`. A **sample** is a stretch of a session that is kept as raw data,
between Start and Stop: one set of hits is one sample (`s001`, `s002` ...).

### The rule that holds it together: one recording, one setup

The recording reads the setup file **once, when it starts**. From then until
Ctrl+C it records with that sensor table, whatever is changed on the form or
on the floor. So:

| You want to | Do |
|---|---|
| Use another setup (other sensors, other inputs, hammer instead of plate) | Stop the recording. Move the sensors. Start it with that setup's file. A new session folder. |
| Take another sample with the same sensors in the same places | Nothing to restart. Start sample again. |
| Add to the field notes (where a point is, what was seen) | Edit and **Save** on the setup page, recording running or not. The notes also go into the running session, as `setup_edited.yaml`. |
| Correct a sensor row (serial number, sensitivity, input, position) | Edit and **Save**, then **stop and start the recording**. Until then the recording, and what the session says of itself, are as before. The setup page says so when a save differs from what is running. |

A day of several setups is: start, confirm, record samples, stop; next setup,
start, confirm, record, stop. The pages (window 1) stay up throughout.

**The trap.** Moving a sensor or a cable while the recording runs. The data is
then recorded under the old arrangement's names and sensitivities, the session
says the old arrangement, and nothing can detect it afterwards. Stop first.

The setup page is an editor, and meant to be used at the site: every setup
prepared beforehand has distances and serial numbers to fill in once the
sensors are down. Do that **before** starting the recording of that setup, so
that the session is started with the right table.

## 1. Once on a computer

1. The three checkouts sit side by side, because each finds the next by a
   relative path:
   ```
   C:\Temp\nidaq-viblog-main\nidaq-viblog-main     (this repository)
   C:\Temp\hbk_viblog-main\hbk_viblog-main         (viblog, branch vibcore)
   C:\Temp\vibflow\packages\vibcore                (vibcore)
   ```
2. In the repository folder:
   ```
   uv sync
   ```
3. The NI-DAQmx driver must be installed (NI's installer, or
   `uv run python -m nidaqmx installdriver`, then restart the computer).
4. Optional, no hardware needed, about two and a half minutes:
   ```
   uv run pytest
   ```

## 2. Connect and check the chassis

1. Chassis on USB and powered. Accelerometers and the hammer on the NI 9234
   modules (BNC), the heel-drop plate on the NI 9237.
2. Ask the driver what it sees:
   ```
   uv run nidaq-viblog devices
   ```
   It lists the chassis and each module with its type and serial number, for
   example `cDAQ2Mod1  NI 9234`. These names go in the setup. If nothing is
   listed, look at the cable, the power and NI MAX; nothing in this
   application can fix that.

Only one program can hold the chassis. Close NI MAX test panels and any other
recording before starting one.

## 3. Start the pages

Window 1:
```
uv run nidaq-viblog serve --port 8081
```
It prints the three addresses. Open `http://127.0.0.1:8081`. If the port is
taken (error 10013), give another number.

## 4. The setup: which sensor is on which input

Open **Setup ↗**. Either open a setup that is already there (the list at the
top; also the files written beforehand, see `docs/WRITING_SETUPS.md`), or make
one:

1. **Open** the setup or preset nearest to what is connected, or **New,
   empty**.
2. **This setup**: a name (it becomes the file name: letters, digits, `_`, `-`),
   the site or job, the rate (5120). **Read the chassis** fills in the chassis
   and its modules.
3. **Sensors**, one row each: label (N, F, H, P), model, serial number, the
   input of each axis and its sensitivity from the calibration sheet. Untick
   **in use** on a sensor that is not connected; it stays on file.
4. **Field notes**: the points as they are marked on the floor (H1 for a
   hammer point, D1 for a heel-drop point, A1 for an accelerometer), where
   each is, and general notes.
5. **Check**, then **Save**. The page shows the command for window 2.

A wrong sensitivity scales every result of the session, and nothing can
detect it. Read each one against the sheet.

To check setup files without the chassis, at any time:
```
uv run nidaq-viblog check-setup
```

## 5. Start the recording

Window 2, with the command the form gave:
```
uv run nidaq-viblog run --config setups\<name>.yaml
```

The first 20 s are thrown away while the sensors settle. In the window the
health line reads `SILENT`, then `OK` for every module with a rate near
5120, `gaps=0` and `dropped=0`. On the live page each module's card turns to
OK. Wait for that before the first sample.

Nothing is kept as raw data yet: only samples are.

## 6. Confirm the setup against what is connected

On the setup page, **Confirm against the chassis and the recording**:

- every module the setup names is there, and of the type it says;
- the recording that is running was started with what the form shows, channel
  by channel. A difference is listed: the recording has to be started again
  with the saved setup for a change to count;
- the signal of each channel over the last 2 s. **Tap each accelerometer,
  tap the hammer tip, step on the plate, one at a time, and see its own row
  answer.** That is the only check that each cable is on the input the setup
  says.

## 7. Look at the live page

- **Raw trace** (tick it in the list of panels if it is not shown), with
  "all sensors, in one plot" chosen as the sensor: the accelerometers
  in g on one plot, the force channels on a plot of their own in lbf. Tap the
  floor: every accelerometer answers.
- The force is drawn as read: the plate shows the weight standing on it.
  **Zero force at the load now** makes the plot read 0 with that load on;
  **Show force as read** puts it back. Only the plot changes, never the
  recording.
- **Narrowband spectrum**: to 1000 Hz on a log axis at this rate; the range
  can be changed.
- A red "clipped" on a module's card means a sensor reached its range. The
  record is cut off there.

## 8. A set of hammer hits

Open **Impact test ↗**.

1. **Force from**: the hammer (H). **At point**: the point being hit (the
   hammer points of the field notes are offered). **Hammer tip**: the tip
   fitted.
2. **Hits wanted**: 15 is offered for the hammer. **Smallest hit**: 50 lbf.
3. **Start sample**. The sample is named `impact: <tip> @ <point>`.
4. Hit, **5 s apart**, and nobody moves between hits: the 4 s after each hit
   are analysed. The plot shows the force as it comes in and a rough count.
5. **Stop and check**. About 10 s later the result is there:
   - **enough** or **repeat**;
   - each hit: its peak force, accepted, or why not (double hit, force
     clipped, an accelerometer at its range, cut off by the end);
   - per accelerometer: the band in which the coherence holds, the largest
     response as a share of the sensor's range, and the peaks of the FRF with
     their damping;
   - plots: FRF magnitude, coherence, phase, displacement per force, the
     force pulses, the force spectrum. Acceleration per force climbs with
     frequency even when nothing resonates (a floor acting as a spring rises
     as frequency squared), so look for a mode in the other two: the phase
     passes through -90 degrees (axis up, force down), and displacement per
     force, level where the floor is a spring, stands up as a peak.
6. If it says repeat, or a peak you need lies outside the coherent band, take
   the set again (a new sample). Nothing is overwritten.

How to read the peaks and the damping: `docs/IMPACT_TEST.md`.

## 9. A set of heel drops on the plate

Same page, **Force from**: the plate (P).

1. The person steps on the plate and stands still. **Load on the plate now**
   shows their weight. Press **Zero with this load** (or type the weight):
   the plot then reads 0 with them standing.
2. **At point**: the heel-drop point. Hits wanted: 5 is offered.
3. **Start sample**. It is named `plate: @ <point>`.
4. Heel drops, 5 s apart, standing still between them, **staying on the plate
   until after Stop**.
5. **Stop and check**, and read it as for the hammer. Each drop is measured
   from the weight standing on the plate at that moment, whatever the plot was
   zeroed to. Stepping on or off during the sample is recognised and left out.

A heel drop puts force into the floor up to about 20 Hz; the hammer, a few
hundred Hz. Peaks above the reach of the force are not reported.

## 10. Changing the setup

1. If a sample is open, stop it on the page.
2. **Ctrl+C in window 2.** Wait for the summary lines (`Session: ...`, then a
   line a module with `0 missing`).
3. Move the sensors and cables.
4. On the setup page: **Open** the next setup (one prepared beforehand, or the
   one to start from under a new name). Put in what is now known: serial
   numbers, sensitivities, positions, distances. **Check**, **Save**.
5. Window 2: the command the form shows for that setup,
   `uv run nidaq-viblog run --config setups\<name>.yaml`. Wait for OK on every
   module.
6. **Confirm** again (step 6), with the tap test. The cables have just been
   moved: this is when one ends up on the wrong input.

Each start is a new session folder, with a copy of the setup it was started
with (`setup.yaml`). The folder is named by the time and the site, not by the
setup: the setup's name is in the session report (step 12).

A setup prepared beforehand can be checked at any time, recording running or
not: `uv run nidaq-viblog check-setup` says for every file in `setups\`
whether it can be run and prints its channel table.

## 11. Stopping

1. If a sample is open, stop it on the page first. A sample that is open when
   the recording stops may be cut short.
2. **Ctrl+C in window 2**, once. This stops cleanly: the last data is written
   and the session gets its stop record. Do not close the window instead, and
   do not end the program from Task Manager: the session is then left without
   a stop record, and its last sample can be missing from the lists.
3. Ctrl+C in window 1 when the pages are no longer needed. Leaving it running
   between setups is fine.

Before leaving a setup, look at its session once:
`uv run nidaq-viblog session-report` (step 12) writes one page with every
sample of it. A sample that is missing or empty shows there, while the sensors
are still in place.

## 12. What is on disk, and looking again later

```
sessions\<date>_<time>_<site>\
  setup.yaml                 the setup the session was started with
  session.json               sensors, modules, the samples
  raw\node_<n>\seg_*.parquet the raw data of the samples (n = module number)
  impacts\<sample>\          impacts.json, hits.csv, frf.csv, impacts.png
  export\                    samples written out as single files (below)
```

A **node** is a module of the chassis (node 1 = slot 1), there for the whole
session. A **sample** is not a folder: it is a start and a stop time in
`session.json`, and its data lies across the `seg_*` pieces of every node.

- The impact page lists the samples of the session at its foot: **Check** any
  of them again, with other settings if wanted. **Session** at the top opens
  an earlier session.
- From a terminal:
  ```
  uv run nidaq-viblog samples                     (every session and its samples)
  uv run nidaq-viblog impacts                     (check of the last sample)
  uv run nidaq-viblog impacts sessions\<session> --sample s003
  ```
- `frf.csv` holds magnitude, phase and coherence of every accelerometer, for
  work in other tools.

### Reports to open in a browser

- **The check of a set of hits.** Every check writes `impacts.html` into
  `<session>\impacts\<sample>\`: the verdict, the hits, each accelerometer's
  coherent band and FRF peaks, and the plots, as on the page. **Open
  this check as a report** under the result on the impact page opens it in a
  tab, to print or save. It needs `plotly.min.js`, which is written once into
  the session folder: hand over the session folder, or print the page to PDF.
- **The session.** **Session report** above the list of samples on the impact
  page, or
  ```
  uv run nidaq-viblog session-report                      (the last session)
  uv run nidaq-viblog session-report sessions\<session>
  ```
  writes `<session>\session_report.html`: when and with which setup the
  session was recorded, the modules, the sensor on every input (model, serial
  number, sensitivity, full scale, position), the field notes, and for every
  sample its name, clock time, the level of each channel, the time history,
  the narrowband spectrum of the accelerometers, and its hit check. It is one
  file with everything in it (about 5 MB and up), so it can be sent by itself.
  `--tz America/Denver` gives the times in another zone.

The same from vibflow, as a PDF and a workbook (time history and amplitude
spectrum of every sensor and sample, channel statistics), with the graph kept
in this repository:

```
cd C:\Temp\vibflow
uv run vibflow run C:\Temp\nidaq-viblog-main\nidaq-viblog-main\docs\vibflow_recipes\session_samples.json --set session.path=<session folder> --out <folder>
```

### Handing a sample to someone else, or to vibflow

```
uv run nidaq-viblog export                              (every sample of the last session)
uv run nidaq-viblog export sessions\<session> --sample s003,s004
uv run nidaq-viblog export sessions\<session> --format parquet     (or mat)
```

It writes, into `<session>\export\`, per sample:

- `<session>_<sample>.csv`: a time column in seconds, then every channel under
  its sensor's name and unit (`N-Z (g)`, `H (lbf)`), the force and the
  accelerometers in one file. About 0.6 MB a second of sample at 5120 S/s
  with eight channels; `--format parquet` is a sixth of that.
- `<session>_<sample>.txt`: the test name, the clock time, the rate, whether
  anything is missing, and for each column the sensor, model, serial number,
  sensitivity, full scale, input and position, with the field notes of the
  setup.

Values are as recorded. Nothing is filtered or zeroed: the plate column still
carries the weight standing on it. The session itself is not changed.

vibflow's `impact_frf` recipe takes such a file as it is
(`--set source.path=<the .csv>`); it cannot take the session folder, where the
force and the accelerometers are read as separate recordings. For a **hammer**
sample its hits and FRF peaks are the ones of the check here (bench,
2026-12-16). For a **plate** sample they are not: it does not measure a drop
from the standing weight, so it reads the drops about 4 % high and may leave a
good drop out. Use the `frf.csv` of the check here for the plate.

## If something is wrong

| What you see | What it is, what to do |
|---|---|
| `devices` lists nothing | cable, power, or the driver. Look in NI MAX. |
| The recording stops at start with a DAQmx error saying a resource is reserved or in use | another program holds the chassis: an earlier recording, NI MAX. Stop it. |
| `rate_hz=... is not a native NI-9234 rate` | use a rate of 51200/n: 5120, 10240, 12800, 25600. |
| The impact page says "no recording is running" | window 2 is not running, or was started with another control port. Earlier sessions can still be checked. |
| Confirm lists differences | the recording was started before the last save, or with another file. Stop it and start it with the command the form shows. |
| A channel does not answer in the tap test | cable or input. A row that stays flat: look at that cable and sensor. Another row answering: the cable is on another input than the setup says. |
| "clipped" on a card, or hits left out because an accelerometer was at its range | the sensor is too sensitive for that position or the hit too hard: hit less hard, a softer tip, or a less sensitive sensor there. |
| Most hits are "double hit" | the hammer bounced. Let it rebound freely; try another tip. |
| "NO HIT FOUND above 50 lbf" | the hits were below **Smallest hit**, or **Force from** is the other force channel. |
| The plate reads a weight where zero was expected, or the reverse | the plot's zero. **Show as read** shows what is recorded. |
| The result does not come after Stop | it needs the raw segment to be written: wait 10 s and press **Check** on the sample in the list. |
| `gaps=` or `dropped=` rising in window 2 | the computer is not keeping up. Close other programs. |

## Limits to know

- The pages do not start or stop the recording. Window 2 does.
- A change to the sensor table takes effect at the next start of the
  recording.
- The count shown while a sample is recorded is rough. The check after Stop
  decides.
- Checked at the bench with the hammer and the plate from recorded samples
  (`docs/HARDWARE_NOTES.md`, 2026-12-15). Still open there: the plate reads 1
  to 2 % high; the second triaxial and the hammer are at nominal
  sensitivities; the delay between the NI 9234 and NI 9237 has not been
  measured.
