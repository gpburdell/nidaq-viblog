# Note: why the heel-drop FRF slopes up, and where the modes are

Bench session `sessions/20261215_190232_bench_frf` (2026-12-15, setup
`setups/bench_frf.yaml`). Written 2026-12-16 from a review of the hit-check
report of sample s003, to keep the reasoning and the numbers for later.

The general version of this, without the numbers, is in
`docs/IMPACT_TEST.md`, "Is it a mode, or only the floor as a spring?".

## The question

The hit check of a heel drop (s003, plate P, five drops accepted) shows an FRF
magnitude for the vertical axis of the near triaxial (N-z) that climbs steadily
from about 1e-5 g/lbf at 4 Hz to about 1e-2 g/lbf at 100 Hz, with coherence
near 1 and no clear peak. The triaxial is on the floor. Should a mode not be
visible? Does the result make sense?

## The answer in short

Yes. The FRF is acceleration per force. A floor that only deflects under the
load, like a spring, moves by force / stiffness at every frequency, and the
acceleration of that movement is the deflection times (2 pi f)^2. So
acceleration per force rises as frequency squared (four times per doubling)
wherever the floor is below its first strong resonance. The upward slope is
that spring line. It is not a fault of the plate, the sensor or the
processing.

## What the data of s003 say (N-z, plate)

From `impacts/s003/frf.csv`:

| Hz | N-z, g/lbf | stiffness it implies, (2 pi f)^2 / FRF | phase | coherence |
|---|---|---|---|---|
| 5 | 1.8e-5 | 141 kip/in | 2 deg | 0.95 |
| 10 | 7.6e-5 | 134 kip/in | -30 deg | 1.00 |
| 20 | 2.3e-4 | 177 kip/in | -58 deg | 1.00 |
| 40 | 9.1e-4 | 180 kip/in | -86 deg | 0.99 |
| 50 | 8.6e-4 | 298 kip/in | -101 deg | 0.99 |
| 63 | 2.4e-3 | 171 kip/in | -85 deg | 0.98 |

- **Slope.** A straight-line fit from 5 to 40 Hz gives f^1.8. A pure spring
  gives f^2.
- **Stiffness.** About 120 to 180 kip/in at N from 4 to 40 Hz. Under the
  194 lbf standing weight that is about 0.0014 in of deflection.
- **Phase.** With the axis up and the force down, 0 degrees is the phase of a
  spring. It starts there and reaches -90 degrees at about 40 to 50 Hz.

## It is the floor, not the plate

The hammer sample of the same session (s001, hammer H, five hits accepted)
gives the same line at N-z:

| Hz | plate, g/lbf | hammer, g/lbf | plate phase | hammer phase |
|---|---|---|---|---|
| 8 | 5.5e-5 | 5.4e-5 | -10 | -25 |
| 10 | 7.6e-5 | 6.5e-5 | -30 | -44 |
| 20 | 2.3e-4 | 1.2e-4 | -58 | -52 |
| 40 | 9.1e-4 | 6.7e-4 | -86 | -80 |
| 50 | 8.6e-4 | 8.8e-4 | -101 | -102 |
| 63 | 2.4e-3 | 2.0e-3 | -85 | -120 |

Magnitudes agree within about a factor of 1.5 from 8 to 63 Hz, and phases
within about 10 degrees up to 50 Hz. Two different exciters and two different
force sensors give the same answer, so it belongs to the floor. The hammer's
coherence is lower in this band (0.75 to 0.87, against 0.99 for the plate):
below about 25 Hz the heel drop is the better exciter.

A by-product: the plate is on the NI 9237 and the hammer on an NI 9234, and
the delay between the two kinds of module has not been measured. Phases that
agree within 10 degrees at 50 Hz put that delay under about 0.5 ms, as long as
both were struck at about the same place (the positions were not noted).

## Where the modes are

On an acceleration-per-force plot a mode is a bump on the slope; the phase
passes through -90 degrees and the curve then flattens.

- **N-z:** small bumps near 15 to 20 Hz (the table lists 14.75, 18.00 and
  20.50 Hz, damping "not read" because the peaks are too indistinct for the
  half-power width). The phase passes -90 degrees at about 40 to 50 Hz with
  no sharp peak: a heavily damped resonance. The hammer set of the earlier
  bench session (`20261215_142323_bench_frf`) found N-Z peaks at 36.75 and
  87.5 Hz.
- **F-z** (the second triaxial, nominal 1000 mV/g): clearer. The phase passes
  -90 degrees at about 16 to 17 Hz, and there is a peak at 40 to 50 Hz, in the
  plate data and in the hammer data alike.
- **Nothing strong and lightly damped below about 60 Hz** at either point.

Whether that is what to expect depends on the floor, which the bench setup
does not record (no positions were noted):

- a slab on the ground, or a short stiff span: this is the expected picture;
- a suspended floor with a mode between 5 and 15 Hz: it would show as a clear
  peak with the phase turning over, and it is not there.

Being close to the hit also favours the spring line: the local deflection
under the load is large beside the modal part.

## Limits of this reading

- The plate's force reaches about 23 Hz (20 dB below its largest). The plate
  agrees with the hammer to about 63 Hz; above 80 Hz the two part (the plate
  reads far higher at 100 to 160 Hz, with poor coherence), so the hammer is
  the one to use there.
- The person stands on the plate through the heel drop and adds some mass and
  damping at that spot.
- The second triaxial and the hammer are at nominal sensitivities, and the
  plate reads 1 to 2 % high. None of that changes a slope or a phase.
- The sign rule for the phase holds for an axis that points up. For the
  horizontal axes under a vertical force it has no fixed meaning.

## What was added because of this

The hit-check report (`impacts.html`) and the impact page now also draw:

- **FRF phase**, with the rule above under it;
- **Displacement per force**, the same FRF over (2 pi f)^2, in in/lbf. The
  spring line is level there (N-z sits at about 7e-6 in/lbf, which is
  140 kip/in) and a mode stands up as a peak.

## What the three samples of that session hold

For the record, since the names in the session do not say it:

| Sample | Name | What it holds |
|---|---|---|
| s001 | "hammer test" | Six hammer hits, peaks to about 2200 lbf; five accepted. It is not a calibrator run: there is no steady tone in it. |
| s002 | "heel drop" | Five clean heel drops, 367 to 412 lbf above a standing weight of about 193 lbf. Its stored check says "NO HIT FOUND" because it was made on the hammer channel. Checked on P, all five are accepted. |
| s003 | "heel drop" | Five drops, 436 to 474 lbf, all accepted on P. The sample this note is about. |
