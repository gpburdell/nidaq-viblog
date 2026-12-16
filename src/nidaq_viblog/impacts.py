"""Hit check of an impact sample: which hits can be used, and is that enough.

For a sample recorded with a force channel (an instrumented hammer, a force
plate) and accelerometers, this says on site, seconds after "Stop sample":

* each hit: its peak force and whether it is accepted, or why not (force
  clipped, double hit, cut off by the end of the sample, a response at its
  sensor's range);
* how far up in frequency the hammer tip put force in;
* per accelerometer: the band in which coherence is at least the limit, and
  the largest response as a share of the sensor's range;
* whether the set is enough or should be repeated.

The numbers are vibcore's (``vibcore.impact``: hit detection, force window,
H1 and coherence). What this adds is the reading of a session's raw files on
one time base, the ranges of the sensors from the session's sensor facts, and
the verdict.

It works on a session that is still recording: raw segments already closed
are read, so keep ``raw.segment_seconds`` short (10) for impact work.

**A force plate with a person on it** (a bridge channel: it reads steady
load, which an IEPE hammer does not). The force of a heel drop is what the
plate reads less the person's standing weight, so the level the record sits
on is followed (a running median over 2 s) and taken off before hits are
looked for. Without that the standing weight itself reads as hits (bench,
2026-12-15). A peak across which that level changes is someone stepping on or
off, and is left out. A heel drop also starts before its peak: the heels fall for
about 0.3 s with the plate unloaded. So for a bridge channel the block starts
0.5 s before the peak and the force is kept until 0.3 s after it, where a
hammer's are 0.05 s and 0.03 s.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

#: a sample at this share of the sensor's full scale counts as clipped
CLIP_FRACTION = 0.98
#: accepted hits wanted per set
TARGET_HITS = 15


@dataclass
class Channel:
    key: str                    # the name used in the output: "A-z", "H"
    node: int
    name: str                   # column in the node's raw files: "ai0"
    quantity: str = "acceleration"
    unit: str = "g"
    role: str = "response"
    group: str = ""
    axis: str = ""
    position: str = ""
    range: float = float("inf")  # full scale in `unit`
    dc: bool = False            # reads steady load (a bridge): see standing_level
    values: np.ndarray = field(default_factory=lambda: np.empty(0), repr=False)


# --------------------------------------------------------------------------- #
# Reading a sample of a session on one time base
# --------------------------------------------------------------------------- #
def latest_session(root: str | Path = "sessions") -> Path:
    """The newest session directory under *root*."""
    dirs = [p.parent for p in Path(root).glob("*/session.json")]
    if not dirs:
        raise FileNotFoundError(f"no session under {Path(root).resolve()}")
    return max(dirs, key=lambda p: (p / "session.json").stat().st_mtime)


def session_channels(session: Path) -> tuple[list[Channel], dict[int, float]]:
    """The channels of a session with what the source said of each, and the
    sample rate of each node."""
    doc = json.loads((session / "session.json").read_text(encoding="utf-8"))
    out: list[Channel] = []
    rates: dict[int, float] = {}
    for node in doc.get("nodes", []):
        addr = int(node["address"])
        rates[addr] = float(node["sample_rate_hz"])
        facts = (node.get("snapshot") or {}).get("sensors") or {}
        for name in node.get("channel_names", []):
            f = facts.get(name) or {}
            group, axis = str(f.get("group") or ""), str(f.get("axis") or "")
            key = "-".join(x for x in (group, axis) if x) or f"m{addr}/{name}"
            rng = f.get("range", f.get("range_g"))
            out.append(Channel(
                key=key, node=addr, name=name,
                quantity=str(f.get("quantity") or "acceleration"),
                unit=str(f.get("unit") or "g"),
                role=str(f.get("role") or "response"), group=group, axis=axis,
                position=str(f.get("position") or f.get("location") or ""),
                range=float(rng) if rng else float("inf"), dc=bool(f.get("bridge"))))
    seen: dict[str, int] = {}
    for c in out:                           # two channels of a group with no axis
        seen[c.key] = seen.get(c.key, 0) + 1
    for c in out:
        if seen[c.key] > 1:
            c.key = f"{c.key}/{c.name}" if c.group else f"m{c.node}/{c.name}"
    return out, rates


def _node_rows(session: Path, node: int, names: list[str], t0: int | None, t1: int | None):
    """(t_ns, {channel: values}) of a node between two times, from the raw
    segments that can be read (one still being written cannot)."""
    import polars as pl
    frames = []
    for seg in sorted((session / "raw" / f"node_{node}").glob("seg_*.parquet")):
        try:
            df = pl.read_parquet(seg, columns=["t_ns", *names])
        except Exception:  # noqa: BLE001 - the segment the recorder has open
            continue
        if t0 is not None:
            df = df.filter(pl.col("t_ns") >= t0)
        if t1 is not None:
            df = df.filter(pl.col("t_ns") <= t1)
        if df.height:
            frames.append(df)
    if not frames:
        return np.empty(0, dtype=np.int64), {n: np.empty(0) for n in names}
    df = pl.concat(frames).unique(subset="t_ns").sort("t_ns")
    return (df["t_ns"].to_numpy().astype(np.int64),
            {n: df[n].to_numpy().astype(np.float64) for n in names})


def read_sample(session: str | Path, sample: str | None = None):
    """The channels of one sample (the last where none is named), all on the
    samples every module has. Returns (sample, channels, fs)."""
    from vibcore.io.session import read_session_info

    session = Path(session)
    info = read_session_info(session)
    samples = [s for s in info.samples if s.t_start_ns is not None]
    if sample:
        picked = [s for s in samples if s.id == sample]
        if not picked:
            raise KeyError(f"no sample {sample} in {session.name}; it has "
                           f"{', '.join(s.id for s in samples) or 'none'}")
        chosen = picked[0]
    elif samples:
        chosen = samples[-1]
    else:
        raise KeyError(f"{session.name} has no sample yet (Start sample on the live page)")

    channels, rates = session_channels(session)
    if len(set(rates.values())) != 1:
        raise ValueError(f"the modules of {session.name} run at different rates: {rates}")
    fs = next(iter(rates.values()))
    rows = {}
    for node in sorted({c.node for c in channels}):
        names = [c.name for c in channels if c.node == node]
        rows[node] = _node_rows(session, node, names, chosen.t_start_ns, chosen.t_stop_ns)
    common = None                           # one task, one clock: the same t_ns on every module
    for t, _ in rows.values():
        common = t if common is None else np.intersect1d(common, t, assume_unique=True)
    if common is None or common.size < 2:
        raise ValueError(f"sample {chosen.id} has no raw data that can be read yet "
                         f"(wait for the raw segment to close, then run this again)")
    for c in channels:
        t, values = rows[c.node]
        c.values = values[c.name][np.isin(t, common, assume_unique=True)]
    return chosen, channels, fs


# --------------------------------------------------------------------------- #
# The check
# --------------------------------------------------------------------------- #
def _third_octave_bands(fmin: float, fmax: float) -> list[tuple[float, float, float]]:
    """(centre, low edge, high edge) of the base-10 1/3-octave bands in a range."""
    out = []
    for k in range(-10, 45):
        fc = 10.0 ** (k / 10.0)
        lo, hi = fc * 10 ** -0.05, fc * 10 ** 0.05
        if lo >= fmin * 0.999 and hi <= fmax * 1.001:
            out.append((fc, lo, hi))
    return out


def _coherent_band(f, coh, fmin, fmax, limit) -> dict:
    """The longest run of 1/3-octave bands whose mean coherence is at least
    *limit*: its two ends, and how many bands of the range pass."""
    bands = _third_octave_bands(fmin, fmax)
    ok = []
    for fc, lo, hi in bands:
        m = (f >= lo) & (f < hi)
        ok.append(bool(m.any()) and float(np.mean(coh[m])) >= limit)
    best, run = (0, 0), None
    for i, good in enumerate([*ok, False]):
        if good and run is None:
            run = i
        elif not good and run is not None:
            if i - run > best[1] - best[0]:
                best = (run, i)
            run = None
    if best[1] == best[0]:
        return {"from_hz": None, "to_hz": None, "bands_ok": 0, "bands": len(bands)}
    return {"from_hz": round(bands[best[0]][0], 2), "to_hz": round(bands[best[1] - 1][0], 2),
            "bands_ok": int(sum(ok)), "bands": len(bands)}


def _force_reach(f, gff, drop_db: float = 20.0) -> float | None:
    """The frequency up to which the force spectrum stays within *drop_db* of
    its largest value: how far the tip reaches."""
    if not gff.size or gff.max() <= 0:
        return None
    floor = gff.max() * 10 ** (-drop_db / 10)
    start = int(np.argmax(gff))
    below = np.nonzero(gff[start:] < floor)[0]
    return float(f[start + below[0]]) if below.size else float(f[-1])


def _half_power_width(f: np.ndarray, power: np.ndarray, k: int) -> float | None:
    """Width in Hz of the peak at bin *k* at half its power; None where a side
    meets a higher peak, or the end of the record, before it falls that far."""
    half = 0.5 * power[k]
    edges = []
    for step in (-1, 1):
        i = k
        while power[i] > half:
            i += step
            if not 0 <= i < len(power) or power[i] > power[k]:
                return None
        j = i - step
        frac = (power[j] - half) / (power[j] - power[i]) if power[j] != power[i] else 0.0
        edges.append(f[j] + frac * (f[i] - f[j]))
    return float(abs(edges[1] - edges[0]))


def modes(frf, key: str, fmin: float, fmax: float, min_coherence: float, n: int = 4) -> list[dict]:
    """The peaks of one response's FRF magnitude between *fmin* and *fmax*,
    lowest first: frequency, magnitude, coherence there, and damping by the
    half-power width.

    The lines are 1/block apart (0.25 Hz for 4 s). A lightly damped floor mode
    is narrower than that, so its width cannot be read: where the half-power
    width is under two lines, ``damping`` is None and ``damping_below`` says
    what it is less than."""
    from vibcore.spectral import spectral_peaks

    f = np.asarray(frf.f, dtype=float)
    mag = np.abs(frf.H[key])
    coh = np.asarray(frf.coherence[key], dtype=float)
    df = float(f[1] - f[0])
    found = spectral_peaks(f, mag, n=n, fmin=fmin, fmax=fmax, min_prominence=0.1,
                           min_separation=4 * df, mask=coh >= min_coherence)
    out = []
    for f0, value in sorted(found):
        k = int(np.argmin(np.abs(f - f0)))
        width = _half_power_width(f, mag ** 2, k)
        resolved = width is not None and width >= 2 * df
        out.append({
            "f_hz": round(float(f0), 3), "magnitude": float(value),
            "coherence": round(float(coh[k]), 3),
            "damping": round(width / (2 * f0), 4) if resolved else None,
            "damping_below": (round(2 * df / (2 * f0), 4)
                              if width is not None and not resolved else None),
        })
    return out


def standing_level(force: np.ndarray, fs: float, window_s: float = 2.0) -> np.ndarray:
    """The level a force record sits on, sample by sample: the running median
    over *window_s* of its 20 ms means. It follows a person stepping on and
    off a plate and their standing weight, and not a pulse much shorter than
    the window."""
    from scipy import ndimage
    blk = max(1, int(round(0.02 * fs)))
    n = force.size // blk
    if n < 3:
        return np.full(force.size, float(np.median(force)) if force.size else 0.0)
    means = force[: n * blk].reshape(n, blk).mean(axis=1)
    size = max(3, int(round(window_s / 0.02)) | 1)
    level = ndimage.median_filter(means, size=size, mode="nearest")
    return np.interp(np.arange(force.size), (np.arange(n) + 0.5) * blk, level)


def check(sample, channels: list[Channel], fs: float, *, force: str | None = None,
          min_force: float = 50.0, block_s: float = 4.0, pretrigger_s: float | None = None,
          force_window_s: float | None = None, baseline_s: float | None = None,
          fmin: float = 4.0, fmax: float | None = None,
          min_coherence: float = 0.8, target: int = TARGET_HITS,
          modes_fmax: float = 100.0) -> dict:
    """Check one impact sample; a dict that can go to JSON, with the vibcore
    result under ``"_frf"`` (taken out before it is written).

    *pretrigger_s*, *force_window_s* and *baseline_s* left as None take the
    values for the kind of force channel: 0.05, 0.03 and 0 (no level
    followed) for a hammer; 0.5, 0.3 and 2 for a plate (a bridge channel)."""
    from vibcore import impact as vimpact

    forces = [c for c in channels if c.quantity == "force"]
    if not forces:
        raise ValueError("this session has no force channel (quantity: force in the "
                         "nidaq: table of the config)")
    groups: dict[str, list[Channel]] = {}
    for c in forces:
        groups.setdefault(c.group or c.key, []).append(c)
    if force:
        if force not in groups:
            raise KeyError(f"no force channel named {force}; there are {', '.join(groups)}")
        name = force
    else:                                   # hammer and plate both connected: the one that was hit
        name = max(groups, key=lambda g: float(np.max(np.abs(
            sum(c.values for c in groups[g]) - np.median(sum(c.values for c in groups[g]))))))
    members = groups[name]
    plate = any(c.dc for c in members)
    pretrigger_s = (0.5 if plate else 0.05) if pretrigger_s is None else pretrigger_s
    force_window_s = (0.3 if plate else 0.03) if force_window_s is None else force_window_s
    baseline_s = (2.0 if plate else 0.0) if baseline_s is None else baseline_s
    f_values = sum(c.values for c in members)      # a plate of several load cells: their sum
    level = standing_level(f_values, fs, baseline_s) if baseline_s > 0 else None
    if level is not None:
        f_values = f_values - level                 # force from the standing weight
    f_unit = members[0].unit
    f_range = min(c.range for c in members)
    responses = [c for c in channels if c.quantity == "acceleration"]
    if not responses:
        raise ValueError("this session has no acceleration channel to check")

    fmax = float(fmax) if fmax else min(2000.0, 0.39 * fs)
    nblk, pre = int(round(block_s * fs)), int(round(pretrigger_s * fs))
    hits = vimpact.detect_impacts(f_values, fs, min_force=min_force)
    why: dict[int, list[str]] = {}
    for h in hits:
        notes = []
        if h.clipped or any(np.max(np.abs(c.values[max(0, h.index - pre): h.index + pre + 1]))
                            >= CLIP_FRACTION * c.range for c in members):
            h.clipped = True
            notes.append("force clipped")
        if level is not None:                # stepping on or off is not a drop
            away = int(round(1.5 * fs))
            before = float(level[max(0, h.index - away)])
            after = float(level[min(level.size - 1, h.index + away)])
            if abs(after - before) > max(20.0, 0.2 * h.peak):
                h.clipped = True            # vibcore leaves it out of the average
                notes.append(f"the load on the plate changed by {after - before:+.0f} "
                             f"{f_unit} (stepping on or off, not a drop)")
        s, e = h.index - pre, h.index - pre + nblk
        if s >= 0 and e <= f_values.size:
            at_range = [c.key for c in responses if np.isfinite(c.range)
                        and np.max(np.abs(c.values[s:e])) >= CLIP_FRACTION * c.range]
            if at_range:
                h.clipped = True            # vibcore leaves a clipped hit out of the average
                notes.append("at its range: " + ", ".join(at_range))
        why[h.index] = notes

    frf = vimpact.compute_frf(
        f_values, {c.key: c.values for c in responses}, fs, force_name=name,
        force_unit=f_unit, response_units={c.key: c.unit for c in responses},
        block_s=block_s, pretrigger_s=pretrigger_s, force_window_s=force_window_s,
        min_force=min_force, impacts=hits) if hits else None

    rows = []
    for i, h in enumerate(hits, start=1):
        notes = list(why[h.index])
        if h.double_hit:
            notes.append("double hit (or the next hit came within the block)")
        if h.truncated:
            notes.append("cut off by the end of the sample")
        s, e = max(0, h.index - pre), min(f_values.size, h.index - pre + nblk)
        rows.append({
            "hit": i, "t_s": round(h.t, 3), "peak": round(h.peak, 1), "unit": f_unit,
            "standing": None if level is None else round(float(level[h.index]), 1),
            "used": bool(h.used), "why_not": "; ".join(notes),
            "response_peak": {c.key: float(np.max(np.abs(c.values[s:e]))) for c in responses},
        })
    used = sum(r["used"] for r in rows)
    # with no clean hit vibcore averages the flagged ones and says so: not a result here
    clean = frf is not None and not any("no clean impacts" in w for w in frf.warnings)
    if not clean:
        used = 0
        for r in rows:
            r["used"] = False

    per_response = []
    # Peaks of the FRF are looked for only as far up as the force reaches (20 dB
    # below its largest: about 20 Hz for a heel drop, a few hundred for a soft
    # hammer tip). Above that the FRF is noise over almost no force, and with
    # few hits its coherence is high by chance (bench, 2026-12-15).
    reach = _force_reach(frf.f, frf.Gff) if frf is not None and clean else None
    modes_to = min(fmax, modes_fmax, reach or float("inf"))
    if frf is not None and clean:
        for c in responses:
            peak = max((r["response_peak"][c.key] for r in rows if r["used"]), default=0.0)
            per_response.append({
                "channel": c.key, "position": c.position, "unit": c.unit,
                "coherent": _coherent_band(frf.f, frf.coherence[c.key], fmin, fmax,
                                           min_coherence),
                "peak": peak,
                "share_of_range": (peak / c.range if np.isfinite(c.range) else None),
                "modes": modes(frf, c.key, fmin, modes_to, min_coherence),
            })

    if not hits:
        verdict = f"NO HIT FOUND above {min_force:g} {f_unit}: check the force channel and cable"
    elif used >= target:
        verdict = f"ENOUGH: {used} hits accepted (target {target})"
    else:
        verdict = (f"REPEAT OR ADD HITS: {used} accepted of {len(hits)} "
                   f"(target {target})")
    return {
        "sample": sample.id, "test_name": sample.test_name, "location": sample.location,
        "fs": fs, "duration_s": round(f_values.size / fs, 2),
        "force": {"name": name, "unit": f_unit,
                  "range": f_range if np.isfinite(f_range) else None,
                  "channels": [f"m{c.node}/{c.name}" for c in members],
                  "reach_hz": reach},
        "settings": {"min_force": min_force, "block_s": block_s, "pretrigger_s": pretrigger_s,
                     "force_window_s": force_window_s, "baseline_s": baseline_s,
                     "fmin": fmin, "fmax": fmax, "modes_fmax": round(modes_to, 1),
                     "modes_to_force_reach": bool(reach and reach < min(fmax, modes_fmax)),
                     "min_coherence": min_coherence, "target": target},
        "hits": rows, "accepted": used, "responses": per_response,
        "warnings": list(frf.warnings) if frf is not None else [],
        "verdict": verdict, "_frf": frf if clean else None,
    }


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def text(result: dict) -> str:
    f = result["force"]
    lines = [
        f"Sample {result['sample']}  {result['test_name'] or '(no test name)'}"
        f"{'  at ' + result['location'] if result['location'] else ''}"
        f"   {result['duration_s']:g} s at {result['fs']:g} S/s",
        f"Force channel {f['name']} ({f['unit']})"
        + (f", range +/-{f['range']:g} {f['unit']}" if f["range"] else ""),
    ]
    followed = result["settings"].get("baseline_s")
    if followed:
        lines.append(f"Peaks are measured from the level the plate sits at (the standing "
                     f"weight), followed over {followed:g} s.")
    head = f"{'hit':>3} {'time s':>8} {'peak ' + f['unit']:>10}"
    lines += ["", head + (f" {'standing':>9}" if followed else "") + "  result"]
    for r in result["hits"]:
        lines.append(f"{r['hit']:>3} {r['t_s']:>8.2f} {r['peak']:>10.0f}"
                     + (f" {r['standing']:>9.0f}" if followed and r.get("standing") is not None
                        else "")
                     + "  "
                     + ("accepted" if r["used"] else f"NOT USED: {r['why_not'] or 'not clean'}"))
    if f["reach_hz"]:
        lines += ["", f"{'The drops' if followed else 'The tip'} put force in up to about "
                      f"{f['reach_hz']:.0f} Hz (20 dB below its largest)."]
    if result["responses"]:
        s = result["settings"]
        lines += ["", f"Coherence of {s['min_coherence']:g} or more, 1/3-octave bands "
                      f"{s['fmin']:g} to {s['fmax']:g} Hz:"]
        for r in result["responses"]:
            c = r["coherent"]
            band = (f"{c['from_hz']:g} to {c['to_hz']:g} Hz ({c['bands_ok']} of {c['bands']} bands)"
                    if c["from_hz"] else "nowhere")
            share = (f", largest {r['peak']:.3g} {r['unit']} = "
                     f"{100 * r['share_of_range']:.0f} % of range"
                     if r["share_of_range"] is not None else "")
            lines.append(f"  {r['channel']:<10} {band}{share}")
        if any(r.get("modes") for r in result["responses"]):
            lines += ["", f"Peaks of the FRF up to {s.get('modes_fmax', 100):g} Hz"
                          + (" (as far as the force reaches)" if s.get("modes_to_force_reach")
                             else "")
                          + " where it is coherent (damping by the half-power width):"]
            for r in result["responses"]:
                said = []
                for m in r.get("modes") or []:
                    d = (f"{100 * m['damping']:.1f} %" if m["damping"] is not None else
                         f"under {100 * m['damping_below']:.1f} %" if m["damping_below"]
                         else "not read")
                    said.append(f"{m['f_hz']:.2f} Hz ({d})")
                lines.append(f"  {r['channel']:<10} {', '.join(said) or 'none'}")
    for w in result["warnings"]:
        lines.append(f"note: {w}")
    lines += ["", result["verdict"]]
    return "\n".join(lines)


def write(result: dict, out: Path) -> list[Path]:
    """impacts.json, hits.csv, frf.csv, impacts.png and impacts.html in *out*."""
    out.mkdir(parents=True, exist_ok=True)
    frf = result.get("_frf")
    doc = {k: v for k, v in result.items() if k != "_frf"}
    files = [out / "impacts.json", out / "hits.csv"]
    files[0].write_text(json.dumps(doc, indent=2), encoding="utf-8")
    with files[1].open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        keys = sorted({k for r in result["hits"] for k in r["response_peak"]})
        w.writerow(["hit", "t_s", f"peak_{result['force']['unit']}", "used", "why_not",
                    *[f"peak_{k}" for k in keys]])
        for r in result["hits"]:
            w.writerow([r["hit"], r["t_s"], r["peak"], int(r["used"]), r["why_not"],
                        *[f"{r['response_peak'].get(k, float('nan')):.6g}" for k in keys]])
    if frf is not None:
        files.append(out / "frf.csv")
        with files[-1].open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            keys = list(frf.H)
            unit = result["force"]["unit"]
            w.writerow(["f_hz", *[f"{k}_mag_{frf.response_units.get(k, '')}_per_{unit}" for k in keys],
                        *[f"{k}_phase_deg" for k in keys], *[f"{k}_coherence" for k in keys]])
            for i, f in enumerate(frf.f):
                w.writerow([f"{f:.6g}", *[f"{abs(frf.H[k][i]):.6g}" for k in keys],
                            *[f"{np.degrees(np.angle(frf.H[k][i])):.2f}" for k in keys],
                            *[f"{frf.coherence[k][i]:.4f}" for k in keys]])
        files.append(_figure(result, frf, out / "impacts.png"))
    from nidaq_viblog import htmlreport          # here: it imports this module
    files.append(htmlreport.write_impact_report(result, out))
    return files


def curves(result: dict) -> dict | None:
    """The curves of a result for a page to draw, between fmin and fmax: FRF
    magnitude, phase and coherence of each response, the force spectrum in dB
    about its largest, and the force pulse of each hit."""
    frf = result.get("_frf")
    if frf is None:
        return None
    s = result["settings"]
    keep = (frf.f >= s["fmin"]) & (frf.f <= s["fmax"])
    gff = np.maximum(frf.Gff[keep], 1e-30)
    pulses = []
    for r, pulse in zip(result["hits"], frf.pulses):
        pulses.append({"hit": r["hit"], "used": r["used"],
                       "t_ms": ((np.arange(pulse.size) - pulse.size // 2)
                                / frf.fs * 1000.0).round(3).tolist(),
                       "force": np.asarray(pulse, dtype=float).round(3).tolist()})
    return {
        "f_hz": frf.f[keep].round(4).tolist(),
        "force_db": (10 * np.log10(gff / gff.max())).round(2).tolist(),
        "responses": {k: {"unit": f"{frf.response_units.get(k, '')}/{frf.force_unit}",
                          "magnitude": [float(f"{v:.5g}") for v in np.abs(H[keep])],
                          "phase_deg": np.degrees(np.angle(H[keep])).round(1).tolist(),
                          "coherence": frf.coherence[k][keep].round(3).tolist()}
                      for k, H in frf.H.items()},
        "pulses": pulses,
    }


def _figure(result: dict, frf, path: Path) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    s = result["settings"]
    unit = result["force"]["unit"]
    fig, ax = plt.subplots(2, 2, figsize=(11, 7.5), constrained_layout=True)
    for r, pulse in zip(result["hits"], frf.pulses):
        t = (np.arange(pulse.size) - pulse.size // 2) / frf.fs * 1000.0
        ax[0, 0].plot(t, pulse, lw=1.0 if r["used"] else 0.8,
                      color="C0" if r["used"] else "0.6", ls="-" if r["used"] else ":")
    ax[0, 0].set(title=f"Force pulses ({result['accepted']} accepted of {len(result['hits'])}; "
                       f"grey: not used)", xlabel="ms about the peak", ylabel=unit)
    keep = (frf.f >= s["fmin"]) & (frf.f <= s["fmax"])
    gff = np.maximum(frf.Gff[keep], 1e-30)
    ax[0, 1].semilogx(frf.f[keep], 10 * np.log10(gff / gff.max()))
    ax[0, 1].axhline(-20, color="0.5", lw=0.8, ls="--")
    ax[0, 1].set(title="Force spectrum", xlabel="Hz", ylabel="dB re its largest",
                 ylim=(-60, 3))
    for key, H in frf.H.items():
        ax[1, 0].loglog(frf.f[keep], np.maximum(np.abs(H[keep]), 1e-30), lw=0.9, label=key)
        ax[1, 1].semilogx(frf.f[keep], frf.coherence[key][keep], lw=0.9, label=key)
    ax[1, 0].set(title="FRF magnitude (H1)", xlabel="Hz", ylabel=f"response per {unit}")
    ax[1, 1].axhline(s["min_coherence"], color="0.5", lw=0.8, ls="--")
    ax[1, 1].set(title="Coherence", xlabel="Hz", ylim=(0, 1.02))
    ax[1, 1].legend(fontsize=8, ncols=2)
    for a in ax.flat:
        a.grid(True, which="both", lw=0.3, alpha=0.6)
    fig.suptitle(f"{result['sample']}  {result['test_name']}   {result['verdict']}",
                 fontsize=10)
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


# --------------------------------------------------------------------------- #
# Command line
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="nidaq-viblog impacts",
        description="Check the hits of an impact sample: which can be used, the "
                    "coherent band of each accelerometer, and whether the set is enough.")
    p.add_argument("session", nargs="?", help="session directory (default: the latest)")
    p.add_argument("--root", default="sessions", help="where sessions are (default: sessions)")
    p.add_argument("--sample", help="sample id, e.g. s007 (default: the last)")
    p.add_argument("--force", help="name (group) of the force channel, where there are two "
                                   "(default: the one that was hit)")
    p.add_argument("--min-force", type=float, default=50.0,
                   help="smallest peak that counts as a hit, in the force unit (default 50)")
    p.add_argument("--block", type=float, default=4.0, dest="block_s",
                   help="seconds analysed after each hit; leave that long between hits "
                        "(default 4)")
    p.add_argument("--force-window", type=float, default=None, dest="force_window_s",
                   help="seconds of force kept after the peak (default 0.03 for a hammer, "
                        "0.3 for a plate)")
    p.add_argument("--pretrigger", type=float, default=None, dest="pretrigger_s",
                   help="seconds of each block before the force peak (default 0.05 for a "
                        "hammer, 0.5 for a plate: the heels fall before they land)")
    p.add_argument("--baseline", type=float, default=None, dest="baseline_s",
                   help="follow the level the force sits on over this many seconds and "
                        "measure from it (default 2 for a plate with a person on it, "
                        "0 = off for a hammer)")
    p.add_argument("--fmin", type=float, default=4.0)
    p.add_argument("--fmax", type=float, default=None, help="default: 2000 Hz or 0.39 x rate")
    p.add_argument("--min-coherence", type=float, default=0.8)
    p.add_argument("--target", type=int, default=TARGET_HITS,
                   help=f"accepted hits wanted (default {TARGET_HITS})")
    p.add_argument("--modes-fmax", type=float, default=100.0, dest="modes_fmax",
                   help="look for the peaks of the FRF (natural frequencies) up to this "
                        "(default 100 Hz)")
    p.add_argument("--out", help="folder for the files (default: <session>/impacts/<sample>)")
    args = p.parse_args(argv)

    try:
        session = Path(args.session) if args.session else latest_session(args.root)
        sample, channels, fs = read_sample(session, args.sample)
        result = check(sample, channels, fs, force=args.force, min_force=args.min_force,
                       block_s=args.block_s, force_window_s=args.force_window_s,
                       pretrigger_s=args.pretrigger_s, baseline_s=args.baseline_s,
                       fmin=args.fmin, fmax=args.fmax, min_coherence=args.min_coherence,
                       target=args.target, modes_fmax=args.modes_fmax)
    except (FileNotFoundError, KeyError, ValueError) as e:
        print(f"error: {e.args[0] if e.args else e}", file=sys.stderr)
        return 2
    print(f"Session {session.name}")
    print(text(result))
    files = write(result, Path(args.out) if args.out else session / "impacts" / result["sample"])
    print("\nWritten: " + ", ".join(str(f) for f in files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
