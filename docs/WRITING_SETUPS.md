# Writing setup files

This guide is for whoever writes the setup files of a job away from the test
computer: which sensor goes on which input in each arrangement, with its
numbers and the field notes. It is written to be handed to someone, or to an
assistant, who has not seen the application. For running a test, see
`docs/GETTING_STARTED_FRF.md`.

A **setup** is one arrangement of sensors, kept as one file:
`setups/<name>.yaml` in the repository folder. A recording is started with it:

```
uv run nidaq-viblog run --config setups/<name>.yaml
```

Nothing is stored on the sensors or the chassis. The file is the only record
of which sensor was on which input and what its sensitivity is, and every
result is scaled by it. A job has one file per arrangement: change a sensor,
move it to another input, or swap the hammer for the plate, and that is
another setup.

Three finished examples are in `docs/setup_examples/`. Start from the nearest:

| File | Arrangement |
|---|---|
| `hammer_near_far.yaml` | hammer; a triaxial beside the hit point and one far; the plate on file, not in use |
| `plate_near_far.yaml` | heel-drop plate; the same two triaxials; the hammer on file, not in use |
| `hammer_three_single_axis.yaml` | hammer; three single-axis accelerometers in a line |

## 1. The equipment

The test computer has one chassis. The names are the ones NI-DAQmx gives on
that computer (`uv run nidaq-viblog devices` prints them); on another computer
they may differ.

| Device | Module | Inputs | Takes |
|---|---|---|---|
| `cDAQ2Mod1` | NI 9234, slot 1 | `ai0` to `ai3` | IEPE sensors: accelerometers, the hammer |
| `cDAQ2Mod2` | NI 9234, slot 2 | `ai0` to `ai3` | IEPE sensors |
| `cDAQ2Mod3` | NI 9237, slot 3 | `ai0` to `ai3` | bridge sensors: the heel-drop plate |

So a setup has at most eight IEPE channels (a triaxial takes three, the hammer
one) and the plate. The chassis is `cDAQ2`. Its fourth slot is empty.

Sensors known so far, with the numbers in use:

| Sensor | Numbers | Standing |
|---|---|---|
| Triaxial IEPE accelerometer (the one on module 1 at the bench) | x 1022.5281, y 939.7713, z 1083.3009 mV/g | owner's values; z checked on a 1 g calibrator to 0.1 % |
| Second triaxial IEPE accelerometer | 1000 mV/g each axis | **nominal**: its sheet has not been entered |
| Modal hammer PCB 086D50 | 1 mV/lbf | **nominal**: its sheet has not been entered |
| Heel-drop plate (load cells summed into one full bridge) | `rated_output_mv_per_v: -2.1461`, `zero_mv_per_v: -0.0511`, `capacity: 1000`, 2.5 V | from one person of known weight; reads 1 to 2 % high; its real capacity and bridge resistance are not known |
| PCB 393B05 single-axis | 10000 mV/g nominal | not connected so far |

Model names, serial numbers and calibration values of the other
accelerometers have to come from the owner or the calibration sheets. Do not
make them up: a file with a nominal value must say so in its notes.

## 2. The file

A setup is a complete run configuration. It has four parts:

```yaml
site: lab_a                 # 1. the job
mode: record                #    ... and how the session is recorded (copy as is)
project: {type: equipment, vc: VC-A, raw_from_start: false}
output_dir: sessions
source: nidaq

nidaq:                      # 2. the sensor table: what the recording reads
  chassis: cDAQ2
  rate_hz: 5120
  bias_check: false
  settle_s: 20
  modules:
  - device: cDAQ2Mod1
    index: 1
    channels:
    - physical: ai0
      sensor: {model: triaxial IEPE, sn: '', sensitivity_mv_per_g: 1022.5281}
      iepe: true
      coupling: ac
      axis: x
      group: N
      position: A1
      location: "slab, 1 ft north of the hit point H1"
    # ... one entry per input in use

raw: {segment_seconds: 10}  # 3. processing and service settings (copy as is)
processing: {window_s: 1, hp_hz: 0.5, modalities: [accel, vel], bands: base 10}
ring_seconds: 60
control: {port: 47555}
poll_ms: 100
health_interval_s: 5

setup:                      # 4. field notes; the recording does not read this
  name: lab_a_hammer_1
  modules: [...]
  points: [...]
  notes: "..."
  unused: [...]
```

