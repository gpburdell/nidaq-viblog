"""Reader backends for :class:`~nidaq_viblog.nidaq_source.NidaqSource`.

The source logic (sample counter → tick, module splitting, overflow → gap) is
hardware-independent, so it talks to a small :class:`ReaderBackend` interface
instead of ``nidaqmx`` directly. Two implementations:

* :class:`NidaqmxBackend` — the real DAQmx task (lazy-imports ``nidaqmx`` so the
  package, tests, and simulate mode never need the NI driver installed, exactly
  as viblog keeps ``mscl`` inside ``mscl_io``); and
* :class:`SimBackend` — a numpy signal generator with truthful buffer semantics
  (backlog, capacity-bounded overflow that advances the acquired counter) so the
  full drain/ledger path is exercised in unit tests without a chassis.

Both present the same contract the source relies on::

    first_index_of_this_read = read_pos()

which is what makes an overflow surface as a jump in the sample counter (hence a
ledger gap) with no special-casing in the source. ``read_pos()`` replaced the
earlier ``total_acquired() - avail()`` form: those are two separate driver
queries, and samples landing between them pushed the derived index forward,
producing phantom gaps followed by an equal count of late/duplicate sweeps.
"""

from __future__ import annotations

import logging
import time
from typing import Callable, Protocol

import numpy as np

log = logging.getLogger(__name__)

# DAQmx "attempted to read samples no longer available" — the wired analog of a
# permanent radio loss. Exact code is (verify) on this stack (spike 04).
DAQMX_OVERWRITE_ERR = -200279


class Overflow(Exception):
    """Raised by a backend's read when the host buffer overwrote unread samples.

    Carries no count: the number lost is inferred by the source from the jump in
    ``read_pos()`` on the next poll (→ ledger gap).
    """


class ChannelPlan:
    """Flat, task-order description of the channels a backend will acquire."""

    def __init__(self, physical: list[str], sensitivities_mv_per_g: list[float],
                 iepe: list[bool], excitation_a: list[float], coupling: list[str],
                 range_g: list[float] | None = None, *,
                 quantity: list[str] | None = None, unit: list[str] | None = None,
                 via: list[str] | None = None, bridge: list | None = None) -> None:
        self.physical = physical
        self.sensitivities_mv_per_g = sensitivities_mv_per_g
        self.iepe = iepe
        self.excitation_a = excitation_a
        self.coupling = coupling
        # Full-scale +/- g per channel (input span / sensitivity). DAQmx rejects an
        # accel channel whose min/max exceed what the +/-5 V input can represent,
        # and the nidaqmx default (+/-5 g) does exactly that for sensors >= 1 V/g.
        self.range_g = range_g if range_g is not None else [float("inf")] * len(physical)
        # What each channel measures and the unit its samples are in. The
        # names above (``sensitivities_mv_per_g``, ``range_g``) are per that
        # unit: per lbf for a hammer in lbf.
        n = len(physical)
        self.quantity = quantity if quantity is not None else ["acceleration"] * n
        self.unit = unit if unit is not None else ["g"] * n
        self.via = via if via is not None else [""] * n          # "accel": see _add_channel
        self.bridge = bridge if bridge is not None else [None] * n   # NI-9237 settings

    @property
    def n(self) -> int:
        return len(self.physical)


class ReaderBackend(Protocol):
    def bias_read(self) -> list[float]:
        """DC-coupled bias voltage per channel (task order); [] if not performed."""
        ...

    def start(self) -> dict:
        """Start continuous acquisition. Returns provenance:
        ``{"actual_rate_hz": float, "identity": {device: {...}}}``."""
        ...

    def avail(self) -> int:
        """Samples-per-channel currently available to read (0 if none)."""
        ...

    def total_acquired(self) -> int:
        """Cumulative samples-per-channel the device has acquired since start."""
        ...

    def read_pos(self) -> int:
        """Absolute index of the next sample-per-channel a read will return.

        Unlike ``total_acquired() - avail()`` this is a single, atomic quantity
        that only advances when the consumer reads (or when unread samples are
        overwritten), so it cannot skew while samples land mid-poll.
        """
        ...

    def read_into(self, out: np.ndarray, n: int) -> None:
        """Read ``n`` samples/channel into ``out`` (shape ``[plan.n, >=n]``).

        Raises :class:`Overflow` if the buffer overwrote unread data.
        """
        ...

    def close(self) -> None:
        ...


