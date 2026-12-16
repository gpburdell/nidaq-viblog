# Hardware & API notes — NI-9234 / cDAQ / nidaqmx

Drafted 2026-08-02 from vendor documentation knowledge plus the nidaqmx-python
docs (readthedocs, reviewed) and NI KB "Using a NI DAQ Device with Python and
NI-DAQmx in Windows" (reviewed). **NI's spec pages are JS-rendered and were not
directly fetchable in the planning session — items marked (verify) must be
checked against the NI-9234 datasheet/manual and the phase-1 bench spike
before being relied on.** This mirrors how the G-Link/MSCL notes were built:
plan from documentation, verify every load-bearing number on the bench.

## NI-9234 module

- 4 simultaneously-sampled channels, **24-bit delta-sigma** ADCs, ±5 V input (verify)
- Max data rate **51.2 kS/s per channel**; rates derive from the internal
  master timebase: **fs = 13.1072 MHz / 256 / n, n = 1..31** → 51.2k, 25.6k,
  17.067k, 12.8k, 10.24k, … , **2560 (n=20)** … down to **~1651.6 S/s minimum**
  (verify n range). Requested rates are **coerced to the ladder** — always read
  back `task.timing.samp_clk_rate`.
  - Consequence: **no native 512 Hz (n=100) or 1024 Hz (n=50)** — both need a
    divisor past n=31. **Correction (verified in `rates.py` / `test_rates.py`):
    2048 Hz *is* native** — 2048 = 51200/25 (n=25 ≤ 31), pure arithmetic, not
    hardware-dependent; the earlier "no native …/2048" note was wrong. For
    VC/DG11 bands (≤100 Hz) acquire at 2560 S/s (matches the NIH reference
    datasets exactly: `wf_increment = 0.000390625 = 1/2560`) and decimate in
    software if wanted; 2048 is available if a power-of-two rate is preferred.
- **IEPE excitation ~2 mA** per channel, software-selectable per channel (verify
  exact value/options); AC or DC coupling per channel, AC cutoff **~0.5 Hz** (verify)
- Anti-aliasing is inherent to the delta-sigma converters and tracks the data
  rate (alias-free bandwidth ≈ 0.45 × fs) (verify) — no user filter choices,
  unlike the G-Link's LPF ladder
- **TEDS** supported (verify) — can read sensor sensitivity electronically
- Chassis: cDAQ (USB: 9171 one-slot, 9174 four-slot, 9178 eight-slot;
  Ethernet: 9185/9188) and cRIO. Channels of multiple modules in **one task
  share the sample clock** → simultaneous sampling across modules.
- Timebase accuracy **±50 ppm** (verify) → ~4.3 s/day absolute drift vs a
  disciplined host clock; relative timing within a task is exact.

## Sensor reality check (PCB 393B05 — the NIH sensor)

Seismic ICP/IEPE accelerometer, **10 V/g** sensitivity → on a ±5 V input the
measurement range is **±0.5 g**, noise floor ~µg-class (that's why the NIH
wired data resolves two decades below the G-Link MEMS floor at low frequency).
Implications: trigger thresholds above ~0.4 g are unreachable (config-time
warning), and clipping is conceivable for heavy impacts — the metrics window
peak sitting at the rail is the tell.

## nidaqmx-python essentials (reviewed on readthedocs)

- ctypes wrapper over the NI-DAQmx C API; Windows + Linux; **CPython 3.9+**;
  requires the NI-DAQmx driver or runtime on the machine
  (`python -m nidaqmx installdriver` bootstraps it)
- Core objects: `nidaqmx.Task` (channels + timing + triggers),
  `task.ai_channels.add_ai_accel_chan(...)` (IEPE accel channel: physical
  channel, sensitivity in mV/g, units g, excitation source/current),
  `task.timing.cfg_samp_clk_timing(rate, sample_mode=AcquisitionType.CONTINUOUS,
  samps_per_chan=<host buffer size>)`
- High-performance reads: `nidaqmx.stream_readers.AnalogMultiChannelReader`
  into a **preallocated numpy array** (`read_many_sample`); poll
  `task.in_stream.avail_samp_per_chan`, or use the
  `register_every_n_samples_acquired_into_buffer_event` callback. The polling
  model matches viblog's runner cadence and keeps the loop single-threaded —
  preferred.
- Buffer discipline: `samps_per_chan` in continuous mode sizes the host
  buffer — size it to **several seconds minimum**; failing to drain fast
  enough raises the classic **-200279 "attempted to read samples that are no
  longer available"** (verify exact code on this stack) = permanent loss →
  must land in the gap ledger and the health strip, exactly like radio loss
  in viblog
- Device discovery: `nidaqmx.system.System.local().devices` (names match NI
  MAX, e.g. `cDAQ1Mod1`); module `product_type`, serial readable for
  session.json identity
- Timestamps are the host's job: DAQmx provides sample counts, not wall-clock
  stamps — anchor `t0 = time.time_ns()` at task start (refine on first read)
  and compute `t = t0 + k/fs`