Parts 1 and 3 are the same in every setup of the job: copy them from an
example. The work is in parts 2 and 4.

### 2.1 The job (top of the file)

| Key | Value |
|---|---|
| `site` | the job or place, short and without spaces. Session folders are named `<date>_<time>_<site>`. Keep it the same for every setup of a job. |
| `time_zone` | optional, e.g. `America/Denver`. Give it when the site's zone is not the test computer's; reports and pages then show site time. |
| `mode`, `project`, `output_dir`, `source` | as in the examples. `raw_from_start: false` means nothing is written as raw data until a sample is started on a page. |

### 2.2 The sensor table (`nidaq:`)

| Key | Value |
|---|---|
| `chassis` | `cDAQ2` |
| `rate_hz` | samples per second, the same for every channel. It must be 51200/n (5120, 6400, 10240, 12800, 25600, 51200 ...). **5120** is the rate the job has been checked at with all three modules: 0.25 Hz lines in the FRF and a span to about 2000 Hz. |
| `bias_check` | `false` (the NI 9234 cannot do it) |
| `settle_s` | seconds thrown away after start while the IEPE sensors settle: `20` |
| `modules` | one entry per module **that has a sensor of this setup on it**. A module with nothing connected is left out here and listed under `setup.modules` only. |

A module:

| Key | Value |
|---|---|
| `device` | `cDAQ2Mod1`, `cDAQ2Mod2`, `cDAQ2Mod3` |
| `index` | the slot number (1, 2, 3). The recording calls the module "node 1, 2, 3" by this, in the files and the reports. Keep it equal to the slot in every setup, also when a module is left out, so that node 3 is the same module in every session. |
| `model` | `NI-9237` on the bridge module. Leave the key out for an NI 9234. |
| `channels` | one entry per input in use, `ai0` first |

A channel of an **accelerometer**:

| Key | Value |
|---|---|
| `physical` | the input: `ai0`, `ai1`, `ai2` or `ai3` |
| `sensor.model` | the model as on the sheet |
| `sensor.sn` | the serial number, in quotes (`'12345'`) |
| `sensor.sensitivity_mv_per_g` | mV per g of **this axis**, from the calibration sheet |
| `iepe` | `true` |
| `coupling` | `ac` |
| `axis` | `x`, `y` or `z`: the sensor's own axis that this input carries. One entry per axis for a triaxial; a single-axis sensor has one entry and still says its axis. The heel-drop test takes the `z` channel of a sensor as its vertical one, so mount the sensor with z up, or say in the notes that it is not. |
| `group` | the sensor's label: a short name such as `N` (near), `F` (far), `A`, `B`. The live page, the checks and the reports name the sensor by it, and a channel as `N-Z`. All axes of one sensor carry the same label, model and serial number. |
| `position` | the name of the point it sits at, as in `setup.points` (`A1`) |
| `location` | a sentence saying where that is |

The channel of the **hammer** (IEPE force, on an NI 9234):

```yaml
    - physical: ai3
      quantity: force
      unit: lbf                     # lbf or N
      sensor: {model: PCB 086D50, sn: '', sensitivity_mv_per_unit: 1}   # mV per lbf
      iepe: true
      coupling: ac
      group: H
```

Note the key: `sensitivity_mv_per_unit`, in mV per `unit`. With `unit: N` the
sensitivity is in mV per newton.

The channel of the **heel-drop plate** (on the NI 9237):

