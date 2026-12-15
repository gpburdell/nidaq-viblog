"""Configuration for a wired NI DAQ session.

Two things come out of one YAML file:

* a viblog :class:`~viblog.config.SessionConfig` for everything the shared stack
  already understands (mode, processing, trigger, ring, control, poll, health) —
  loaded by viblog's own loader so its validation and defaults apply unchanged; and
* a :class:`NidaqConfig` for the NI-specific hardware table (chassis, rate,
  modules, per-channel sensor/IEPE/coupling) that only :class:`NidaqSource` reads.

The wired equivalent of SensorConnect's EEPROM (ARCHITECTURE.md §2) is this
YAML-owned sensor table: sensitivity, IEPE, coupling and orientation live here
because the module has no on-board sensor identity to read back (except TEDS,
probed in phase 1). Cross-cutting checks that need *both* halves — native-rate
coercion, and the ±0.5 g range of a 10 V/g sensor on a ±5 V input vs the trigger
threshold — live in :meth:`NidaqConfig.validate`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from viblog.config import NodeConfig, SessionConfig

from nidaq_viblog import rates

log = logging.getLogger(__name__)

# NI-9234 electrical facts used for config-time sanity checks (HARDWARE_NOTES,
# all (verify) on the bench). Input span is ±5 V; a sensor of S mV/g therefore
# saturates at (5000 / S) g.
NI9234_INPUT_VPK = 5.0

#: what a channel can measure, and the units each may be stored in. The first
#: unit of a quantity is its default.
QUANTITIES = {
    "acceleration": ("g",),
    "force": ("lbf", "N"),
    "voltage": ("V",),
}
#: what a channel is in a test: the excitation (a hammer, a force plate), a
#: response, or a reference (a sensor on the machine itself)
ROLES = ("excitation", "response", "reference")
BRIDGE_CONFIGS = ("full", "half", "quarter")


TEMPLATE = """\
# nidaq-viblog session configuration (wired NI DAQ / NI-9234)
site: bench                       # short site/job label; used in the session dir name
# time_zone: America/Denver       # the site's time zone, when this computer's clock is set
                                  # to another: reports and the live page then show site time
mode: record                      # record = full raw capture | monitor = metrics + triggered raw
project:
  type: human                     # what kind of job this is:
                                  #   basic          raw samples on demand; FFT / PSD
                                  #   human          occupant comfort on demand: RMS, DG11 ESPA
                                  #                  against the Table 4-1 limit, VC centiles
                                  #   equipment      sensitive equipment on demand: velocity,
                                  #                  VC curves, narrowband, rolling RMS
                                  #   monitor-human  long-term monitoring for occupant comfort:
                                  #                  1 s log, triggered waveforms (sets mode:
                                  #                  monitor; trigger rolls default to 2 s / 8 s)
  # occupancy: offices/residences/churches/schools   # DG11 Table 4-1 row the ESPA is judged by
  # limit_pct_g: 0.5              # or the limit itself, % g
  # vc: VC-A                      # equipment: the VC curve the equipment needs
  # raw_from_start: false         # record mode: write no raw until a sample is started
                                  # (live page, or `nidaq-viblog ctl set --raw on`); default true
# The older key `profile: ch34-footfall | ch6-sensitive-equipment` still works
# in place of `project:` (human / equipment; with mode: monitor, monitor-human).
output_dir: sessions
source: nidaq                     # selects the NI DAQ source (this project's default)

