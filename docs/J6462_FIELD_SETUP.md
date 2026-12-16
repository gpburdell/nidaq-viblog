# Job 6462: field setup, step by step

For the visit of 2026-12-16. Five setup files are in `setups\`, one per
arrangement of sensors. This page says what each is for, what goes on which
input, and what to do in order. How the pages work in general:
`docs/GETTING_STARTED_FRF.md`.

## What the day has to produce

A shaker is to stand within about 5 ft of an existing chamber. Three results
answer whether that is acceptable:

1. **The source at the slab.** Floor vibration 12 in from an isolator foot of
   the shaker while it runs its test. (Setup 1)
2. **The path at the new position.** Of the motion 12 in from the planned foot
   position, how much arrives inside the chamber: hammer hits at the planned
   foot position, one accelerometer 12 in away, one in the chamber. (Setup 3)
3. **A check that 1 and 2 can be multiplied.** Hammer hits at the existing
   shaker, compared with what the running shaker gives at the same points.
   A work platform and steps stand around the shaker, so the hammer cannot
   reach the foot: the hits are made on clear floor (E, F, T) and read at the
   foot. (Setups 2 and 2b against Setup 1)

Level in the chamber = level at **N** with the shaker running (Setup 1) x
response at **C** / response at **N2** from the hammer (Setup 3).

That only holds if the geometry matches. **The near accelerometer is 12 in
from the foot in Setup 1, and 12 in from the hit point at E (Setup 2) and at
H2 (Setup 3), on the line toward the far accelerometer.** Measure it with a
tape each time.

**Hitting away from the foot.** A hit at F read at N gives the same transfer
function as a hit at N read at F (reciprocity). So block 1 stays at N under
the platform and the hammer is used at F and at T. The check: the running
shaker's levels at F and T (Setup 1), each divided by its transfer function to
the foot, must give the same force at the foot. Hits at E, with the triaxial
12 in beyond, repeat the H2/N2 arrangement of the chamber on this slab.

Also wanted: the floor's own level in the chamber today, with the shaker
running where it stands now (first two samples of Setup 3).

## The kit

| Sensor | Label | Reads to | Numbers in the files |
|---|---|---|---|
| One triaxial, about 1 V/g: **triax** | R on the shaker (setups 1, 1b), M on the floor (setups 2, 2b), N on the floor at N2 (setup 3) | about +/-5 g | x 1022.5281, y 939.7713, z 1083.3009 mV/g (owner's values) |
| Six single-axis PCB 393B05, 10 V/g: **3d** on a block of three, **s** on its own | N, F, B, T, C, W | **+/-0.5 g** (0.48 to 0.50 g by sensor) | from the sheets, by serial number: see the table below |
| Hammer PCB 086D50 | H | 5000 lbf | 1 mV/lbf, **nominal** |
| Heel-drop plate on the NI 9237 | P | 1000 lbf | bench values of 2026-12-15, 2.5 V |

Chassis `cDAQ2`: `Mod1` and `Mod2` are the NI 9234s, `Mod3` the NI 9237. The
plate is on `Mod3/ai0` in every impact setup and takes none of the eight
accelerometer inputs.

The six 393B05s are entered in all five setups with their serial numbers and
sheet sensitivities, each on a fixed input:

| Serial | Sensitivity | Where it is | Input |
|---|---|---|---|
| 84340 | 10.23 V/g | block 1, x | `Mod2/ai0` |
| 84341 | 10.30 V/g | block 1, y | `Mod2/ai1` |
| 84342 | 10.08 V/g | block 1, z | `Mod2/ai2` |
| 84343 | 10.11 V/g | single: B (setup 1), B-z (setup 1b) | `Mod1/ai1` |
| 84344 | 10.36 V/g | single: F (setup 1), B-x (setup 1b) | `Mod1/ai3` |
| 84345 | 10.32 V/g | single: T (setups 1, 2), F (setup 2b), B-y (setup 1b), W (setup 3) | `Mod2/ai3` |

**Before the first recording,** check each sensor's serial number against the
input its cable is on. A sensor on another input reads up to 3 % off and
nothing detects it: move the cable, or change the row on the setup form (in
every setup that uses it). The hammer's serial number and sensitivity are
still to be entered from its sheet, in the three impact setups. (The form
shows a block as three sensors, since each has its own serial number. That is
correct.)

## Points to mark

At the existing shaker. Foot A, N, E, M, F and T are on one line, running
out from the shaker across the open floor in front of the steps (the Phase 1
direction; south on the location plan). Distances are from foot A.

| Point | Where |
|---|---|
| R | on the shaker body, on foot A above its isolator (the Phase 1 position), z up, x along the long axis |
| N | slab, 12 in from foot A, under the work platform |
| E | slab, the first clear floor in front of the steps, about 3 ft from foot A: hammer and plate |
| M | slab, 12 in beyond E |
| F | slab, **as far from foot A as C will be from H2** (5 ft if not known yet) |
| B | slab, 12 in from a second foot |
| T | slab, the Phase 1 floor point, 10 ft from foot A |

Keep N, B and the hit points off the tiles the platform's legs stand on, and
photograph where the legs are. If N cannot be placed on the line, move the
whole line sideways to clear floor and keep the 12 in.

At the chamber:

| Point | Where |
|---|---|
| H2, D2 | hammer and plate: slab at the planned position of the foot nearest the chamber |
| H3 | the second-nearest planned foot position, if time allows |
| N2 | slab, 12 in from H2 toward the chamber (beside the line if the wall is closer than 2 ft) |
| C | inside the chamber, on its floor. Note what it stands on |
| W | building slab at the foot of the chamber wall, outside, facing H2 |

Go to the chamber first if access allows, measure H2 to C, and set F at the
shaker to that distance. Then open each setup on the form and replace the
distances and the "where" text with what was measured. They are placeholders
now (F at 5 ft, C at 5 ft, W at 3 ft).

## The inputs, setup by setup

The cables are laid out so that few move between setups.

| Input | 1 operating | 1b feet | 2 impact (2b) | 3 chamber |
|---|---|---|---|---|
| Mod1/ai0 | R-x (triax) | R-x (triax) | M-x (triax) | N-x (triax) at N2 |
| Mod1/ai1 | B-z (s) | B-z (3d) | M-y (triax) | N-y (triax) at N2 |
| Mod1/ai2 | R-z (triax) | R-z (triax) | M-z (triax) | N-z (triax) at N2 |
| Mod1/ai3 | F-z (s) | B-x (3d) | **H** hammer | **H** hammer |
| Mod2/ai0 | N-x (3d) | N-x (3d) | N-x (3d) | C-x (3d) |
| Mod2/ai1 | N-y (3d) | N-y (3d) | N-y (3d) | C-y (3d) |
| Mod2/ai2 | N-z (3d) | N-z (3d) | N-z (3d) | C-z (3d) |
| Mod2/ai3 | T-z (s) | B-y (3d) | T-z (s) (2b: F-z (s)) | W-z (s) |
| Mod3/ai0 | not connected | not connected | **P** plate | **P** plate |

- **(triax)** is the one 1 V/g triaxial: three inputs, one sensor.
- **(3d)** is a single-axis PCB 393B05 mounted on a block of three. Each of
  the three is a sensor of its own with its own serial number.
- **(s)** is a single-axis PCB 393B05 on its own, vertical.

Block 1 stays together on `Mod2/ai0` to `ai2` all day, and stays at N from
Setup 1 to Setup 2b. Eight IEPE inputs in the impact setups: three for the
triaxial, one for the hammer, three for block 1, one for a single. The other three
393B05s are singles in setup 1, a second block at B in setup 1b, and one
single (on `Mod2/ai3`) in setups 2 and 3.

**A label is a place, not a sensor.** N at the shaker is block 1 (3d) in
setups 1 to 2b. In setup 3 every N channel is the triaxial (at N2), every C
channel is a 393B05 on block 1, and W is a single. In the setup files each
channel's orientation note names its unit.

In Setup 1 the triaxial's y axis is not connected: it was the smallest of the
three on the shaker body in Phase 1, and the input is used for B.

## Once, at the start of the day

Two PowerShell windows in `C:\Temp\nidaq-viblog-main\nidaq-viblog-main`.

1. Chassis on USB and powered. Check it:
   ```
   uv run nidaq-viblog devices
   ```
   It must list `cDAQ2Mod1`, `cDAQ2Mod2` (NI 9234) and `cDAQ2Mod3` (NI 9237).
   If the chassis has another name today, change `chassis` and `device` in the
   setups on the form.
2. Check the files:
   ```
   uv run nidaq-viblog check-setup
   ```
   Each must end with `can be run`.
3. Window 1, the pages, left running all day:
   ```
   uv run nidaq-viblog serve --port 8081
   ```
   Open `http://127.0.0.1:8081`.

