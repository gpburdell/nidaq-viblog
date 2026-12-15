"""Setups: the sensor table of a test, filled in on a form and kept as a file.

A setup is one run configuration: which sensor is on which input, its model,
serial number and sensitivity, where it sits, and where the hammer hits and
heel drops are made. The form (``/setup`` of ``nidaq-viblog serve``) works on a
plain document, sensor by sensor; this module turns that document into the
YAML that ``nidaq-viblog run --config`` takes and back, checks it with the same
loader the run uses, and compares it with the recording that is running.

The document the form works on::

    {"name": "lab_a_1", "site": "lab_a", "chassis": "cDAQ2", "rate_hz": 5120,
     "settle_s": 20,
     "modules": [{"device": "cDAQ2Mod1", "model": "NI-9234", "index": 1}, ...],
     "sensors": [
        {"label": "N", "kind": "accelerometer", "model": "...", "sn": "...",
         "use": true, "position": "A1", "location": "slab, 2 ft east of C-4",
         "channels": [{"device": "cDAQ2Mod1", "physical": "ai0", "axis": "x",
                       "sensitivity": 1022.5, "unit": "g"}, ...]},
        {"label": "H", "kind": "hammer", ...},        # IEPE force: mV per lbf or N
        {"label": "P", "kind": "plate", ...}],        # bridge: channel["bridge"]
     "points": [{"name": "H1", "kind": "hammer", "where": "...", "note": ""}],
     "notes": "...",
     "base": {...}}        # the rest of the run configuration, kept as it was

A sensor with ``use: false`` is kept in the file (under ``setup.unused``) and
left out of the run. The field notes (``points``, ``notes``) are under
``setup:`` too; viblog's loader does not read that key.
"""

from __future__ import annotations

import copy
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

import yaml

from nidaq_viblog import config as nconfig

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
PHYSICAL_RE = re.compile(r"^ai\d+$")
KINDS = ("accelerometer", "hammer", "plate", "voltage")
POINT_KINDS = ("accelerometer", "hammer", "heel drop", "other")
MODULE_MODELS = ("NI-9234", "NI-9237")
FORCE_UNITS = nconfig.QUANTITIES["force"]

#: the run configuration a setup made from nothing starts with (the bench set
#: of 2026-12-15: samples on demand, 10 s raw segments so a sample can be read
#: seconds after Stop)
DEFAULT_BASE: dict = {
    "mode": "record",
    "project": {"type": "equipment", "vc": "VC-A", "raw_from_start": False},
    "output_dir": "sessions",
    "source": "nidaq",
    "raw": {"segment_seconds": 10},
    "processing": {"window_s": 1.0, "hp_hz": 0.5, "modalities": ["accel", "vel"],
                   "bands": "base 10"},
    "ring_seconds": 60,
    "control": {"port": 47555},
    "poll_ms": 100,
    "health_interval_s": 5,
}
DEFAULT_BRIDGE = {"config": "full", "excitation_v": 2.5, "nominal_ohm": 350,
                  "rated_output_mv_per_v": 2.0, "zero_mv_per_v": 0.0, "capacity": 1000}

#: keys of a channel in the YAML that the form sets itself; any other key of a
#: channel that was read from a file is carried along untouched
_FORM_KEYS = {"physical", "sensor", "quantity", "unit", "axis", "group", "position",
              "location", "bridge", "iepe", "coupling"}


def _num(value):
    """A number as the YAML should hold it: 5120 and not 5120.0."""
    f = float(value)
    return int(f) if f.is_integer() and abs(f) < 1e15 else f


def _kind_of(ch: dict) -> str:
    if ch.get("bridge"):
        return "plate"
    q = str(ch.get("quantity") or "").strip().lower()
    return {"force": "hammer", "voltage": "voltage"}.get(q, "accelerometer")


def _slot(device: str, fallback: int) -> int:
    m = re.search(r"Mod(\d+)$", device or "")
    return int(m.group(1)) if m else fallback


# --------------------------------------------------------------------------- #
# file -> document
# --------------------------------------------------------------------------- #