## Wired-vs-wireless completeness model

| Risk | Wireless (viblog) | Wired (this project) |
|---|---|---|
| Transport loss | radio dropouts; lossless retransmit; tick gaps | none in normal operation |
| Backpressure | MSCL 100k-packet ring silently overwrites | DAQmx buffer → hard error -200279 (loud, but data is gone) |
| Silent stop | lost-beacon timeout | USB unplug / chassis power → task exception |
| Proof of completeness | tick continuity + diagnostics | cumulative sample counter continuity + zero task errors |

## Bench findings (2026-11-09)

Setup: cDAQ-9171 (USB, sn 31463588) + NI 9234 (`cDAQ1Mod1`, sn 22017923),
NI-DAQmx 20.1, triaxial IEPE test accelerometer on ai0/ai1/ai2 (x/y/z) at
1022.5281 / 939.7713 / 1033.3009 mV/g, 2 mA excitation, AC coupling, 2048 S/s.
**Correction:** z is actually 1083.3009 mV/g (calibration sheet; matches the
DAQExpress task). Sessions recorded on 2026-11-09 used 1033.3009, so their z
values read 4.8 % high (multiply by 1033.3009 / 1083.3009 = 0.9538).

- **2048 S/s is native** (51200/25); `samp_clk_rate` reads back exactly 2048.0.
- **Channel range must be passed explicitly.** `add_ai_accel_chan` defaults to
  ±5 g; with a ~1 V/g sensor the ±5 V input only spans ±4.89 g, so DAQmx
  rejects the task (-200077, `DAQmx_AI_Min`). Now set per channel to
  ±5000/sensitivity g. (A 10 V/g 393B05 would have failed the same way at ±0.5 g.)
- **No DC-coupled IEPE bias check on the 9234.** DC coupling with IEPE
  excitation is refused (-201172), and a ±30 V range is invalid (input is ±5 V).
  The open/overcurrent/overload channel properties are "not supported by the
  device". `bias_check` now defaults to false; channel health has to come from
  the signal itself (flat / pinned channels).
- **`read_many_sample` needs an exactly-shaped array** (`[channels, n]`); a
  larger reusable buffer is rejected. The backend reads into an exact array.
- **`total_acquired − avail` is racy.** The two counters are read at different
  instants; the cDAQ delivers in ~208-sample USB bursts, so a burst landing
  between them shifted the index → false ~208-sample "gaps" with equal late/dup
  counts every ~11 s. Fixed by indexing from `in_stream.curr_read_pos`
  (race-free). After the fix: 60 s and 40 s runs, 0 gaps, uniform 488.28 µs
  sample spacing.
- **IEPE start-up transient.** After excitation comes on, x started at −0.31 g
  and needed ~15 s to settle (y/z: < 5 s). `settle_s` (20 s in the presets)
  discards it. Settled noise floor: ~0.3–0.5 mg RMS per axis on a quiet bench.
- Poll p95 ≈ 2.7 ms at 100 ms cadence; ~210 samples buffered per poll.

## To fill in during phase 1 (bench)

- Confirmed rate ladder as coerced by the driver
- Poll p95 / buffer high-water at 51.2 kS/s × 4 ch (Python throughput proof)
- Exact overflow error code + task state afterward + restart procedure
- IEPE bias voltages: healthy / open / shorted, per our sensors
- TEDS availability on the actual sensor inventory
- USB re-enumeration behavior and timing after disconnect
- Host-vs-timebase drift measurement over ≥1 h

## Bench findings, 2026-12-15 (cDAQ-9174, two NI 9234, one NI 9237)

Section 5 of `SITE_CHARACTERIZATION_PLAN.md`, on the hardware computer
(NI-DAQmx 20.1, nidaqmx-python 1.5.0). Sessions: `20261215_134346_bench_check`,
`20261215_135502_bench_frf`. Config for this set: `bench_frf.yaml`.

- **Chassis name.** The chassis is `cDAQ2` on this computer (modules
  `cDAQ2Mod1` to `Mod3`); the presets say `cDAQ1`. Run
  `nidaq-viblog devices` and set `chassis:` and `device:` to what it prints.
- **Eight channels at 5120 S/s** (two NI 9234, live page open): 640 s,
  3,276,363 samples a module, none missing, no buffer overflow, actual rate
  5120.0. Largest poll time 14 ms of the 100 ms interval.
- **A sample from the page** is listed by `samples` and read by
  `vibcore.io.read_samples` (5120 S/s, every channel).
- **Force IEPE channel on the NI 9234:** `add_ai_force_iepe_chan` (lbf and N)
  passes the driver's task verification with seven accel channels beside it,
  and runs (below).
- **Modal hammer** (PCB 086D50 sledge, 1 mV/lbf nominal, on `cDAQ2Mod1/ai3`;
  session `20261215_142323_bench_frf`, sample s001): three hits of 1275, 1591
  and 1597 lbf, all accepted; pulse about 8 ms wide; force within 20 dB of its
  largest up to 205 Hz with the tip fitted; coherence 0.8 or more from about
  6 to 200 Hz on the vertical channels. After each pulse the channel sits
  about 40 lbf below zero for a while (AC coupling), which the 30 ms force
  window leaves out. A deliberately clipped hit was not made: the clipping
  flag is tested on simulated records only.