# --------------------------------------------------------------------------- #
# Real hardware
# --------------------------------------------------------------------------- #
class NidaqmxBackend:
    """DAQmx continuous accel task over one or more NI-9234 modules.

    All channels go in a single task so they share the sample clock →
    simultaneous sampling across modules (ARCHITECTURE.md §3). Only this class
    imports ``nidaqmx``.
    """

    def __init__(self, plan: ChannelPlan, rate_hz: float, buffer_seconds: float = 8.0,
                 bias_seconds: float = 0.2) -> None:
        self.plan = plan
        self.rate_hz = rate_hz
        self.buffer_seconds = buffer_seconds
        self.bias_seconds = bias_seconds
        self._task = None
        self._reader = None
        self._actual_rate = rate_hz

    # -- lifecycle ---------------------------------------------------------- #
    def bias_read(self) -> list[float]:
        """Short DC-coupled read per IEPE channel → steady bias voltage.

        Healthy IEPE sensors sit at their compliance bias (~8–12 V); ~0 V means a
        short, near-rail means open/unpowered (classified in nidaq_source). Done
        in a throwaway voltage task so the real accel task starts clean/AC-coupled.

        NOT usable on the NI-9234 (bench, 2026-11-09): the module refuses DC
        coupling while IEPE excitation is on (DAQmx -201172), and its +/-5 V input
        could not see an 8-12 V bias anyway. Keep ``bias_check: false`` there.
        """
        import nidaqmx
        from nidaqmx.constants import (Coupling, ExcitationSource,
                                       TerminalConfiguration)

        biases: list[float] = []
        with nidaqmx.Task() as t:
            for i, phys in enumerate(self.plan.physical):
                if not self.plan.iepe[i]:
                    biases.append(float("nan"))
                    continue
                ch = t.ai_channels.add_ai_voltage_chan(
                    phys, terminal_config=TerminalConfiguration.PSEUDO_DIFF,
                    min_val=-30.0, max_val=30.0)
                ch.ai_coupling = Coupling.DC
                ch.ai_excit_src = ExcitationSource.INTERNAL
                ch.ai_excit_val = self.plan.excitation_a[i]
            iepe_idx = [i for i in range(self.plan.n) if self.plan.iepe[i]]
            if not iepe_idx:
                return [float("nan")] * self.plan.n
            n = max(1, int(self.bias_seconds * self.rate_hz))
            t.timing.cfg_samp_clk_timing(self.rate_hz, samps_per_chan=n)
            data = np.asarray(t.read(number_of_samples_per_channel=n))
            if data.ndim == 1:
                data = data[np.newaxis, :]
            means = data.mean(axis=1)
            j = 0
            for i in range(self.plan.n):
                if self.plan.iepe[i]:
                    biases.append(float(means[j])); j += 1
                else:
                    biases.append(float("nan"))
        return biases

    def start(self) -> dict:
        import nidaqmx
        from nidaqmx.constants import AcquisitionType
        from nidaqmx.stream_readers import AnalogMultiChannelReader

        task = nidaqmx.Task()
        try:
            for i in range(self.plan.n):
                self._add_channel(task, i)
            buf = max(int(self.buffer_seconds * self.rate_hz), int(self.rate_hz))
            task.timing.cfg_samp_clk_timing(
                self.rate_hz, sample_mode=AcquisitionType.CONTINUOUS,
                samps_per_chan=buf)
            task.in_stream.input_buf_size = buf
            self._actual_rate = float(task.timing.samp_clk_rate)  # driver-coerced truth
            self._reader = AnalogMultiChannelReader(task.in_stream)
            identity = self._identity(task)
            task.start()
        except Exception:
            task.close()           # release the module so the next run can start
            raise
        self._task = task
        return {"actual_rate_hz": self._actual_rate, "identity": identity}

    def _add_channel(self, task, i: int) -> None:
        """Add plan channel *i* to the task, by what it measures.

        * acceleration: an IEPE accel channel in g (as before).
        * force with IEPE (an instrumented hammer): a force IEPE channel in the
          channel's unit. ``via: accel`` builds it as an accel channel with the
          same mV-per-unit instead: electrically the same input, and the
          numbers stored are the same. Use it if the force channel type is
          refused on the bench.
        * force with a ``bridge`` table (NI-9237, load cells): a two-point
          linear bridge force channel, ``zero_mv_per_v`` (0 if not given) = 0
          and that plus the rated output = capacity. The rated output may be
          negative (a bridge that reads negative under load).
        * voltage: the input in volts, IEPE on only if asked for.

        The force IEPE and bridge channel calls are from the nidaqmx
        documentation and have not been run on hardware (2026-12-15).
        """
        from nidaqmx.constants import AccelUnits, Coupling, ExcitationSource

        plan = self.plan
        phys = plan.physical[i]
        rng = plan.range_g[i]
        limits = {"min_val": -rng, "max_val": rng} if rng != float("inf") else {}
        excit = ExcitationSource.INTERNAL if plan.iepe[i] else ExcitationSource.NONE
        quantity, unit = plan.quantity[i], plan.unit[i]
        ac_coupled = True                      # set the coupling the config asks for

        if plan.bridge[i]:
            from nidaqmx.constants import (BridgeConfiguration, BridgeElectricalUnits,
                                           BridgePhysicalUnits, ForceUnits)
            b = plan.bridge[i]
            pounds = unit == "lbf"
            task.ai_channels.add_ai_force_bridge_two_point_lin_chan(
                phys, **limits,
                units=ForceUnits.POUNDS if pounds else ForceUnits.NEWTONS,
                bridge_config={"full": BridgeConfiguration.FULL_BRIDGE,
                               "half": BridgeConfiguration.HALF_BRIDGE,
                               "quarter": BridgeConfiguration.QUARTER_BRIDGE}[
                                   str(b.get("config", "full")).lower()],
                voltage_excit_source=ExcitationSource.INTERNAL,
                voltage_excit_val=float(b["excitation_v"]),
                nominal_bridge_resistance=float(b["nominal_ohm"]),
                first_electrical_val=float(b.get("zero_mv_per_v") or 0.0),
                second_electrical_val=(float(b.get("zero_mv_per_v") or 0.0)
                                       + float(b["rated_output_mv_per_v"])),
                electrical_units=BridgeElectricalUnits.MILLIVOLTS_PER_VOLT,
                first_physical_val=0.0, second_physical_val=float(b["capacity"]),
                physical_units=(BridgePhysicalUnits.POUNDS if pounds
                                else BridgePhysicalUnits.NEWTONS))
            ac_coupled = False                 # a bridge input is DC; nothing to set
            return
        if quantity == "force" and plan.via[i] != "accel":
            from nidaqmx.constants import ForceIEPESensorSensitivityUnits, ForceUnits
            pounds = unit == "lbf"
            ch = task.ai_channels.add_ai_force_iepe_chan(
                phys, **limits,
                units=ForceUnits.POUNDS if pounds else ForceUnits.NEWTONS,
                sensitivity=plan.sensitivities_mv_per_g[i],
                sensitivity_units=(ForceIEPESensorSensitivityUnits.MILLIVOLTS_PER_POUND
                                   if pounds
                                   else ForceIEPESensorSensitivityUnits.MILLIVOLTS_PER_NEWTON),
                current_excit_source=excit, current_excit_val=plan.excitation_a[i])
        elif quantity == "voltage":
            ch = task.ai_channels.add_ai_voltage_chan(phys, **limits)
            if plan.iepe[i]:
                ch.ai_excit_src = ExcitationSource.INTERNAL
                ch.ai_excit_val = plan.excitation_a[i]
        else:                                  # acceleration, or force via an accel channel
            ch = task.ai_channels.add_ai_accel_chan(
                phys, sensitivity=plan.sensitivities_mv_per_g[i],
                units=AccelUnits.G, current_excit_source=excit,
                current_excit_val=plan.excitation_a[i], **limits)
        if ac_coupled:
            ch.ai_coupling = Coupling.AC if plan.coupling[i] == "ac" else Coupling.DC

    def _identity(self, task) -> dict:
        out: dict = {}
        seen: set[str] = set()
        for chan in task.ai_channels:
            dev = chan.physical_channel.name.split("/")[0]
            if dev in seen:
                continue
            seen.add(dev)
            try:
                import nidaqmx.system
                d = nidaqmx.system.Device(dev)
                out[dev] = {"product_type": d.product_type,
                            "serial_num": d.dev_serial_num}
            except Exception as e:  # noqa: BLE001 — provenance is best-effort
                out[dev] = {"error": f"{type(e).__name__}: {e}"}
        return out

    # -- draining ----------------------------------------------------------- #
    def avail(self) -> int:
        return int(self._task.in_stream.avail_samp_per_chan) if self._task else 0

    def total_acquired(self) -> int:
        return int(self._task.in_stream.total_samp_per_chan_acquired) if self._task else 0

    def read_pos(self) -> int:
        # DAQmx_Read_CurrReadPos. Advances only on our reads (and past samples
        # the driver overwrote), never merely because acquisition continued.
        return int(self._task.in_stream.curr_read_pos) if self._task else 0

    def read_into(self, out: np.ndarray, n: int) -> None:
        import nidaqmx
        # nidaqmx insists on an array of exactly [channels, n] (bench, 2026-11-09);
        # the source reuses a larger buffer, so read into an exact-size array.
        exact = out if out.shape[1] == n else np.empty((out.shape[0], n), dtype=out.dtype)
        try:
            self._reader.read_many_sample(exact, number_of_samples_per_channel=n)
        except nidaqmx.errors.DaqReadError as e:  # type: ignore[attr-defined]
            if getattr(e, "error_code", None) == DAQMX_OVERWRITE_ERR:
                raise Overflow(str(e)) from e
            raise
        if exact is not out:
            out[:, :n] = exact

    def close(self) -> None:
        if self._task is not None:
            try:
                self._task.stop()
            finally:
                self._task.close()
                self._task = None