def from_config(raw: dict, name: str = "") -> dict:
    """The form's document of a run configuration (a parsed YAML file)."""
    raw = copy.deepcopy(raw or {})
    nd = raw.pop("nidaq", None) or {}
    kept = raw.pop("setup", None) or {}
    site = str(raw.pop("site", "") or "")
    time_zone = str(raw.pop("time_zone", "") or "")

    modules, sensors, by_key = [], [], {}
    for i, m in enumerate(nd.get("modules") or [], start=1):
        device = str(m.get("device", ""))
        modules.append({"device": device,
                        "model": str(m.get("model", "NI-9234") or "NI-9234"),
                        "index": int(m.get("index", i))})
        for ch in m.get("channels") or []:
            s = ch.get("sensor") or {}
            kind = _kind_of(ch)
            label = str(ch.get("group", "") or "")
            model, sn = str(s.get("model", "") or ""), str(s.get("sn", "") or "")
            # one sensor = the channels that share a label, a kind, a model and a
            # serial number; a channel without a label is a sensor of its own
            key = (label, kind, model, sn) if label else (device, str(ch.get("physical")))
            sensor = by_key.get(key)
            if sensor is None:
                sensor = by_key[key] = {"label": label, "kind": kind, "model": model,
                                        "sn": sn, "use": True, "position": "",
                                        "location": "", "channels": []}
                sensors.append(sensor)
            sensor["position"] = sensor["position"] or str(ch.get("position", "") or "")
            sensor["location"] = sensor["location"] or str(ch.get("location", "") or "")
            sens = s.get("sensitivity_mv_per_unit", s.get("sensitivity_mv_per_g"))
            quantity = str(ch.get("quantity") or "acceleration").strip().lower()
            entry = {
                "device": device, "physical": str(ch.get("physical", "")),
                "axis": str(ch.get("axis", "") or "").strip().lower(),
                "sensitivity": (_num(sens) if sens not in (None, "") else None),
                "unit": str(ch.get("unit", "") or
                            nconfig.QUANTITIES.get(quantity, ("",))[0]),
                "iepe": bool(ch.get("iepe", kind in ("accelerometer", "hammer"))),
                "coupling": str(ch.get("coupling", "ac") or "ac").lower(),
            }
            if ch.get("bridge"):
                entry["bridge"] = dict(ch["bridge"])
            extra = {k: v for k, v in ch.items() if k not in _FORM_KEYS}
            if extra:
                entry["extra"] = extra
            sensor["channels"].append(entry)

    have = {m["device"] for m in modules}
    for m in kept.get("modules") or []:     # modules the setup leaves unused
        if isinstance(m, dict) and m.get("device") and m["device"] not in have:
            modules.append({"device": str(m["device"]),
                            "model": str(m.get("model") or "NI-9234"),
                            "index": int(m.get("index") or _slot(str(m["device"]), 0))})
    modules.sort(key=lambda m: (m["index"], m["device"]))
    for s in kept.get("unused") or []:
        if isinstance(s, dict):
            sensors.append({**s, "use": False})
    points = [{"name": str(p.get("name", "") or ""), "kind": str(p.get("kind", "") or "other"),
               "where": str(p.get("where", "") or ""), "note": str(p.get("note", "") or "")}
              for p in kept.get("points") or [] if isinstance(p, dict)]
    return {
        "name": name or str(kept.get("name", "") or ""),
        "site": site, "time_zone": time_zone,
        "chassis": str(nd.get("chassis", "cDAQ1")),
        "rate_hz": _num(nd.get("rate_hz", 5120)),
        "settle_s": _num(nd.get("settle_s", 20)),
        "bias_check": bool(nd.get("bias_check", False)),
        "modules": modules, "sensors": sensors, "points": points,
        "notes": str(kept.get("notes", "") or ""),
        "base": raw,
    }


def blank(name: str = "") -> dict:
    """A document with nothing connected, to start a setup from."""
    return from_config({"site": "", "nidaq": {"chassis": "", "rate_hz": 5120, "settle_s": 20},
                        **copy.deepcopy(DEFAULT_BASE)}, name)


# --------------------------------------------------------------------------- #
# document -> file
# --------------------------------------------------------------------------- #