```yaml
  - device: cDAQ2Mod3
    index: 3
    model: NI-9237
    channels:
    - physical: ai0
      quantity: force
      unit: lbf
      sensor: {model: heel-drop plate, sn: ''}
      iepe: false
      bridge:
        config: full                # full | half | quarter
        excitation_v: 2.5
        nominal_ohm: 350
        rated_output_mv_per_v: -2.1461
        zero_mv_per_v: -0.0511
        capacity: 1000
      group: P
      position: D1
```

- `rated_output_mv_per_v` is the change in reading, in mV/V, from no load to
  `capacity`. It is negative here because this plate's reading falls under
  load; force then comes out positive.
- `zero_mv_per_v` is the reading of the empty plate, taken off so that it
  reads 0.
- `capacity` is in `unit` and is also the range of the channel.
- `excitation_v` stays at **2.5**. The module gives little power, and 2.5 V is
  what was approved for this plate. Do not write another value without the
  owner's word.
- A bridge channel has no `sensor.sensitivity...` and no `coupling`.

Other keys a channel may carry; they are kept through the form and written to
the session: `orientation` (a free note, e.g. `"x toward north"`),
`distance_ft` and `distance_from` (how far the point is from a reference
point), `role` (`response`, `reference`, `excitation`; force channels are
`excitation` by default, the rest `response`).

### 2.3 The field notes (`setup:`)

```yaml
setup:
  name: lab_a_hammer_1
  modules:
  - {device: cDAQ2Mod1, model: NI-9234, index: 1}
  - {device: cDAQ2Mod2, model: NI-9234, index: 2}
  - {device: cDAQ2Mod3, model: NI-9237, index: 3}
  points:
  - {name: H1, kind: hammer, where: "bay C-4 midspan, chalk cross", note: "medium tip"}
  - {name: D1, kind: heel drop, where: "same cross as H1", note: ""}
  - {name: A1, kind: accelerometer, where: "1 ft north of H1", note: "x toward north"}
  notes: "Free text: what the setup is for, what is nominal, what to watch."
  unused:
  - label: P
    kind: plate
    model: heel-drop plate
    sn: ''
    position: ''
    location: ''
    channels:
    - device: cDAQ2Mod3
      physical: ai0
      unit: lbf
      bridge: {config: full, excitation_v: 2.5, nominal_ohm: 350,
               rated_output_mv_per_v: -2.1461, zero_mv_per_v: -0.0511, capacity: 1000}
```

| Key | Value |
|---|---|
| `name` | the file name without `.yaml`: letters, digits, `_`, `.` and `-`, no spaces, at most 64 characters |
| `modules` | **every** module in the chassis, used in this setup or not, with `model` and `index` |
| `points` | the points marked on the floor. `name` is unique. `kind` is one of `accelerometer`, `hammer`, `heel drop`, `other`. `where` says where it is; `note` anything else. The impact page offers the `hammer` points for a hammer set and the `heel drop` points for a plate set, so a point used for both is listed once under each name (`H1`, `D1`). |
| `notes` | general notes of the setup |
| `unused` | sensors kept on file with their numbers and left out of the recording. The form shows them unticked, to be ticked when they are connected. Optional. |

An entry of `unused` is written the way the form holds a sensor, which is not
the way the sensor table is written: `label`, `kind` (`accelerometer`,
`hammer`, `plate`), `model`, `sn`, `position`, `location`, and `channels`, each
with `device`, `physical`, `axis` (accelerometers), `sensitivity` (mV per g,
or mV per `unit` for the hammer), `unit` (`g`, `lbf`, `N`) and, for the plate,
`bridge`.

## 3. Rules the check enforces

A file that breaks one of these is refused by the check, by the form and by
the recording:

- `site`, `chassis` and `rate_hz` are given; the rate is 51200/n.
- Every channel has a `group`, or none has. With a hammer or a plate there is
  always more than one sensor, so: every channel has one.