# --------------------------------------------------------------------------- #
# Simulation (no hardware, no nidaqmx)
# --------------------------------------------------------------------------- #
def _spec_signal(spec, ch: int, t: np.ndarray) -> np.ndarray:
    """The signal of one channel of a simulated node (viblog's SimNodeSpec) at
    the times *t*, without its noise: what viblog's SimSource gives sample by
    sample (tones, bursts, offset, a floor that rings when hit), for a block."""
    v = np.zeros(t.size, dtype=np.float64)
    for f, amp in spec.tones:
        v += amp * np.sin(2 * np.pi * f * t + ch)
    for t0, t1, f, amp in spec.bursts:
        on = (t >= t0) & (t < t1)
        v[on] += amp * np.sin(2 * np.pi * f * t[on])
    if ch < len(spec.offset_g):
        v += spec.offset_g[ch]
    if spec.modes:
        hits = [np.full(t.size, float(h)) for h in spec.impact_times]
        if spec.impact_every_s > 0:               # the last of the regular hits
            every = spec.impact_every_s
            hits.append(np.where(t >= every, np.floor(t / every) * every, np.inf))
        for hit in hits:
            dt = t - hit
            on = (dt >= 0.0) & (dt < 30.0)
            for f, a, z in spec.modes:
                w = 2 * np.pi * f
                v[on] += a * np.exp(-z * w * dt[on]) * np.sin(w * np.sqrt(1 - z * z) * dt[on])
    return v