def _channel_yaml(sensor: dict, ch: dict) -> dict:
    kind = sensor.get("kind")
    out: dict = {"physical": str(ch.get("physical", ""))}
    if kind in ("hammer", "plate"):
        out["quantity"] = "force"
        out["unit"] = str(ch.get("unit") or "lbf")
    elif kind == "voltage":
        out["quantity"] = "voltage"
    spec: dict = {"model": str(sensor.get("model", "") or ""),
                  "sn": str(sensor.get("sn", "") or "")}
    if kind == "accelerometer":
        spec["sensitivity_mv_per_g"] = _num(ch.get("sensitivity") or 0)
    elif kind == "hammer":
        spec["sensitivity_mv_per_unit"] = _num(ch.get("sensitivity") or 0)
    out["sensor"] = spec
    if kind == "plate":
        out["iepe"] = False
        out["bridge"] = {k: (v if k == "config" else _num(v or 0))
                         for k, v in {**DEFAULT_BRIDGE, **(ch.get("bridge") or {})}.items()}
    else:
        out["iepe"] = bool(ch.get("iepe", kind != "voltage"))
        out["coupling"] = str(ch.get("coupling") or "ac").lower()
    if kind == "accelerometer" and ch.get("axis"):
        out["axis"] = str(ch["axis"]).lower()
    if sensor.get("label"):
        out["group"] = str(sensor["label"])
    if sensor.get("position"):
        out["position"] = str(sensor["position"])
    if sensor.get("location"):
        out["location"] = str(sensor["location"])
    for k, v in (ch.get("extra") or {}).items():
        out.setdefault(k, v)
    return out


def to_config(doc: dict) -> dict:
    """The run configuration of a document (what is written as YAML)."""
    base = copy.deepcopy(doc.get("base") or DEFAULT_BASE)
    modules = [dict(m) for m in doc.get("modules") or []]
    used_index: set[int] = set()
    for i, m in enumerate(modules, start=1):
        # the module's number stays its slot whichever modules a setup uses, so
        # "module 3" is the same module in every session of the job
        idx = int(m.get("index") or _slot(str(m.get("device", "")), i))
        while idx in used_index:
            idx += 1
        used_index.add(idx)
        m["index"] = idx
    by_device: dict[str, list] = {str(m.get("device", "")): [] for m in modules}
    for s in doc.get("sensors") or []:
        if not s.get("use", True):
            continue
        for ch in s.get("channels") or []:
            by_device.setdefault(str(ch.get("device", "")), []).append(_channel_yaml(s, ch))

    def ai_number(c: dict) -> tuple:
        m = re.search(r"(\d+)$", c["physical"])
        return (int(m.group(1)) if m else 0, c["physical"])

    mod_yaml = []
    known = {str(m.get("device", "")): m for m in modules}
    for device, channels in by_device.items():
        if not channels:
            continue                      # a module no sensor of this setup is on
        m = known.get(device) or {"device": device, "model": "NI-9234",
                                  "index": _slot(device, len(mod_yaml) + 1)}
        entry: dict = {"device": device, "index": int(m["index"])}
        if str(m.get("model") or "NI-9234") != "NI-9234":
            entry["model"] = str(m["model"])
        entry["channels"] = sorted(channels, key=ai_number)
        mod_yaml.append(entry)
    mod_yaml.sort(key=lambda m: m["index"])

    out: dict = {"site": str(doc.get("site", "") or "")}
    if doc.get("time_zone"):
        out["time_zone"] = str(doc["time_zone"])
    head = ("mode", "project", "profile", "output_dir", "source")
    for k in head:
        if k in base:
            out[k] = base.pop(k)
    out["nidaq"] = {
        "chassis": str(doc.get("chassis", "") or ""),
        "rate_hz": _num(doc.get("rate_hz") or 0),
        "bias_check": bool(doc.get("bias_check", False)),
        "settle_s": _num(doc.get("settle_s") or 0),
        "modules": mod_yaml,
    }
    out.update(base)
    setup: dict = {"name": str(doc.get("name", "") or ""),
                   # every module of the chassis, so a setup that leaves one out
                   # still offers its inputs when it is opened again
                   "modules": [{"device": str(m.get("device", "")),
                                "model": str(m.get("model") or "NI-9234"),
                                "index": int(m["index"])} for m in modules],
                   "points": [{"name": str(p.get("name", "") or ""),
                               "kind": str(p.get("kind", "") or "other"),
                               "where": str(p.get("where", "") or ""),
                               "note": str(p.get("note", "") or "")}
                              for p in doc.get("points") or []],
                   "notes": str(doc.get("notes", "") or "")}
    unused = [{k: v for k, v in s.items() if k != "use"}
              for s in doc.get("sensors") or [] if not s.get("use", True)]
    if unused:
        setup["unused"] = unused
    out["setup"] = setup
    return out