# Accelerometer configuration. Unlike the wireless kit (where SensorConnect owns
# rate/range in node EEPROM), a wired module has no sensor identity of its own:
# this table IS the sensor configuration, recorded verbatim in session.json.
nidaq:
  chassis: cDAQ1                  # chassis name from NI MAX (informational / provenance)
  rate_hz: 2560                   # MUST be a native NI-9234 rate: 51200/n, n=1..31.
                                  # 2560 (n=20) matches the NIH reference datasets exactly.
  bias_check: false               # DC-coupled IEPE bias read at startup. Leave OFF on the
                                  # NI-9234: it cannot DC-couple with IEPE on (DAQmx -201172)
  settle_s: 5                     # discard this many seconds after start (IEPE power-up /
                                  # AC-coupling transient, up to ~0.8 g on the bench)
  modules:                        # one entry per NI-9234; becomes a "node" (address = index)
    - device: cDAQ1Mod1           # NI-9234 device name from NI MAX
      # index: 1                  # optional node address (default: 1, 2, ... in order)
      channels:                   # free-text orientation is recorded in session.json
        - physical: ai0
          sensor: {model: PCB 393B05, sn: "12345", sensitivity_mv_per_g: 10000}
          iepe: true              # IEPE (ICP) excitation on
          excitation_a: 0.002     # excitation current, A (NI-9234 ~2 mA; (verify))
          coupling: ac            # ac (measurement) | dc
          orientation: "vertical (Z), slab midbay"
          # axis: z               # x, y or z: the axis this channel measures. Where it is
                                  # left out it is read from the orientation note.
          # location: "Level 3, bay C-4 midspan"   # where this sensor is, for the reports
          # position: N           # name of the point it is at (chalk mark, sketch)
          # distance_ft: 1.0      # how far that point is from ...
          # distance_from: foot A # ... this reference point
          # role: reference       # response (default) | reference (a sensor on the machine
                                  # itself) | excitation (a force channel)
          # group: A              # optional sensor label. Give every channel one when
                                  # more than one sensor is connected (e.g. two
                                  # triaxials = groups A and B, which may span modules;
                                  # three single-axis accelerometers = A, B and C);
                                  # the live view then shows one sensor at a time, the
                                  # heel-drop test and the reports name them by it.
                                  # Leave unset for a single sensor.
        # A force channel (an instrumented hammer, IEPE): stored in its own unit.
        # - physical: ai3
        #   quantity: force       # acceleration (default) | force | voltage
        #   unit: lbf             # force: lbf or N
        #   sensor: {model: "", sn: "", sensitivity_mv_per_unit: 0.98}   # mV per lbf
        #   iepe: true
        #   group: H              # its own name on the live page; its VC, RMS and band
        #                         # plots there mean nothing (they assume g)
    # A bridge module (NI-9237) for a force plate of load cells, in the same task:
    # - device: cDAQ1Mod3
    #   model: NI-9237
    #   channels:
    #     - physical: ai0
    #       quantity: force
    #       unit: lbf
    #       iepe: false
    #       bridge: {config: full, excitation_v: 2.5, nominal_ohm: 350,
    #                rated_output_mv_per_v: 2.0, capacity: 1000}   # capacity in `unit`
    #       # rated_output_mv_per_v: the change in reading from no load to `capacity`;
    #       # negative if the reading falls under load. zero_mv_per_v (optional): the
    #       # reading with nothing on it, taken off so an empty plate reads 0.
    #       # excitation_v: the NI-9237 gives 2.5, 3.3, 5 or 10 V but little power;
    #       # keep 2.5 V for load cells wired together unless their sheet allows more.
    #       group: P
# The sensor table of session.json (`sensors`) is made from the channels above:
# label = group, axis, model and serial number = sensor.model and sensor.sn.

# Optional, for profile ch6-sensitive-equipment: predicted V3 overlay (Eq. 6-3,
# inputs per DG11 Ch.6 — fn = min(f_b, f_g), W = effective panel weight)
# ch6_prediction:
#   fn_hz: 7.17
#   weight_kip: 74.5
#   beta: 0.05
#   phi: 1.0                      # phi_E * phi_W mode-shape product (Eq. 6-2)
#   speeds: [slow, moderate, fast]

raw:
  segment_seconds: 60             # one raw Parquet segment per this many seconds

processing:                       # windowed metrics (peak/RMS/1-3-octave) and the 1 s
                                  # DG11/VC summary (summary_1s/); stored in SI
  enabled: true                   # forced on in monitor mode
  window_s: 1.0                   # analysis window (50% overlap)
  hp_hz: 0.5                      # acceleration high-pass (IEST RP-NANO-201.1)
  modalities: [accel, vel]        # accel | vel | both; the 1 s summary needs both
                                  # (DG11 footfall from accel, VC from vel)
  vel_hp_hz: 1.0                  # high-pass around the velocity integration
  segment_seconds: 300            # metrics Parquet segment length (= crash-loss bound)
  bands: base 10                  # 1/3-octave bands: base 10 (every FFT line in one band)
                                  # | nominal (base-2 edges, as sessions before format 2)
  espa:                           # DG11 ESPA every second (summary_1s: espa_dg11_pct_g):
    enabled: true                 # hp_hz above, low-pass, running RMS at every sample
    lowpass_hz: 20                # DG11: 15 to 20 Hz
    tau_s: 1                      # running RMS time: 1 s (ISO 2631-2) or 2 s (Davis et al.)

