# Quick start: floor vibration for occupant comfort (wired kit)

On-demand testing with three IEPE accelerometers on one NI-9234, the vertical
(z) axis judged against the AISC Design Guide 11 limit: a heel-drop test for
the floor's frequencies, then named samples (walking tests, people in the
room), then the reports. It is the procedure of viblog's
`docs/QUICKSTART_FLOOR.md` with the wireless nodes replaced by the chassis;
the live page, the heel-drop test, the samples and the reports are viblog's
own. Run every command from the repo folder
(`C:\Temp\nidaq-viblog-main\nidaq-viblog-main`) in PowerShell.

**Checked so far only on the simulated chassis** (`--sim-nidaq`, and the tests
in `tests/test_floor_parity.py`): heel-drop test, samples and marks, the live
page, both reports and the comparison of two samples. Not yet tried on the
real chassis with sensors on a floor.

## 1. Sensor table (once per set of sensors)

Nothing is stored on a wired sensor: the `nidaq:` table of `floor_human.yaml`
is the sensor configuration. For each connector (`ai0`, `ai1`, `ai2`):

| Key | What to put |
|---|---|
| `sensor.sn` | the serial number on the accelerometer (it is shown beside the sensor on the live page and in the reports) |
| `sensor.sensitivity_mv_per_g` | from the calibration sheet, in mV/g. A wrong value scales every result |
| `group` | the name of the sensor on the page and in the reports: A, B, C |
| `axis` | `z` for a vertical accelerometer |
| `location` | optional: where the sensor is, for the reports |

**Range.** The NI-9234 reads ±5 V, so a 10 V/g sensor (PCB 393B05) reads at
most **±0.5 g**. Walking on a floor is far below that. A heel drop right beside
the sensor may not be: the module's card on the live page then says
`ai0 clipped: reached its ±0.5 g range` in red, and the run window prints
`CLIPPED`. A drop that clipped is not a measurement of the floor: make it
again half a metre further from the sensor, or drop less hard.

**Rate.** `rate_hz: 2048` is a native NI-9234 rate and is plenty for floors.

## 2. Hardware

1. Plug in the chassis with the module seated and the three accelerometers
   connected. Check the driver sees it:
   ```
   uv run nidaq-viblog devices
   ```
2. Fix each accelerometer to the floor, upright (magnet base, wax or
   double-sided tape; not loose).

## 3. Config

`floor_human.yaml` is three vertical accelerometers A, B, C on `cDAQ1Mod1`.
Change `site:` to the name of the floor or project: sensor positions and the
floor frequencies found are kept under that name. If this computer's clock is
set to another time zone than the floor's, set `time_zone:` (see
`docs/GETTING_STARTED.md`, Reports). `project.occupancy` picks the DG11
Table 4-1 limit (offices and residences: 0.5 % g).

To rehearse the whole procedure without the hardware, on a simulated floor of
6.4, 9.1 and 14.7 Hz that is hit every 20 s:

```
uv run nidaq-viblog run --config floor_human.yaml --sim-nidaq
```

## 4. Start

Window 1, recording:
```
uv run nidaq-viblog run --config floor_human.yaml
```
Window 2, the live page:
```
uv run nidaq-viblog serve
```
Open http://127.0.0.1:8080.

The first 20 s after the start are discarded (`settle_s`): IEPE power comes
on and the sensors settle. The page shows nothing for that long. **Wait for
the traces before the first heel drop.** A good start: the run window prints a
`health` line with `OK`, `gaps=0` and `dropped=0`.

## 5. Check before you trust it

- The module card says **OK**, **missing 0**, **buffer overflows 0**, and
  nothing in red.
- Tap the floor beside each sensor in turn: the tap shows on that sensor first
  and largest. (An IEPE accelerometer is AC-coupled: it does not show gravity,
  so there is no ±1 g check as with the wireless nodes.)
- "ESPA against the limit": at rest the ESPA is the noise of the sensor and
  the module. A floor quieter than that cannot be measured.

## 6. Heel-drop test first: the floor's frequencies

The **heel-drop test** panel is the first on the page for this project type.

1. **Positions.** The table lists each sensor with its module number and
   serial number. To be sure which is which, **tap one**: the row of the one
   that moved most turns green. Click a row, then its point on the bay (rows A
   to C, columns 1 to 3, **B2 the centre**); then "heel drop". One sensor at
   the centre, next to the heel drop, reads the first mode; put another at a
   mid-edge or quarter point.
2. Leave the settings unless there is a reason: **3 drops, 2 s before, 10 s
   after**, trigger 0.5 % g, 2 to 30 Hz.
3. Press **Start heel-drop test** and stand still.
4. When the banner says **DROP NOW**: rise on your toes and drop onto your
   heels, once, then stand still while it counts down.
5. After the last drop the test stops by itself and writes its report.

It gives the first three frequencies with their damping, whether the drops
agree, and the walking paces whose harmonics fall on each frequency
(**metronome**, **use as test name**). Check the module card afterwards: if it
says a channel clipped, repeat the test (step 1 above, Range). The report is
`sessions\<session>\heeldrop\hd01\HeelDrop_<session>_hd01.docx`; write it
again with `uv run nidaq-viblog heeldrop`.

## 7. Take the measurements

For each test: type the **location** and **test name**, press **Start
sample**, do the test (**Mark now** names an instant inside it), press **Stop
sample**. Each is a sample of the session (`s001`, `s002`, ...). Between Stop
and the next Start no raw is written; the 1 s log (ESPA, RMS, bands) runs the
whole time.

## 8. Stop

Press **Ctrl+C** in window 1, then in window 2.

## 9. Afterwards

```
uv run nidaq-viblog samples      # what was taken, and when (site time)
uv run nidaq-viblog summary      # DG11 ESPA of the session and of each sample
uv run nidaq-viblog report       # appendix: band spectra of each sample, tables
```

Two samples side by side (a walk with a damper off and on):

```
uv run python -m viblog.compare_samples sessions\<session> s002 s003 --labels off on --bpm 108
```

The same as a workbook and a PDF from vibflow:

```
cd C:\Temp\vibflow
uv run vibflow run heel_drop --set test.path=<session folder> --out <folder>
uv run vibflow run logger_human --set session.path=<session folder> --out <folder>
uv run vibflow run logger_two_tests --set session.path=<session folder> --set compare.first=s002 --set compare.second=s003 --set compare.pace=108 --out <folder>
```

`docs/GETTING_STARTED.md` (Reports) says what each writes and where.

## If something is wrong

| What you see | What it means |
|---|---|
| Nothing on the page for 20 s after the start | The settle time. Wait |
| `aiN clipped: reached its ±0.5 g range` in red on the card | The motion was more than the sensor can read. Repeat that test further from the sensor; walking does not do this |
| `buffer overflows` above 0, `gaps=` rising | The computer fell behind and samples were lost (recorded as a gap). Close other heavy programs |
| The test never says "drop now" | The floor is not quiet enough for the trigger level: raise it, or wait |
| "No floor frequency found" | Nothing rang for half a second: right on a bench or a slab on the ground |
| One channel flat | Cable or sensor. Check the BNC, then the sensor |