def to_yaml(doc: dict, when: datetime | None = None) -> str:
    when = when or datetime.now()
    name = str(doc.get("name", "") or "setup")
    head = (f"# Setup \"{name}\", written by the setup form of nidaq-viblog on "
            f"{when:%Y-%m-%d %H:%M}.\n"
            "# Change it on the form (/setup of `nidaq-viblog serve`): a save there writes\n"
            "# this file again, and comments typed here are lost.\n"
            "#\n"
            f"#   uv run nidaq-viblog run --config setups/{name}.yaml\n"
            "#\n"
            "# `setup:` at the end holds the field notes (where the sensors, the hammer\n"
            "# hits and the heel drops are) and the sensors on file that this setup does\n"
            "# not use. The run does not read it; a copy of this file goes into the\n"
            "# session folder as setup.yaml.\n\n")
    return head + yaml.safe_dump(to_config(doc), sort_keys=False, allow_unicode=True,
                                 default_flow_style=False, width=100)


# --------------------------------------------------------------------------- #
# checks
# --------------------------------------------------------------------------- #

def _positive(value) -> bool:
    try:
        return float(value) > 0
    except (TypeError, ValueError):
        return False


def _sensor_name(s: dict, i: int) -> str:
    return f"sensor {s.get('label') or '#' + str(i + 1)}"