## For every setup

1. Place and connect the sensors as in the table above.
2. Window 2:
   ```
   uv run nidaq-viblog run --config setups\<name>.yaml
   ```
3. Wait about 20 s until every module's card reads **OK**, `gaps=0`,
   `dropped=0`.
4. **Setup** page, open the setup, **Confirm against the chassis and the
   recording**. Tap each accelerometer, tap the hammer tip, step on the plate,
   one at a time: its own row must answer. This is the only check that each
   cable is on the input the file says.
5. Take the samples listed below.
6. When done: stop any open sample, then **Ctrl+C in window 2**. Do not close
   the window instead.

## Setup 1: `j6462_1_operating` (shaker running)

Samples by hand on the live page: type the test name, **Start sample**,
**Stop sample**.

| Test name | Condition | Length |
|---|---|---|
| `ambient` | everything off; note people, carts, machinery | 5 min |
| `operating: blower` | blower only | 2 min |
| `operating: full` | the representative test at full level | 4 min or more |
| `operating: sweep` | sine sweep 5 to 100 Hz at low level, if the operator agrees | about 5 min |

During `operating: full`: no red "clipped" on a card. N and B read to
+/-0.5 g only. If one clips, stop, move it to 24 in, write the new distance in
the setup, and start again.

## Setup 1b: `j6462_1b_operating_feet` (shaker running, second run)