- An input (`device` + `physical`) appears once.
- A module appears once, and module `index` values differ.
- The axes of one sensor are `x`, `y`, `z`, each once; a sensor with more than
  one channel names the axis of each.
- An IEPE channel (accelerometer, hammer) has a sensitivity above zero.
- A force channel has `unit: lbf` or `N`.
- The plate is on the NI 9237 with a `bridge:` table (`excitation_v`,
  `nominal_ohm` and `capacity` above zero, `rated_output_mv_per_v` not zero)
  and `iepe: false`. An IEPE sensor is on an NI 9234. The NI 9237 module says
  `model: NI-9237`.
- Point names are unique, and each `kind` is one of the four.

It warns, and still runs, when: an accelerometer has neither `position` nor
`location`; a single-axis accelerometer has no `axis`; two sensors share a
label (the live page would show them as one); a sensitivity is outside 1 to
100000 mV/g; the NI 9237 is in the task (a standing reminder that the delay
between the two kinds of module has not been measured).

It cannot know whether a sensitivity is the right one for the sensor, or
whether the cable is on the input the file says. The first is checked against
the calibration sheet by whoever writes the file; the second on the test
computer, by tapping each sensor (section 6).

## 4. Choosing the accelerometer for a position

What the file fixes, for each accelerometer:

- **Range.** The NI 9234 input is ±5 V, so a channel reads to
  ±(5000 / sensitivity in mV/g) g: ±0.5 g at 10 V/g, ±5 g at 1 V/g, ±50 g at
  100 mV/g. Beyond that the record is cut off. The check prints the range of
  every channel.
- **Use of the range.** After each set of hits the impact check gives, per
  accelerometer, its largest response as a share of the range, and leaves out
  any hit in which an accelerometer reached its range. A sensitive sensor
  beside a hammer hit is the case to watch. How large the response is on this
  job's floors has not been measured: take a trial set first, read the share
  of the range, and change the sensor or the tip if it is near 100 %.
- **Small signals.** Far from the hit, or for ambient and walking records, the
  more sensitive sensor gives the cleaner record. The same check gives the
  band in which coherence holds for each accelerometer; a far sensor with a
  narrow band wants a more sensitive sensor, more hits or a harder hit.
- **Channels.** Eight IEPE inputs. The hammer takes one. Two triaxials and
  the hammer fill seven; three triaxials do not fit.
- **The force.** The hammer reaches a few hundred Hz with a soft tip (205 Hz
  at the bench); a heel drop on the plate reaches about 20 Hz. FRF peaks are
  read only as far as the force reaches.

When proposing the sensors of a setup, state for each position: the sensor
(model, serial number), the input, the sensitivity and where it came from, the
range it gives, and why that sensor is at that position.

## 5. Names

- **Setup file:** `<site>_<what>_<number>` or similar, e.g.
  `lab_a_hammer_1.yaml`, `lab_a_plate_1.yaml`. One file per arrangement.
  `setup.name` is the same as the file name.
- **Sensor labels:** one or two characters. Keep a sensor's label the same
  across the setups of a job if it stays in place, so results line up.
  `H` for the hammer and `P` for the plate are what the examples and the
  bench records use.
- **Points:** `H1, H2` for hammer points, `D1` for heel-drop points, `A1, A2`
  for accelerometer positions. They are the names chalked on the floor.
- **Samples** are named on the impact page from the point and the tip:
  `impact: <tip> @ <point>` (e.g. `impact: medium @ H1`) and `plate: @ <point>`
  (`plate: @ D1`). The hit check and the later analysis read the kind of test
  from that prefix. Tips offered: super soft, soft, medium, hard.

## 6. Checking a file

Without the chassis, on any computer with the repository:

```
uv run nidaq-viblog check-setup setups/lab_a_hammer_1.yaml
uv run nidaq-viblog check-setup                   (every file in setups/)
```

