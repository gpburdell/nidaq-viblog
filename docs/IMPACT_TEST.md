# Referenced impact test: hammer or heel-drop plate, with an FRF

The heel-drop test on the live page reads the floor's frequency and damping
from the accelerometers alone. It is unchanged. This page is the test with the
force measured as well, by the instrumented hammer or by the heel-drop plate:
each set of hits gives the frequency response (acceleration per unit force) of
every accelerometer, with its coherence.

```
uv run nidaq-viblog serve --port 8081          (http://127.0.0.1:8081/impact)
```

**Impact test** in the header of the live page opens it in a tab of its own.

## A set of hits

1. **Force from**: the hammer or the plate (the force channels of the setup
   the recording was started with).
2. **At point**: the point being hit. The points noted for that kind of test
   in the setup form are offered. **Hammer tip** for the hammer.
3. **Start sample**. The sample is named `impact: <tip> @ <point>` or
   `plate: @ <point>`, as the analysis after the visit expects.
4. Make the hits or heel drops, 5 s apart, and keep still after each: the 4 s
   after every one are analysed. The plot shows the force as it comes in, with
   the level that counts as a hit, and a rough count.
5. **Stop and check**. A few seconds later the page shows:
   - **enough** or **repeat**, against the number of hits wanted;
   - each hit: its peak force, accepted, or why not (double hit, force
     clipped, an accelerometer at its range, cut off by the end, someone
     stepping on or off the plate);
   - per accelerometer: the band in which coherence is at least the value
     wanted, the largest response as a share of the sensor's range, and the
     peaks of the FRF with their damping;
   - the FRF magnitude (H1), coherence, the force pulses and the force
     spectrum.

The same check can be made of any sample of the session, or of an earlier
session (**Session**), from the list at the foot of the page. It is the check
of `nidaq-viblog impacts`, and it writes the same files to
`<session>/impacts/<sample>/`: `impacts.json`, `hits.csv`, `frf.csv`
(magnitude, phase and coherence of every accelerometer) and `impacts.png`.

## Reading the peaks and the damping

- Peaks are looked for where coherence is at least the value wanted, up to the
  frequency chosen and **no further than the force reaches** (20 dB below its
  largest: about 20 Hz for a heel drop, a few hundred Hz for the hammer with a
  soft tip). Above that the FRF is noise over almost no force.
- Damping is the half-power width of the peak over twice its frequency. The
  lines are 0.25 Hz apart (4 s blocks). A peak narrower than two lines cannot
  be measured this way: the page then says "under x %". "Not read" means a
  neighbouring peak is in the way.
- With few hits coherence reads high by chance. Three hits show that the chain
  works; for an FRF to use, take the number of hits wanted.

## Limits

- The count while the sample is being recorded is a rough one from the live
  trace. The check after Stop decides.
- A sample cannot be checked while it is being recorded.
- With the plate, the person stands on it throughout: the force of a drop is
  measured from the standing weight (docs/HARDWARE_NOTES.md, 2026-12-15).