trigger:                          # triggered raw capture (evaluated per window)
  enabled: false                  # monitor mode defaults this to true
  threshold_g: 0.01               # window peak acceleration, g (runtime-changeable)
  channels: []                    # e.g. [ai0] — empty = any channel (OR logic)
  pre_roll_s: 10                  # (2 with project type monitor-human)
  post_roll_s: 30                 # (8 with project type monitor-human)
  hold_off_s: 5                   # quiet time before an event closes

ring_seconds: 120                 # RAM ring buffer per module (must cover pre_roll; the
                                  # heel-drop test takes its records from it)

control:
  port: 47555                     # localhost control API for `nidaq-viblog ctl` and the web UI.
                                  # Arbitrary local port; must match `nidaq-viblog serve --ctl-port`
                                  # (both default to 47555). 0 = disabled.

poll_ms: 100                      # drain-loop cadence
health_interval_s: 5              # health-row / status-line cadence

# --- simulate mode -----------------------------------------------------------
# --simulate   viblog's built-in SimSource (ignores nidaq: above; proves the pipeline)
# --sim-nidaq  this project's NidaqSource on a simulated chassis: the modules and
#              channels of nidaq: above, each module given the signal of the node
#              below whose address is its index (rate and channels are nidaq:'s)
simulate:
  nodes:
    - address: 1
      sample_rate_hz: 2560
      n_channels: 1
      tones: [[12.5, 0.001], [50.0, 0.0005]]   # [freq_hz, peak_amplitude_g]
      gaps: []                                  # [[start_s, end_s], ...] dropouts (--simulate)
      bursts: []                                # [[start_s, end_s, freq_hz, peak_g], ...] transients
      # modes: [[6.4, 0.02, 0.03]]              # a floor that rings when hit: [Hz, g, damping ratio]
      # impact_every_s: 20                      # and is hit this often (a heel drop to try the test on)