def _loads(text: str):
    """Run the text through the loader a run uses: (session, nidaq, warnings)."""
    fd, tmp = tempfile.mkstemp(suffix=".yaml", prefix="nidaq_setup_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        return nconfig.load_checked(tmp)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def check(doc: dict) -> dict:
    """What is wrong with a document (it cannot be run) and what to look at
    again: ``{"errors": [...], "warnings": [...]}``."""
    errors: list[str] = []
    warnings: list[str] = []
    name = str(doc.get("name", "") or "")
    if not NAME_RE.match(name):
        errors.append("setup name: letters, digits, _ . and - only, no spaces "
                      "(it becomes the file name)")
    if not str(doc.get("site", "") or "").strip():
        errors.append("site: give the job or place (it names the session folders)")
    if not str(doc.get("chassis", "") or "").strip():
        errors.append("chassis: give its name (Read the chassis fills it in)")
    if not _positive(doc.get("rate_hz")):
        errors.append("sample rate: give a number")

    modules = {str(m.get("device", "")): str(m.get("model") or "NI-9234")
               for m in doc.get("modules") or []}
    if not modules:
        errors.append("modules: none listed (Read the chassis, or add them)")
    for device, model in modules.items():
        if not device:
            errors.append("a module has no device name")
        if model not in MODULE_MODELS:
            errors.append(f"{device}: module type must be one of {', '.join(MODULE_MODELS)}")

    used = [(i, s) for i, s in enumerate(doc.get("sensors") or []) if s.get("use", True)]
    if not used:
        errors.append("no sensor is in use: tick 'in use' on the sensors that are connected")
    taken: dict[tuple, str] = {}
    labels: dict[str, list[str]] = {}
    for i, s in used:
        who = _sensor_name(s, i)
        kind = s.get("kind")
        if kind not in KINDS:
            errors.append(f"{who}: kind must be one of {', '.join(KINDS)}")
            continue
        label = str(s.get("label", "") or "").strip()
        if not label:
            errors.append(f"{who}: give it a label (N, F, H, P ...); the live page and "
                          "the reports name the sensor by it")
        else:
            labels.setdefault(label, []).append(f"{s.get('model') or kind} {s.get('sn') or ''}".strip())
        channels = s.get("channels") or []
        if not channels:
            errors.append(f"{who}: no input chosen")
        axes = [str(c.get("axis") or "") for c in channels]
        if kind == "accelerometer":
            if any(a not in ("", "x", "y", "z") for a in axes):
                errors.append(f"{who}: an axis must be x, y or z")
            named = [a for a in axes if a]
            if len(set(named)) != len(named):
                errors.append(f"{who}: two of its channels have the same axis")
            if len(channels) > 1 and len(named) != len(channels):
                errors.append(f"{who}: give every channel its axis")
            elif len(channels) == 1 and not named:
                warnings.append(f"{who}: no axis given (x, y or z); the reports cannot "
                                "tell vertical from horizontal")
        for c in channels:
            device, physical = str(c.get("device", "") or ""), str(c.get("physical", "") or "")
            where = f"{who} ({device or '?'}/{physical or '?'})"
            if not device or not physical:
                errors.append(f"{who}: choose the module and input of every channel")
                continue
            if device not in modules:
                errors.append(f"{where}: {device} is not in the list of modules")
                continue
            if not PHYSICAL_RE.match(physical):
                errors.append(f"{where}: the input is written ai0, ai1 ...")
            if (device, physical) in taken:
                errors.append(f"{where}: this input is also given to {taken[(device, physical)]}")
            taken[(device, physical)] = who
            is_bridge_module = "9237" in modules[device]
            if kind == "plate" and not is_bridge_module:
                errors.append(f"{where}: a plate of load cells needs the bridge module "
                              f"(NI-9237); {device} is an {modules[device]}")
            if kind != "plate" and is_bridge_module:
                errors.append(f"{where}: {device} is the bridge module (NI-9237); an IEPE "
                              "sensor goes on an NI-9234")
            if kind in ("accelerometer", "hammer") and not _positive(c.get("sensitivity")):
                per = "g" if kind == "accelerometer" else (c.get("unit") or "lbf")
                errors.append(f"{where}: give the sensitivity, mV per {per}, from the "
                              "calibration sheet")
            if kind in ("hammer", "plate") and (c.get("unit") or "lbf") not in FORCE_UNITS:
                errors.append(f"{where}: force is stored in {' or '.join(FORCE_UNITS)}")
    for label, who in labels.items():
        if len(who) > 1:
            warnings.append(f"label {label} is used by {len(who)} sensors ({'; '.join(who)}): "
                            "the live page shows them as one")

    seen_points: set[str] = set()
    for p in doc.get("points") or []:
        pname = str(p.get("name", "") or "").strip()
        if not pname:
            errors.append("field notes: a point has no name")
        elif pname in seen_points:
            errors.append(f"field notes: point {pname} is listed twice")
        seen_points.add(pname)
        if p.get("kind") not in POINT_KINDS:
            errors.append(f"field notes: point {pname or '?'}: kind must be one of "
                          f"{', '.join(POINT_KINDS)}")
    for i, s in used:
        pos = str(s.get("position", "") or "").strip()
        if s.get("kind") == "accelerometer" and not pos and not str(s.get("location") or "").strip():
            warnings.append(f"{_sensor_name(s, i)}: no position noted")

    if not errors:
        # the same loader the run uses has the last word
        try:
            _, _, more = _loads(to_yaml(doc))
            warnings.extend(w for w in more if "check on the bench" not in w)
        except (ValueError, KeyError, TypeError) as e:
            errors.append(str(e))
    return {"errors": errors, "warnings": warnings}


# --------------------------------------------------------------------------- #
# files
# --------------------------------------------------------------------------- #

class SetupStore:
    """The setups of a job: ``<root>/setups/*.yaml``. Run configurations lying
    in ``<root>`` itself (the presets) can be opened to start a setup from."""

    def __init__(self, root: str | Path = ".", folder: str = "setups") -> None:
        self.root = Path(root)
        self.dir = self.root / folder

    def path(self, name: str) -> Path:
        if not NAME_RE.match(name or ""):
            raise ValueError("setup name: letters, digits, _ . and - only")
        return self.dir / f"{name}.yaml"

    def command(self, name: str) -> str:
        return f"uv run nidaq-viblog run --config {self.dir.name}/{name}.yaml"

    @staticmethod
    def _summary(path: Path) -> dict:
        out = {"name": path.stem, "file": path.name,
               "saved": datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")}
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            if not isinstance(raw, dict) or "nidaq" not in raw:
                return {}
            doc = from_config(raw, path.stem)
            out["site"] = doc["site"]
            out["sensors"] = [
                {"label": s["label"], "kind": s["kind"], "model": s["model"], "sn": s["sn"]}
                for s in doc["sensors"] if s.get("use", True)]
        except Exception as e:  # noqa: BLE001 - one bad file must not hide the others
            out["error"] = f"{type(e).__name__}: {e}"
        return out

    def list(self) -> dict:
        setups = [self._summary(p) for p in sorted(self.dir.glob("*.yaml"))] if self.dir.is_dir() else []
        presets = [self._summary(p) for p in sorted(self.root.glob("*.yaml"))]
        return {"folder": str(self.dir), "setups": [s for s in setups if s],
                "presets": [s for s in presets if s]}

    def open(self, name: str, preset: bool = False) -> dict:
        if not NAME_RE.match(name or ""):
            raise ValueError("setup name: letters, digits, _ . and - only")
        path = (self.root if preset else self.dir) / f"{name}.yaml"
        if not path.is_file():
            raise FileNotFoundError(f"no such setup: {path}")
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        doc = from_config(raw, name)
        doc["from_preset"] = bool(preset)
        return doc

    def save(self, doc: dict, overwrite: bool = False) -> dict:
        result = check(doc)
        if result["errors"]:
            return {"ok": False, **result}
        path = self.path(str(doc["name"]))
        if path.exists() and not overwrite:
            return {"ok": False, "exists": True, "errors": [
                f"{path.name} is already there: saving replaces it"], "warnings": result["warnings"]}
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".yaml.tmp")
        tmp.write_text(to_yaml(doc), encoding="utf-8")
        os.replace(tmp, path)
        return {"ok": True, "file": str(path), "name": doc["name"],
                "command": self.command(str(doc["name"])), **result}


# --------------------------------------------------------------------------- #
# what the chassis has, and what the recording that is running was started with
# --------------------------------------------------------------------------- #

def read_hardware() -> dict:
    """The NI-DAQmx devices of this computer (works while a run holds them)."""
    try:
        import nidaqmx.system
        system = nidaqmx.system.System.local()
        devices = []
        for d in system.devices:
            row = {"name": d.name, "product_type": str(d.product_type), "serial": None,
                   "simulated": False, "chassis": "", "inputs": 0}
            for key, get in (("serial", lambda: d.dev_serial_num),
                             ("simulated", lambda: bool(d.is_simulated)),
                             ("inputs", lambda: len(list(d.ai_physical_chans))),
                             ("chassis", lambda: d.compact_daq_chassis_device.name)):
                try:
                    row[key] = get()
                except Exception:  # noqa: BLE001 - a chassis has no chassis of its own
                    pass
            devices.append(row)
        v = system.driver_version
        return {"ok": True, "devices": devices,
                "driver": f"{v.major_version}.{v.minor_version}.{v.update_version}"}
    except Exception as e:  # noqa: BLE001 - no driver, no chassis: say so on the page
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "devices": []}