def _hit_times(spec, t: np.ndarray) -> list[np.ndarray]:
    """Per sample, the time of each hit of a simulated floor that could still
    be ringing: the listed hits, and the last of the regular ones."""
    hits = [np.full(t.size, float(h)) for h in spec.impact_times]
    if spec.impact_every_s > 0:
        every = spec.impact_every_s
        hits.append(np.where(t >= every, np.floor(t / every) * every, np.inf))
    return hits


def _force_signal(spec, t: np.ndarray, peak: float, width_s: float) -> np.ndarray:
    """The force channel of a simulated hammer: a half-sine pulse of *peak*
    (the channel's unit) and *width_s* at each hit of the simulated floor, so
    the floor's ringing and the force that caused it are in the same record."""
    v = np.zeros(t.size, dtype=np.float64)
    for hit in _hit_times(spec, t):
        dt = t - hit
        on = (dt >= 0.0) & (dt < width_s)
        v[on] += peak * np.sin(np.pi * dt[on] / width_s)
    return v


class SimBackend:
    """Signal generator with the same buffer contract as the real backend.

    Paced by an injectable clock. Produces ``fs * elapsed`` samples/channel; the
    host buffer holds at most ``capacity`` unread samples, so a consumer that
    falls behind loses the oldest ones — the acquired counter keeps climbing,
    which is exactly the overflow the source must turn into a ledger gap.
    """

    def __init__(self, plan: ChannelPlan, rate_hz: float,
                 tones: list[tuple[float, float]] | None = None,
                 noise_g: float = 2e-4, capacity_samples: int | None = None,
                 bias_v: list[float] | None = None,
                 time_fn: Callable[[], float] = time.monotonic, seed: int = 0,
                 sims: list | None = None, force_peak: float = 800.0,
                 force_width_s: float = 0.004, force_noise: float = 0.5) -> None:
        self.plan = plan
        self.rate_hz = rate_hz
        # per plan channel: (a viblog SimNodeSpec, the channel's place in its
        # module) or None. Such a channel gets that spec's signal in place of
        # the tones here: its tones, bursts, offset and a floor that rings.
        self.sims = sims if sims is not None else [None] * plan.n
        # A force channel of a module with a simulated floor is the hammer that
        # hits it: a pulse of this peak (the channel's unit) and width per hit.
        self.force_peak = force_peak
        self.force_width_s = force_width_s
        self.force_noise = force_noise
        self.tones = tones if tones is not None else [(12.5, 1e-3), (50.0, 5e-4)]
        self.noise_g = noise_g
        self.capacity = capacity_samples or max(int(8 * rate_hz), int(rate_hz))
        self.bias_v = bias_v if bias_v is not None else [9.5] * plan.n
        self.time_fn = time_fn
        self._rng = np.random.default_rng(seed)
        self._t0: float | None = None
        self._consumed = 0           # index of the next sample the consumer gets
        self._last_produced = 0
        self._pending_overflow = False

    def bias_read(self) -> list[float]:
        return [self.bias_v[i] if self.plan.iepe[i] else float("nan")
                for i in range(self.plan.n)]

    def start(self) -> dict:
        self._t0 = self.time_fn()
        self._consumed = 0
        self._last_produced = 0
        return {"actual_rate_hz": self.rate_hz,
                "identity": {f"sim{i}": {"product_type": "NI-9234 (sim)",
                                         "serial_num": f"SIM{i:04d}"}
                             for i in range(1)}}

    def _produced(self) -> int:
        assert self._t0 is not None, "start() not called"
        return int((self.time_fn() - self._t0) * self.rate_hz)

    def avail(self) -> int:
        produced = self._produced()
        backlog = produced - self._consumed
        if backlog > self.capacity:
            lost = backlog - self.capacity
            self._consumed += lost          # oldest unread samples overwritten
            self._pending_overflow = True
            backlog = self.capacity
        self._last_produced = produced
        return max(0, backlog)

    def total_acquired(self) -> int:
        return self._last_produced

    def read_pos(self) -> int:
        return self._consumed

    def read_into(self, out: np.ndarray, n: int) -> None:
        if self._pending_overflow:
            self._pending_overflow = False
            raise Overflow(f"sim buffer overwrite (consumed jumped to {self._consumed})")
        idx = np.arange(self._consumed, self._consumed + n)
        t = idx / self.rate_hz
        for ch in range(self.plan.n):
            sim = self.sims[ch] if ch < len(self.sims) else None
            if self.plan.quantity[ch] == "force":
                sig = self._rng.normal(0.0, self.force_noise, n)
                if sim is not None:
                    sig += _force_signal(sim[0], t, self.force_peak, self.force_width_s)
            elif sim is None:
                sig = np.zeros(n, dtype=np.float64)
                for f, amp in self.tones:
                    sig += amp * np.sin(2 * np.pi * f * t + ch)
                sig += self._rng.normal(0.0, self.noise_g, n)
            else:
                sig = _spec_signal(sim[0], sim[1], t) + self._rng.normal(0.0, sim[0].noise_g, n)
            rng = self.plan.range_g[ch]
            if np.isfinite(rng):                  # the input saturates at the sensor's range
                np.clip(sig, -rng, rng, out=sig)
            out[ch, :n] = sig
        self._consumed += n

    def close(self) -> None:
        pass