- **TEDS.** The hammer has a TEDS chip, but `configure_teds` fails with
  -200741 (a TEDS sensor NI-DAQmx does not support). It also cannot be tried
  while a task holds the module (-201105). Sensitivities go in the config by
  hand.
- **A 25-minute run of all three modules** (1480 s, 5120 S/s): 7,577,194
  samples a module, none missing.
- **Accelerometer on a field calibrator** (PCB handheld shaker, 1 g at
  159.2 Hz; session `20261215_143029_bench_frf`, sample s001). The module 1
  triaxial, z along the shaker, with the owner's sensitivities (x 1022.5281,
  y 939.7713, z 1083.3009 mV/g): z read **0.999 g peak (0.706 g rms) at
  159.10 Hz**, so the unit is set to 1 g peak and the z channel agrees with it
  to 0.1 % (the shaker's own tolerance is a few percent). At the nominal
  1000 mV/g it would have read 8 % high. x and y showed 3.0 % and 7.6 % of
  the z level (cross-axis sensitivity, tilt of the mount and sideways motion
  of the shaker together). x and y were not put on the shaker.
- **NI 9234 and NI 9237 in one task:** it builds, starts and runs. The driver
  clocks all three modules from module 1's 13.1072 MHz timebase, so the task
  runs at the NI 9234 rate asked for (5120.0; also 10240, 12800, 25600). An
  NI 9237 **alone** cannot do 5120: it runs from 12.8 MHz and gives 5000 or
  5555.56. A second task on the NI 9237 can run while a task on the NI 9234s
  is running.
- **Bridge excitation.** The driver accepts 2.5, 3.3, 5 and 10 V without
  regard to the load. The module's excitation power is limited (150 mW in its
  data sheet: to be confirmed), which load cells wired together exceed at 5 V
  and above. 2.5 V was used.
- **Heel-drop plate** (load cells summed into `ai0`, full bridge, 2.5 V):
  - empty: -0.0511 mV/V, steady to 0.00002 mV/V from second to second;
  - a person of 191.7 lb (weighed on another scale): **-0.4114 mV/V**, so
    **466 lbf per mV/V, and the reading falls under load**; back to within
    0.0005 mV/V (0.2 lb) after stepping off;
  - in the config that is `rated_output_mv_per_v: -2.1461`,
    `zero_mv_per_v: -0.0511`, `capacity: 1000`. Both keys were made to take
    this (a negative rated output; an empty-plate zero);
  - in lbf: empty +0.4, noise 0.24 rms at 5120 S/s. The same person later
    read 193 to 196 lbf over 20 s (1 to 2 % high, rising). Not explained:
    check with a dead weight at the centre and at a corner.
- **Heel drops on the plate** (three, standing weight 195 lbf): the plate
  unloads to about 20 lbf for 0.25 s as the heels fall, then a pulse of
  355 to 435 lbf above the standing weight, about 40 ms wide. Force reaches
  to about 22 Hz (20 dB down). Accelerometers on the same bench: coherence
  0.8 or more from 5 to 80 Hz on the vertical channels, with three drops.
- **Hit check on a plate.** As first written it took the standing weight as
  hits and threw the drops out as double hits. `impacts` now, for a bridge
  channel: follows the level the plate sits at (running median, 2 s) and
  measures from it; starts each block 0.5 s before the peak and keeps the
  force until 0.3 s after; leaves out a peak across which the level changes
  (stepping on or off). `--baseline`, `--pretrigger` and `--force-window`
  override. A hammer is read as before.
- **Delay between the two kinds of module:** not measured. In the heel drops
  the accelerometer peak came about 10 ms before the force peak, which is
  partly the drop itself (the first contact is sharper than the force peak).
  Tap the plate and an accelerometer on it together to separate the two.
- **Operator notes.** Wait for the module cards to read OK (20 s after start)
  before Start sample. A force channel's card shows its peak with "g" after
  it: read it as the force unit. The NI 9237's card threshold line means
  nothing.

Still open: a clipped hit on hardware, the module delay, the plate reading
1 to 2 % high, the plate's own capacity and bridge resistance, and the
calibrated sensitivities of the spare triaxial and the hammer (nominal values
are in `bench_frf.yaml`), and the x and y axes on the calibrator.

Later the same day, session `20261215_190232_bench_frf` (one hammer set, two
heel-drop sets): the reading of its FRFs is in
`NOTE_HEEL_DROP_FRF_20261215.md`. In short: at the near triaxial the floor
reads as a spring of about 120 to 180 kip/in from 4 to 40 Hz, plate and hammer
agree in magnitude within a factor of 1.5 and in phase within about 10 degrees
up to 50 Hz, which puts the delay between the NI 9237 and the NI 9234 under
about 0.5 ms if both were struck at about the same place.