def modules_of(hardware: dict, chassis: str = "") -> dict:
    """The module list a chassis gives the form: its real modules, in slot order."""
    devices = [d for d in hardware.get("devices") or [] if d.get("chassis")]
    real = [d for d in devices if not d.get("simulated")] or devices
    names = sorted({d["chassis"] for d in real})
    chosen = chassis if chassis in names else (names[0] if names else "")
    mods = []
    for i, d in enumerate(sorted((d for d in real if d["chassis"] == chosen),
                                 key=lambda d: _slot(d["name"], 99)), start=1):
        mods.append({"device": d["name"], "index": _slot(d["name"], i),
                     "model": "NI-9237" if "9237" in d["product_type"] else
                              "NI-9234" if "9234" in d["product_type"] else d["product_type"],
                     "serial": d.get("serial"), "inputs": d.get("inputs") or 0})
    return {"chassis": chosen, "chassis_found": names, "modules": mods}


def compare_hardware(doc: dict, hardware: dict) -> dict:
    """Is each module the setup names there, and of the type it says?"""
    if not hardware.get("ok"):
        return {"ok": False, "rows": [], "text": "NI-DAQmx could not be asked: "
                + str(hardware.get("error", ""))}
    by_name = {d["name"]: d for d in hardware.get("devices") or []}
    needed = {str(c.get("device", "")) for s in doc.get("sensors") or []
              if s.get("use", True) for c in s.get("channels") or []}
    rows, bad = [], 0
    for m in doc.get("modules") or []:
        device, model = str(m.get("device", "")), str(m.get("model") or "NI-9234")
        if device not in needed:
            continue
        d = by_name.get(device)
        digits = re.sub(r"\D", "", model)
        if d is None:
            state, found = "missing", "not found"
        elif digits and digits not in d["product_type"]:
            state, found = "different", f"{d['product_type']} sn {d.get('serial')}"
        else:
            state, found = "same", f"{d['product_type']} sn {d.get('serial')}"
            if d.get("simulated"):
                state, found = "different", found + " (a simulated device)"
            elif d.get("chassis") and d["chassis"] != str(doc.get("chassis", "")):
                state, found = "different", found + f" in chassis {d['chassis']}"
        bad += state != "same"
        rows.append({"device": device, "setup": model, "found": found, "state": state})
    text = ("every module of the setup is connected" if rows and not bad else
            f"{bad} module{'s' if bad != 1 else ''} of the setup not as expected" if rows else
            "the setup uses no module")
    return {"ok": bool(rows) and not bad, "rows": rows, "text": text}