The singles from F and T join the one at B on a second block (3d) there. Their cables stay
where they are: `Mod1/ai3` is now B-x, `Mod2/ai3` is now B-y.

| Test name | Length |
|---|---|
| `ambient` | 2 min |
| `operating: full` | 4 min or more |

## Setup 2: `j6462_2_impact_shaker` (hammer on clear floor, shaker off)

Block 1 (3d) stays at N. The triaxial comes off the shaker body onto the floor
at M, 12 in beyond E (y connected again on `Mod1/ai1`). The hammer goes on
`Mod1/ai3`. One single (s, sn 84345) goes back to T on `Mod2/ai3`; the other
two are put away. The plate goes on `Mod3/ai0`.

One `ambient` sample of 2 min on the live page. Then the **Impact test** page:

| Force from | At point | Tip | Hits | Force |
|---|---|---|---|---|
| H | E | medium | 15 accepted | **300 to 500 lbf** |
| H | E | hard | 15 accepted | 300 to 500 lbf |
| H | E | soft | 15 accepted | 300 to 500 lbf |
| P | E | | 10 drops | |
| H | F | medium | 15 accepted | 500 to 1500 lbf |
| H | F | hard | 15 accepted | 500 to 1500 lbf |
| H | F | soft | 15 accepted | 500 to 1500 lbf |

- Hits 5 s apart, nobody moving between them.
- **Hit softly at E.** Block 1 at N is 2 ft away and reads to +/-0.5 g only.
  A hit left out as "at its range: N" was too hard.
- After **Stop and check**, a set counts only if it says **enough** and the
  coherence holds at M and at N over the band that tip is for (medium 25 to
  200 Hz, hard above 200 Hz, soft below 25 Hz). Otherwise take it again.
- There is no sensor at F in this setup: mark the point and hit on the mark.
- Plate: the person stands on it throughout. **Zero with this load**, then
  **Start sample**, drops 5 s apart, stay on until after Stop.

## Setup 2b: `j6462_2b_impact_shaker_T` (hammer at T)

Stop the recording, move the single from T to F (same cable, `Mod2/ai3`),
start with this file, confirm. Nothing else moves.

| Force from | At point | Tip | Hits | Force |
|---|---|---|---|---|
| H | T | medium | 15 accepted | 1000 to 2000 lbf |
| H | T | hard | 15 accepted | 1000 to 2000 lbf |
| H | T | soft | 15 accepted | 1000 to 2000 lbf |

Coherence read at N. If it holds over a narrow band only, hit harder or take
25 hits. The hit at T read at F here, against the hit at F read at T in
Setup 2, shows whether reciprocity holds on this floor.

If time is short, take the medium tip only. Without 2b the check rests on F
alone.

## Setup 3: `j6462_3_chamber` (new position beside the chamber)

The triaxial at N2 (all three N channels), hammer at H2, block 1 (3d) at C
inside the chamber, one single (s) at W, plate at D2.

First, by hand on the live page, no hammer:

| Test name | Condition | Length |
|---|---|---|
| `ambient` | shaker off; activity log | 5 min |
| `operating: full, shaker at its present place` | the operator runs the test again | 4 min |

Then the **Impact test** page:

| Force from | At point | Tip | Hits |
|---|---|---|---|
| H | H2 | medium | 15 accepted |
| H | H2 | hard | 15 accepted |
| H | H2 | soft | 15 accepted |
| P | D2 | | 10 drops |
| H | H3 | medium, hard | 15 each, if time allows |

Acceptance as in Setup 2, with the coherence read at N and at **C**. If C is
coherent over only a narrow band, hit harder (up to about 3000 lbf, watching
N's share of its range) or take 25 hits. Say in the setup's notes what C
stands on.

## What to bring back

- The whole `sessions\` folder: one folder per start of the recording, each
  with `setup.yaml`, `session.json`, the raw data and `impacts\`.
- Photographs of every point with a tape in view, and a sketch with the
  measured distances.
- Sets that were rejected, written down as "not used" at the time.
- The operator's levels and payload for each run of the shaker.

## If the recording will not run

Record with DAQExpress at 5120 S/s as in Phase 1, with the same inputs and
names. The hit check on site is then lost: hit at 500 to 1500 lbf and watch
the force trace for flat tops.

## Not yet settled on this kit

- The hammer sensitivity in the files is nominal (1 mV/lbf) until entered from
  its sheet. The 393B05s are entered from their sheets; which of the block's
  three is x, y and z was taken in serial-number order and is to be checked
  against the block.
- The plate reads 1 to 2 % high, and its capacity is a working figure.
- The delay between the NI 9234s and the NI 9237 has not been measured. It
  affects the phase of a plate FRF, not its magnitude or coherence.
- A clipped hammer hit has not been made on the hardware; the flag is tested
  on simulated records.