"""


@dataclass
class SensorSpec:
    model: str = ""
    sn: str = ""
    sensitivity_mv_per_g: float = 0.0

    # ``sensitivity_mv_per_g`` is mV per unit of the channel: per g for an
    # accelerometer, per lbf or N for a force sensor. The name is the first use's.
    @property
    def range_g(self) -> float:
        """Full-scale range for this sensor on a ±5 V input, in the channel's
        unit (g for an accelerometer)."""
        if self.sensitivity_mv_per_g <= 0:
            return float("inf")
        return NI9234_INPUT_VPK * 1000.0 / self.sensitivity_mv_per_g


@dataclass
class ChannelConfig:
    physical: str                       # e.g. "ai0"
    sensor: SensorSpec = field(default_factory=SensorSpec)
    iepe: bool = True
    excitation_a: float = 0.002
    coupling: str = "ac"                # ac | dc
    orientation: str = ""
    group: str = ""                     # sensor label (e.g. "A"); "" = ungrouped
    axis: str = ""                      # x | y | z; "" = read from the orientation note
    location: str = ""                  # where the sensor is, for the reports
    quantity: str = "acceleration"      # acceleration | force | voltage
    unit: str = ""                      # "" = the quantity's default (g, lbf, V)
    role: str = ""                      # "" = excitation for force, else response
    position: str = ""                  # name of the point the sensor is at
    distance_ft: float | None = None    # how far that point is from distance_from
    distance_from: str = ""
    via: str = ""                       # "accel": build a force channel as an accel
                                        # channel (same numbers; bench fallback)
    bridge: dict | None = None          # NI-9237: config, excitation_v, nominal_ohm,
                                        # rated_output_mv_per_v, capacity, zero_mv_per_v

    def __post_init__(self) -> None:
        self.quantity = (self.quantity or "acceleration").strip().lower()
        if not self.unit and self.quantity in QUANTITIES:
            self.unit = QUANTITIES[self.quantity][0]
        if not self.role:
            self.role = "excitation" if self.quantity == "force" else "response"

    @property
    def range(self) -> float:
        """Full scale in the channel's unit: the capacity of a bridge sensor,
        the input span for a voltage, else input span / sensitivity."""
        if self.bridge:
            return float(self.bridge.get("capacity") or float("inf"))
        if self.quantity == "voltage":
            return NI9234_INPUT_VPK
        return self.sensor.range_g

    def facts(self) -> dict:
        """What the session keeps of this channel (the module's snapshot)."""
        rng = self.range
        out = {
            "model": self.sensor.model, "sn": self.sensor.sn,
            "quantity": self.quantity, "unit": self.unit, "role": self.role,
            "sensitivity_mv_per_unit": self.sensor.sensitivity_mv_per_g,
            "range": round(rng, 4) if rng != float("inf") else None,
            "iepe": self.iepe, "coupling": self.coupling,
            "excitation_a": self.excitation_a,
        }
        if self.quantity == "acceleration":       # the names sessions before this had
            out["sensitivity_mv_per_g"] = self.sensor.sensitivity_mv_per_g
            out["range_g"] = out["range"]
        for key in ("group", "axis", "location", "position", "distance_from", "via"):
            if getattr(self, key):
                out[key] = getattr(self, key)
        if self.distance_ft is not None:
            out["distance_ft"] = self.distance_ft
        if self.bridge:
            out["bridge"] = dict(self.bridge)
        return out

    @property
    def excitation_source(self) -> str:
        return "INTERNAL" if self.iepe else "NONE"


@dataclass
class ModuleConfig:
    device: str                         # e.g. "cDAQ1Mod1"
    index: int                          # synthesized int "node address" for the ledger
    channels: list[ChannelConfig] = field(default_factory=list)
    model: str = "NI-9234"              # NI-9234 (IEPE, voltage) | NI-9237 (bridge)

    def physical_channels(self) -> list[str]:
        return [f"{self.device}/{c.physical}" for c in self.channels]

    def channel_names(self) -> tuple[str, ...]:
        return tuple(c.physical for c in self.channels)

    def orientation_map(self) -> dict[str, str]:
        return {c.physical: c.orientation for c in self.channels if c.orientation}

    def group_map(self) -> dict[str, str]:
        return {c.physical: c.group for c in self.channels if c.group}


@dataclass
class NidaqConfig:
    chassis: str = "cDAQ1"
    rate_hz: float = 2560.0
    bias_check: bool = False
    settle_s: float = 5.0
    modules: list[ModuleConfig] = field(default_factory=list)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "NidaqConfig":
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        nd = raw.get("nidaq") or {}
        modules: list[ModuleConfig] = []
        for i, m in enumerate(nd.get("modules") or [], start=1):
            channels = []
            for ch in m.get("channels") or []:
                s = ch.get("sensor") or {}
                channels.append(ChannelConfig(
                    physical=str(ch["physical"]),
                    sensor=SensorSpec(
                        model=str(s.get("model", "")),
                        sn=str(s.get("sn", "")),
                        sensitivity_mv_per_g=float(
                            s.get("sensitivity_mv_per_unit",
                                  s.get("sensitivity_mv_per_g", 0.0)) or 0.0),
                    ),
                    iepe=bool(ch.get("iepe", not ch.get("bridge")
                                     and str(ch.get("quantity", "")).lower() != "voltage")),
                    excitation_a=float(ch.get("excitation_a", 0.002)),
                    coupling=str(ch.get("coupling", "ac")).lower(),
                    orientation=str(ch.get("orientation", "")),
                    group=str(ch.get("group", "") or ""),
                    axis=str(ch.get("axis", "") or "").strip().lower(),
                    location=str(ch.get("location", "") or ""),
                    quantity=str(ch.get("quantity", "") or ""),
                    unit=str(ch.get("unit", "") or ""),
                    role=str(ch.get("role", "") or "").strip().lower(),
                    position=str(ch.get("position", "") or ""),
                    distance_ft=(float(ch["distance_ft"])
                                 if ch.get("distance_ft") is not None else None),
                    distance_from=str(ch.get("distance_from", "") or ""),
                    via=str(ch.get("via", "") or "").strip().lower(),
                    bridge=(dict(ch["bridge"]) if ch.get("bridge") else None),
                ))
            modules.append(ModuleConfig(
                device=str(m["device"]),
                index=int(m.get("index", i)),
                channels=channels,
                model=str(m.get("model", "NI-9234") or "NI-9234"),
            ))
        cfg = cls(
            chassis=str(nd.get("chassis", "cDAQ1")),
            rate_hz=float(nd.get("rate_hz", 2560)),
            bias_check=bool(nd.get("bias_check", False)),
            settle_s=float(nd.get("settle_s", 5.0)),
            modules=modules,
        )
        return cfg

    def validate(self, session: SessionConfig) -> list[str]:
        """Raise on hard errors; return a list of soft warnings for the operator."""
        warnings: list[str] = []
        if not self.modules:
            raise ValueError("nidaq.modules is empty — declare at least one NI-9234 module")
        if any(not m.channels for m in self.modules):
            raise ValueError("every nidaq module must declare at least one channel")

        # Sensor groups: all or nothing, so no channel drops out of a grouped view.
        all_ch = [(m.device, c) for m in self.modules for c in m.channels]
        ungrouped = [f"{d}/{c.physical}" for d, c in all_ch if not c.group]
        if len(ungrouped) != len(all_ch) and ungrouped:
            raise ValueError(
                "nidaq: some channels have a 'group' and some do not — give every "
                f"channel a group (or none). Missing on: {', '.join(ungrouped)}")
        devices = [m.device for m in self.modules]
        if len(set(devices)) != len(devices):
            raise ValueError(f"module devices must be unique, got {devices}")

        # Distinct module indices (they become node addresses in the ledger).
        indices = [m.index for m in self.modules]
        if len(set(indices)) != len(indices):
            raise ValueError(f"module indices must be unique, got {indices}")

        # Rate must be on the NI-9234 ladder, else the driver silently coerces it.
        if not rates.is_native(self.rate_hz):
            coerced = rates.nearest_native_rate(self.rate_hz)
            raise ValueError(
                f"rate_hz={self.rate_hz} is not a native NI-9234 rate (51200/n). "
                f"The driver would coerce it to {coerced:.4f} S/s. "
                f"Pick a native rate (e.g. 2560, 12800, 25600, 51200).")

        for m in self.modules:
            for c in m.channels:
                s = c.sensor
                where = f"{m.device}/{c.physical}"
                if c.quantity not in QUANTITIES:
                    raise ValueError(f"{where}: quantity must be one of "
                                     f"{', '.join(QUANTITIES)}, got {c.quantity!r}")
                if c.unit not in QUANTITIES[c.quantity]:
                    raise ValueError(f"{where}: unit of a {c.quantity} channel must be "
                                     f"{' or '.join(QUANTITIES[c.quantity])}, got {c.unit!r}")
                if c.role not in ROLES:
                    raise ValueError(f"{where}: role must be one of {', '.join(ROLES)}, "
                                     f"got {c.role!r}")
                if c.via not in ("", "accel"):
                    raise ValueError(f"{where}: via must be 'accel' or left out, got {c.via!r}")
                if c.bridge:
                    b = c.bridge
                    if c.quantity != "force":
                        raise ValueError(f"{where}: a bridge channel measures force here "
                                         f"(quantity: force)")
                    if c.iepe:
                        raise ValueError(f"{where}: a bridge channel has no IEPE (iepe: false)")
                    if str(b.get("config", "full")).lower() not in BRIDGE_CONFIGS:
                        raise ValueError(f"{where}: bridge.config must be one of "
                                         f"{', '.join(BRIDGE_CONFIGS)}")
                    for key in ("excitation_v", "nominal_ohm", "capacity"):
                        if not float(b.get(key) or 0) > 0:
                            raise ValueError(f"{where}: bridge.{key} must be a positive number")
                    # negative where the bridge reads negative under load (bench,
                    # 2026-12-15: the heel-drop plate does), so force comes out positive
                    if float(b.get("rated_output_mv_per_v") or 0) == 0:
                        raise ValueError(f"{where}: bridge.rated_output_mv_per_v must not be 0")
                    try:
                        float(b.get("zero_mv_per_v") or 0)
                    except (TypeError, ValueError):
                        raise ValueError(f"{where}: bridge.zero_mv_per_v must be a number") from None
                    if "9237" not in m.model:
                        warnings.append(f"{where}: a bridge channel on a module said to be "
                                        f"{m.model} - bridges need an NI-9237 (model: NI-9237)")
                elif "9237" in m.model:
                    raise ValueError(f"{where}: an NI-9237 channel needs a bridge: table")
                if c.iepe and s.sensitivity_mv_per_g <= 0:
                    raise ValueError(
                        f"{m.device}/{c.physical}: IEPE channel needs a positive "
                        f"sensor.sensitivity_mv_per_g (sensitivity_mv_per_unit for a "
                        f"force channel)")
                if c.axis not in ("", "x", "y", "z"):
                    raise ValueError(
                        f"{m.device}/{c.physical}: axis must be x, y or z, got {c.axis!r}")
                if c.coupling not in ("ac", "dc"):
                    raise ValueError(
                        f"{m.device}/{c.physical}: coupling must be 'ac' or 'dc', "
                        f"got {c.coupling!r}")
                # Sensitivity sanity: seismic IEPE accelerometers are ~10..1000 mV/g.
                if (c.quantity == "acceleration" and s.sensitivity_mv_per_g
                        and not (1.0 <= s.sensitivity_mv_per_g <= 100_000.0)):
                    warnings.append(
                        f"{m.device}/{c.physical}: sensitivity {s.sensitivity_mv_per_g} mV/g "
                        f"looks out of range for an accelerometer — double-check units")

        # Range-vs-threshold: a 10 V/g sensor on ±5 V clips at ±0.5 g, so a trigger
        # threshold near that is unreachable (ARCHITECTURE.md §3, HARDWARE_NOTES).
        if session.trigger.enabled:
            thr = session.trigger.threshold_g
            for m in self.modules:
                for c in m.channels:
                    if c.quantity != "acceleration":
                        continue
                    rng = c.sensor.range_g
                    if thr >= 0.8 * rng:
                        warnings.append(
                            f"{m.device}/{c.physical}: trigger threshold {thr} g is within "
                            f"80% of the sensor's ±{rng:.3g} g range ({c.sensor.sensitivity_mv_per_g} "
                            f"mV/g on ±{NI9234_INPUT_VPK} V) — exceedances may be unreachable "
                            f"or clipped")
        if any("9237" in m.model for m in self.modules):
            warnings.append(
                "an NI-9237 shares the task with the NI-9234s: check on the bench that the "
                f"task runs at {self.rate_hz:g} S/s, and allow for a fixed delay between "
                "the two kinds of module (their input filters differ)")
        return warnings


def load(path: str | Path) -> tuple[SessionConfig, NidaqConfig]:
    """Load a wired session config: (viblog SessionConfig, NidaqConfig). The
    loader's warnings go to the log."""
    session, nidaq, warnings = load_checked(path)
    for w in warnings:
        log.warning("config: %s", w)
    return session, nidaq


def load_checked(path: str | Path) -> tuple[SessionConfig, NidaqConfig, list[str]]:
    """As :func:`load`, with the warnings handed back instead of logged (the
    setup form shows them).

    The viblog loader owns the shared sections (and ignores the ``nidaq:`` key);
    NidaqConfig owns the hardware table. We then graft the module table onto the
    SessionConfig as synthesized nodes so orientation and the module→address map
    flow through session.json and the live UI unchanged.
    """
    session = SessionConfig.load(path)
    nidaq = NidaqConfig.from_yaml(path)
    warnings = nidaq.validate(session)
    # Synthesized viblog nodes (address = module index) carry orientation forward.
    session.nodes = [
        NodeConfig(address=m.index, orientation=m.orientation_map(), groups=m.group_map())
        for m in nidaq.modules
    ]
    # Again, now that the modules are there: a `sensors:` table (node = module
    # index, channels = ai names) names its channels' groups, as it does in viblog.
    session.validate()
    return session, nidaq, warnings