#: the facts of a channel that are compared, in the order they are shown
_COMPARED = ("group", "axis", "quantity", "unit", "model", "sn",
             "sensitivity_mv_per_unit", "iepe", "coupling", "position", "location",
             "bridge")
_LABELS = {"group": "label", "sn": "serial no.", "sensitivity_mv_per_unit": "sensitivity",
           "iepe": "IEPE", "location": "where"}


def setup_facts(doc: dict) -> dict:
    """{"cDAQ2Mod1/ai0": facts} of the channels a document would run, as the
    session keeps them (``ChannelConfig.facts``), and the rate asked for."""
    _, nidaq, _ = _loads(to_yaml(doc))
    return {f"{m.device}/{c.physical}": c.facts()
            for m in nidaq.modules for c in m.channels}


def session_facts(session_doc: dict) -> dict:
    """{"cDAQ2Mod1/ai0": facts} of a session, each with ``node`` (the module's
    number in the session) and ``channel`` (ai0) added."""
    out = {}
    for n in session_doc.get("nodes") or []:
        snap = n.get("snapshot") or {}
        device = snap.get("device") or f"module {n.get('address')}"
        for ai, facts in (snap.get("sensors") or {}).items():
            out[f"{device}/{ai}"] = {**facts, "node": n.get("address"), "channel": ai}
    return out


def _same(a, b) -> bool:
    if isinstance(a, dict) or isinstance(b, dict):
        a, b = a or {}, b or {}
        return all(_same(a.get(k), b.get(k)) for k in set(a) | set(b))
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) == bool(b)
    try:
        fa, fb = float(a), float(b)
        return abs(fa - fb) <= 1e-9 * max(1.0, abs(fa), abs(fb))
    except (TypeError, ValueError):
        return (a or "") == (b or "")


def _show(value) -> str:
    if value in (None, ""):
        return "—"
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, dict):
        return ", ".join(f"{k} {v}" for k, v in value.items())
    return str(value)


def compare_running(doc: dict, session_doc: dict) -> dict:
    """Channel by channel: what the setup says against what the recording that
    is running was started with (the module snapshots of its session.json)."""
    want = setup_facts(doc)
    have = session_facts(session_doc)
    rows, differences = [], 0
    for key in sorted(set(want) | set(have)):
        w, h = want.get(key), have.get(key)
        name = (w or h).get("group", "")
        axis = (w or h).get("axis", "")
        row = {"input": key, "sensor": f"{name}-{axis.upper()}" if name and axis else name,
               "items": []}
        if h is not None:                 # where the live page finds its samples
            row.update(node=h.get("node"), channel=h.get("channel"), unit=h.get("unit", ""),
                       dc=bool(h.get("bridge")))      # a bridge reads its load, too
        if w is None:
            row["state"] = "only running"
            row["text"] = "recorded, but not in this setup"
        elif h is None:
            row["state"] = "only setup"
            row["text"] = "in this setup, but not recorded"
        else:
            for fact in _COMPARED:
                if not _same(w.get(fact), h.get(fact)):
                    row["items"].append({"what": _LABELS.get(fact, fact),
                                         "setup": _show(w.get(fact)),
                                         "running": _show(h.get(fact))})
            row["state"] = "different" if row["items"] else "same"
            row["text"] = ("as the setup says" if not row["items"] else "; ".join(
                f"{i['what']}: setup {i['setup']}, recording {i['running']}"
                for i in row["items"]))
        differences += row["state"] != "same"
        rows.append(row)
    rates = sorted({float(n.get("sample_rate_hz") or 0) for n in session_doc.get("nodes") or []})
    rate_same = len(rates) == 1 and _same(rates[0], doc.get("rate_hz"))
    if not rate_same:
        differences += 1
    return {"rows": rows, "differences": differences,
            "rate": {"setup": doc.get("rate_hz"), "running": rates, "same": rate_same},
            "same": differences == 0}


