# Setups: the sensor table and field notes of each arrangement

A job uses several arrangements of sensors: another accelerometer on the far
point, the hammer in place of the plate. Each one is a **setup**: a file in the
folder `setups`, filled in on a form, that the recording is started with.

```
uv run nidaq-viblog serve --port 8081          (http://127.0.0.1:8081/setup)
```

The form is on the same local service as the live page; **Setup** in its
header opens it in a tab of its own. It does not start or stop a recording and does not touch the
chassis: asking NI-DAQmx which modules are there works beside a run.

## What is entered

- **This setup**: its name (the file name), the site or job, the sample rate,
  the chassis and its modules. **Read the chassis** fills in the chassis and
  the modules from NI-DAQmx.
- **Sensors**, one row each: label (N, F, H, P), model, serial number, the
  input of each axis and its sensitivity from the calibration sheet (mV per g;
  mV per lbf or N for the hammer; the bridge numbers for the plate), the point
  it sits at and a note of where that is.
  A sensor not ticked **in use** stays in the file with its numbers and is left
  out of the recording: untick the one taken off and tick the one put on.
- **Field notes**: the points, by the names they are marked with on the floor.
  For each: what is done there (accelerometer, hammer hits, heel drops), where
  it is, a note. The last column is the sample name to type on the live page
  (`impact: <tip> @ H1`, `plate: @ D1`). Below them, general notes.

## Changing from one setup to the next

1. Stop the recording (Ctrl+C in its window). Only one program can hold the
   chassis.
2. Move the sensors. On the form: open the setup to start from, change the
   rows, give it a new name, **Save**. The page shows the command:
   ```
   uv run nidaq-viblog run --config setups/<name>.yaml
   ```
3. Start the recording with that command.
4. **Confirm against the chassis and the recording**:
   - every module the setup names is connected and of the type it says;
   - channel by channel, the recording that is running was started with what
     the form says (label, axis, model, serial number, sensitivity, IEPE,
     position, bridge numbers) — any difference is listed;
   - the signal of each channel over the last 2 s. Tap each sensor, or step on
     the plate, and watch for its row to answer: that is the check that each
     cable is on the input the setup says.

**Check** says what is wrong with a setup without saving it, with the same
loader the recording uses. A setup with errors is not saved.

Setup files can also be written by hand, away from the chassis, and checked
with `uv run nidaq-viblog check-setup`: `docs/WRITING_SETUPS.md`.

## Where things are kept

- `setups/<name>.yaml` is a complete run configuration. The form writes the
  whole file at each save: comments typed into it by hand are lost. The run
  configurations in the job's folder itself (`source_impact.yaml`,
  `bench_frf.yaml` ...) are offered as presets to start a setup from and are
  never written to.
- `setup:` at the end of the file holds the field notes and the sensors on
  file but not in use. The recording does not read it.
- Each session folder gets `setup.yaml`: the file the recording was started
  with, field notes and all. Notes saved on the form while that recording runs
  are put beside it as `setup_edited.yaml`. The sensor facts themselves are in
  `session.json`, as before.

## Limits

- A change to the sensor table takes effect at the next start of the
  recording. The form says so when a save differs from what is running.
- Four inputs are offered per module (NI 9234 and NI 9237).
- What the form does not show (project type, processing, raw segment length,
  control port) is taken from the preset the setup was started from and kept
  as it is; a setup started empty gets the values of the bench set
  (5120 S/s, samples on demand, 10 s raw segments).