It prints the channel table the recording would have (input, sensor and axis,
model, serial number, sensitivity, range, position), the sensors on file and
not in use, the points and notes, then every error and warning, and ends with
`can be run` or `CANNOT BE RUN`. Read the table against the calibration
sheets: that is the check of the numbers.

To see the file run without the chassis (a simulated one; about 30 s; it
writes a session folder under `sessions/`, which can be deleted):

```
uv run nidaq-viblog run --config setups/lab_a_hammer_1.yaml --sim-nidaq --duration 30
```

On the test computer, with the chassis: start the recording with the file,
open **Setup** from the live page, open the setup, and press **Confirm
against the chassis and the recording**. It compares the file with the modules
that are connected and with the recording that is running, channel by channel,
and shows the signal of each channel: tap each sensor and see its own row
answer (`docs/SETUPS.md`).

## 7. Hand-written files and the form

The form at `/setup` reads and writes the same files.

- A file in `setups/` appears in the form's list. A file anywhere else does
  not (the examples in `docs/setup_examples/` are meant to be copied).
- **A save on the form writes the whole file again.** Comments typed by hand
  are lost, and the layout changes (one key per line). The contents are kept:
  the sensor table, the points, the notes, the unused sensors and the
  settings of parts 1 and 3.
- The form shows a sensor as the channels that share a label, a model and a
  serial number. Give the three axes of a triaxial the same three values, or
  the form shows three sensors.
- A change to a file takes effect at the next start of the recording. The
  session folder gets a copy of the file it was started with (`setup.yaml`).

## 8. What a recording keeps, for the reports

In `sessions/<date>_<time>_<site>/`:

| File | Holds |
|---|---|
| `setup.yaml` | the setup file the recording was started with, field notes included |
| `setup_edited.yaml` | the setup as saved on the form during the recording, where notes were added then |
| `session.json` | `config.source_path` (the file's path); `sensors` (label, model, serial, channels with node, input, axis, unit); `nodes[].snapshot.sensors.<ai>` (per input: model, sn, quantity, unit, role, sensitivity, range, group, axis, position, location, bridge); `samples` (id, start, stop, location, test name, note) |
| `samples.jsonl` | the samples as they were started and stopped |
| `raw/node_<index>/seg_*.parquet` | the raw data, in g and in the force unit, at `rate_hz` |
| `impacts/<sample>/` | the hit check of a sample: `impacts.json`, `hits.csv`, `frf.csv` (magnitude, phase and coherence per accelerometer), `impacts.png` |
| `export/` | made on request by `uv run nidaq-viblog export`: per sample one file with a time column and every channel under its sensor's name and unit (`N-Z (g)`, `H (lbf)`), and a text file saying what each column is. The simplest thing to read a sample from. |

`node` is the module's `index`. A report finds a channel by node and input
(`node 1, ai2`) and names it by label and axis (`N-Z`). The raw files
themselves carry no names or units (columns `t_ns`, `tick`, `ai0` ...), and a
sample is a time range in `session.json`, not a folder: read a sample through
`vibcore.io.read_samples` or from its exported file.

## 9. Before handing a setup over

- `check-setup` says `can be run`.
- Every sensitivity has been read against its sheet, axis by axis; any nominal
  value is named in `setup.notes`.
- Every accelerometer has a `position` that is a point in `setup.points`, and
  a `location`.
- The hit points have the kind the test needs (`hammer`, `heel drop`).
- `site` is the same as in the other setups of the job; `setup.name` is the
  file name.
- The file is in `setups/` of the repository on the test computer.

Open on this kit, to carry into the notes of a setup where it matters: the
plate reads 1 to 2 % high and its capacity is a working figure; the second
triaxial and the hammer are at nominal sensitivities; the delay between the
NI 9234 and NI 9237 has not been measured (`docs/HARDWARE_NOTES.md`,
2026-12-15).