# --------------------------------------------------------------------------- #
# Command line: check setup files without the chassis
# --------------------------------------------------------------------------- #

def report(path: str | Path) -> tuple[str, bool]:
    """What a setup file would record, and what is wrong with it: (text, ok).

    The file is read twice: by the loader a run uses, as it is written, and as
    the form's document (its own checks: an input given twice, a sensor without
    a label, field notes)."""
    path = Path(path)
    lines = [f"{path}"]
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        return f"{path}\n  ERROR: cannot be read: {e}", False
    if not isinstance(raw, dict) or "nidaq" not in raw:
        return f"{path}\n  ERROR: not a run configuration (no nidaq: table)", False
    errors: list[str] = []
    warnings: list[str] = []
    try:
        session, nidaq, warnings = nconfig.load_checked(path)
    except (ValueError, KeyError, TypeError) as e:
        errors.append(f"{type(e).__name__}: {e}" if isinstance(e, (KeyError, TypeError)) else str(e))
        session = nidaq = None
    if nidaq is not None:
        lines.append(f"  site {session.site}, chassis {nidaq.chassis}, {nidaq.rate_hz:g} S/s, "
                     f"settle {nidaq.settle_s:g} s, project {session.project.type}")
        lines.append(f"  {'input':<16}{'sensor':<8}{'measures':<14}{'model':<18}{'serial':<10}"
                     f"{'sensitivity':<18}{'range':<14}position")
        for m in nidaq.modules:
            for c in m.channels:
                name = "-".join(x for x in (c.group, c.axis.upper()) if x)
                if c.bridge:
                    b = c.bridge
                    sens = f"{b.get('rated_output_mv_per_v')} mV/V"
                else:
                    sens = f"{c.sensor.sensitivity_mv_per_g:g} mV/{c.unit}"
                rng = "" if c.range == float("inf") else f"+/-{c.range:.4g} {c.unit}"
                lines.append(f"  {m.device + '/' + c.physical:<16}{name:<8}{c.quantity:<14}"
                             f"{c.sensor.model[:17]:<18}{c.sensor.sn[:9]:<10}{sens:<18}{rng:<14}"
                             f"{' '.join(x for x in (c.position, c.location) if x)}")
    try:
        doc = from_config(raw, path.stem)
        found = check(doc)
        errors += [e for e in found["errors"] if e not in errors]
        warnings += [w for w in found["warnings"] if w not in warnings]
        unused = [s for s in doc["sensors"] if not s.get("use", True)]
        if unused:
            lines.append("  on file, not in use: " + ", ".join(
                f"{s.get('label') or '?'} {s.get('model') or s.get('kind')}"
                f"{' sn ' + s['sn'] if s.get('sn') else ''}" for s in unused))
        for p in doc["points"]:
            lines.append(f"  point {p['name']:<8}{p['kind']:<14}{p['where']}"
                         f"{' (' + p['note'] + ')' if p['note'] else ''}")
        if doc["notes"]:
            lines.append("  notes: " + doc["notes"].replace("\n", " / "))
    except Exception as e:  # noqa: BLE001 - a malformed setup: block
        errors.append(f"setup: block cannot be read ({type(e).__name__}: {e})")
    lines += [f"  ERROR: {e}" for e in errors]
    lines += [f"  warning: {w}" for w in warnings]
    lines.append("  -> " + ("CANNOT BE RUN" if errors else "can be run"))
    return "\n".join(lines), not errors


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(
        prog="nidaq-viblog check-setup",
        description="Check setup files without the chassis: the channel table each would "
                    "record, its field notes, and what the loader and the setup form "
                    "would refuse.")
    p.add_argument("files", nargs="*", help="setup files (default: every file in setups/)")
    args = p.parse_args(argv)
    files = [Path(f) for f in args.files] or sorted(Path("setups").glob("*.yaml"))
    if not files:
        print("no setup file given and none in setups/")
        return 2
    all_ok = True
    for f in files:
        text, ok = report(f)
        print(text + "\n")
        all_ok &= ok
    return 0 if all_ok else 2
