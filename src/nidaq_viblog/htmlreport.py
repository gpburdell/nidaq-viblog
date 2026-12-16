"""HTML reports: the check of an impact sample, and what a session holds.

Two pages, both plain files that open in a browser without the application:

* ``impacts/<sample>/impacts.html``, written with every hit check: what the
  impact page shows after "Stop and check" (verdict, hits, coherent band and
  FRF peaks of each accelerometer, the four plots).
* ``session_report.html`` (``nidaq-viblog session-report``): what a session
  is. When and with which setup it was recorded, the modules, the sensor on
  every input, the field notes, and each sample with its name, clock time,
  channel levels, time history, narrowband spectrum and hit check.

The session report carries the plotting script inside it (about 5 MB), so the
one file can be handed over. An impact report refers to ``plotly.min.js`` in
the session folder, written there once, and to the script's public address
where that is not found.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

import numpy as np

from nidaq_viblog import export, impacts

PLOTLY_FILE = "plotly.min.js"
SESSION_REPORT = "session_report.html"
#: buckets of a time history: each is drawn as its smallest and largest value
BUCKETS = 1500
SPECTRUM_DF = 0.5
SPECTRUM_FMAX = 1000.0

CSS = """
body { font: 14px/1.45 system-ui, 'Segoe UI', Arial, sans-serif; color: #1c2430; margin: 0;
       background: #f4f6f8; }
main { max-width: 1180px; margin: 0 auto; padding: 18px 22px 60px; }
h1 { font-size: 22px; margin: 6px 0 2px; }
h2 { font-size: 17px; margin: 30px 0 8px; padding-top: 12px; border-top: 2px solid #d5dbe2; }
h3 { font-size: 14px; margin: 18px 0 6px; }
.sub { color: #5b6673; margin: 0 0 12px; }
table { border-collapse: collapse; margin: 6px 0 12px; background: #fff; }
th, td { border: 1px solid #d5dbe2; padding: 4px 9px; text-align: left; vertical-align: top; }
th { background: #e9edf1; font-weight: 600; font-size: 12.5px; }
td.n { text-align: right; font-variant-numeric: tabular-nums; }
table.facts th { width: 150px; }
.verdict { font-size: 16px; font-weight: 600; padding: 9px 13px; border-radius: 6px;
           margin: 10px 0; display: inline-block; }
.good { background: #dff3e4; color: #14602b; } .bad { background: #fbe3e1; color: #8c1d15; }
.note { color: #5b6673; font-size: 13px; }
.warn { color: #8c1d15; }
.plot { background: #fff; border: 1px solid #d5dbe2; margin: 8px 0; }
pre { background: #fff; border: 1px solid #d5dbe2; padding: 10px 12px; overflow-x: auto;
      font: 12.5px/1.4 Consolas, 'Cascadia Mono', monospace; }
a { color: #0b5cad; }
@media print { body { background: #fff; } h2 { page-break-before: auto; } .plot { page-break-inside: avoid; } }
"""

COLOURS = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b", "#17becf", "#7f7f7f"]


def esc(value) -> str:
    return html.escape("" if value is None else str(value))


def _nums(values, digits: int = 4) -> list[float]:
    return [float(f"{v:.{digits}g}") for v in np.asarray(values, dtype=float)]


def _table(head, rows, numeric: tuple[int, ...] = (), cls: str = "") -> str:
    out = [f'<table class="{cls}">' if cls else "<table>"]
    if head:
        out.append("<tr>" + "".join(f"<th>{esc(h)}</th>" for h in head) + "</tr>")
    for row in rows:
        out.append("<tr>" + "".join(
            f'<td class="n">{c}</td>' if i in numeric else f"<td>{c}</td>"
            for i, c in enumerate(row)) + "</tr>")
    out.append("</table>")
    return "\n".join(out)


def _facts(rows) -> str:
    return ('<table class="facts">'
            + "".join(f"<tr><th>{esc(k)}</th><td>{v}</td></tr>" for k, v in rows if v not in (None, ""))
            + "</table>")


_plot_count = 0


def _plot(traces: list[dict], layout: dict, height: int = 330) -> str:
    global _plot_count
    _plot_count += 1
    div = f"plot{_plot_count}"
    base = {"margin": {"l": 64, "r": 16, "t": 36, "b": 40}, "font": {"size": 12},
            # The legend's place is a share of the plot's own height, so it is worked out
            # from the height: about 56 px under the axis, clear of the axis title.
            "legend": {"orientation": "h", "y": -56 / max(height - 130, 60), "yanchor": "top"},
            "hovermode": "x unified"}
    # Curves over one axis (every channel of an FRF) carry that axis once, not once
    # each: it is most of what such a page weighs.
    shared = traces[0].get("x") if len(traces) > 1 else None
    if shared is not None and len(shared) > 50:
        mark = "@@shared-x@@"
        traces = [{**t, "x": mark} if t.get("x") is shared else t for t in traces]
        data = json.dumps(traces).replace(json.dumps(mark), "X")
        head = f"var X = {json.dumps(shared)}; "
    else:
        data, head = json.dumps(traces), ""
    return (f'<div class="plot" id="{div}" style="height:{height}px"></div>'
            f"<script>(function () {{ {head}Plotly.newPlot({json.dumps(div)}, {data}, "
            f"{json.dumps({**base, **layout})}, {{responsive: true, displaylogo: false}}); }})();</script>")


def _plotly_inline() -> str:
    from plotly.offline import get_plotlyjs
    return f"<script>{get_plotlyjs()}</script>"


def _plotly_shared(relative: str) -> str:
    from plotly.offline import get_plotlyjs_version
    cdn = f"https://cdn.plot.ly/plotly-{get_plotlyjs_version()}.min.js"
    return (f'<script src="{esc(relative)}"></script>\n'
            f"<script>window.Plotly || document.write('<script src=\"{cdn}\"><\\/script>')</script>")


def _page(title: str, body: str, plotly: str) -> str:
    return (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8">\n'
            f"<title>{esc(title)}</title>\n<style>{CSS}</style>\n{plotly}\n</head>\n"
            f"<body><main>\n{body}\n</main></body></html>\n")


# --------------------------------------------------------------------------- #
# The check of an impact sample
# --------------------------------------------------------------------------- #
def _modes_said(response: dict) -> str:
    said = []
    for m in response.get("modes") or []:
        d = (f"{100 * m['damping']:.1f} %" if m.get("damping") is not None else
             f"under {100 * m['damping_below']:.1f} %" if m.get("damping_below") else "not read")
        said.append(f"{m['f_hz']:.2f} Hz ({d})")
    return ", ".join(said)


def _displacement_per_force(unit: str) -> tuple[float, str] | None:
    """What turns an FRF in ``unit`` (acceleration per force) into displacement per
    force once divided by (2 pi f)^2, and the unit of the result. None where the
    acceleration is not in g or the force unit is not one this knows."""
    acceleration, _, force = unit.partition("/")
    if acceleration != "g":
        return None
    return {"lbf": (386.0886, "in/lbf"), "N": (9.80665, "m/N")}.get(force)


def _phase_trace(f: list, phase: list) -> tuple[list, list]:
    """A phase curve with the line broken where it wraps from one edge of the
    plot to the other, so that no stroke crosses the whole plot."""
    x, y = [], []
    for i, (fi, p) in enumerate(zip(f, phase)):
        if i and abs(p - phase[i - 1]) > 180:
            x.append(fi)
            y.append(None)
        x.append(fi)
        y.append(p)
    return x, y


def impact_body(doc: dict, curves: dict | None, session_name: str = "",
                heading: str = "h1") -> str:
    """The check of one sample as HTML (no page around it)."""
    f, s = doc["force"], doc["settings"]
    unit = f["unit"]
    plate = bool(s.get("baseline_s"))
    good = str(doc["verdict"]).startswith("ENOUGH")
    out = [f"<{heading}>Impact check: sample {esc(doc['sample'])}, "
           f"{esc(doc['test_name'] or 'no test name')}</{heading}>",
           '<p class="sub">' + esc(" · ".join(x for x in (
               f"session {session_name}" if session_name else "",
               f"at {doc['location']}" if doc.get("location") else "",
               f"{doc['duration_s']:g} s at {doc['fs']:g} samples a second") if x)) + "</p>",
           f'<div class="verdict {"good" if good else "bad"}">{esc(doc["verdict"])}</div>']
    out.append(_facts([
        ("Force channel", esc(f"{f['name']} ({unit})"
                              + (f", full scale ±{f['range']:g} {unit}" if f.get("range") else ""))),
        ("Measured from", "the weight standing on the plate at that moment, followed over "
                          f"{s['baseline_s']:g} s" if plate else ""),
        ("Force reaches", f"about {f['reach_hz']:.0f} Hz (20 dB below its largest)"
                          if f.get("reach_hz") else ""),
        ("Hits", f"{doc['accepted']} accepted of {len(doc['hits'])}; {s['target']} wanted; "
                 f"smallest that counts {s['min_force']:g} {esc(unit)}"),
        ("Analysed", f"{s['block_s']:g} s after each hit (lines {1 / s['block_s']:g} Hz apart), "
                     f"{s['fmin']:g} to {s['fmax']:g} Hz, coherence wanted {s['min_coherence']:g}"),
    ]))
    for w in doc.get("warnings") or []:
        out.append(f'<p class="warn">Note: {esc(w)}</p>')

    if doc["hits"]:
        head = ["hit", "time (s)", f"peak ({unit})"] + (["standing"] if plate else []) + ["result"]
        rows = []
        for r in doc["hits"]:
            row = [r["hit"], f"{r['t_s']:.2f}", f"{r['peak']:.0f}"]
            if plate:
                row.append(f"{r['standing']:.0f}" if r.get("standing") is not None else "")
            row.append("accepted" if r["used"] else
                       f'<span class="warn">not used: {esc(r["why_not"] or "not clean")}</span>')
            rows.append(row)
        out += [f"<{_lower(heading)}>Hits</{_lower(heading)}>",
                _table(head, rows, numeric=tuple(range(1, len(head) - 1)))]

    if doc["responses"]:
        rows = []
        for r in doc["responses"]:
            c = r["coherent"]
            band = (f"{c['from_hz']:g} to {c['to_hz']:g} Hz ({c['bands_ok']} of {c['bands']} bands)"
                    if c.get("from_hz") else "nowhere")
            share = r.get("share_of_range")
            rows.append([esc(r["channel"]), esc(r.get("position") or ""), band,
                         f"{r['peak']:.3g} {esc(r['unit'])}",
                         f"{100 * share:.0f} %" if share is not None else "",
                         esc(_modes_said(r)) or "none"])
        reach = " (no further than the force reaches)" if s.get("modes_to_force_reach") else ""
        out += [f"<{_lower(heading)}>Accelerometers</{_lower(heading)}>",
                _table(["channel", "position", f"coherence {s['min_coherence']:g} or more",
                        "largest response", "of full scale",
                        f"FRF peaks up to {s.get('modes_fmax', 100):g} Hz{reach}, "
                        "with damping by the half-power width"], rows, numeric=(3, 4))]

    if curves:
        keys = list(curves["responses"])
        fx = curves["f_hz"]
        # shown at first as far as the force makes the FRF worth reading; the rest
        # of the curves is there, and a double click on a plot shows all of it
        reach = f.get("reach_hz") or 0
        upto = min(fx[-1], max(5 * reach, 100.0)) if reach else fx[-1]
        xaxis = {"type": "log", "title": {"text": "Hz", "standoff": 4},
                 "range": [float(np.log10(max(fx[0], 0.1))), float(np.log10(upto))]}
        resp_unit = curves["responses"][keys[0]]["unit"] if keys else ""
        out.append(_plot(
            [{"x": fx, "y": curves["responses"][k]["magnitude"], "name": k, "mode": "lines",
              "line": {"width": 1.2, "color": COLOURS[i % len(COLOURS)]}}
             for i, k in enumerate(keys)],
            {"title": {"text": f"FRF magnitude, H1 ({resp_unit})"}, "xaxis": xaxis,
             "yaxis": {"type": "log", "title": {"text": resp_unit}, "dtick": 1,
                       "exponentformat": "power"}}, 380))
        traces = []
        for i, k in enumerate(keys):
            x, y = _phase_trace(fx, curves["responses"][k]["phase_deg"])
            traces.append({"x": x, "y": y, "name": k, "mode": "lines",
                           "line": {"width": 1.2, "color": COLOURS[i % len(COLOURS)]}})
        out.append(_plot(traces, {
            "title": {"text": "FRF phase (degrees)"}, "xaxis": xaxis,
            "yaxis": {"range": [-190, 190], "tickvals": [-180, -90, 0, 90, 180],
                      "title": {"text": "degrees"}}}, 300))
        out.append('<p class="note">Reading the phase, for an accelerometer axis that points up '
                   "and a force that pushes down: near 0 the floor is acting as a spring, it "
                   "passes through -90 at a mode, and near -180 (the same as +180) the floor is "
                   "acting as a mass. For an axis that points down, add 180. Where the coherence "
                   "is poor the phase means nothing.</p>")
        out.append(_plot(
            [{"x": fx, "y": curves["responses"][k]["coherence"], "name": k, "mode": "lines",
              "line": {"width": 1.2, "color": COLOURS[i % len(COLOURS)]}}
             for i, k in enumerate(keys)]
            + [{"x": [fx[0], fx[-1]], "y": [s["min_coherence"]] * 2, "name": "wanted",
                "mode": "lines", "line": {"dash": "dash", "color": "#888", "width": 1}}],
            {"title": {"text": "Coherence"}, "xaxis": xaxis, "yaxis": {"range": [0, 1.02]}}, 300))
        per_force = _displacement_per_force(resp_unit)
        if per_force:
            factor, d_unit = per_force
            w2 = [(2 * np.pi * v) ** 2 if v > 0 else None for v in fx]
            per = {k: [float(f"{m * factor / w:.5g}") if w else None
                       for m, w in zip(curves["responses"][k]["magnitude"], w2)] for k in keys}
            # the scale is set by what the plot opens on: past the force's reach the
            # curves fall by decades and would squeeze the part worth reading
            seen = [v for k in keys for v, fi in zip(per[k], fx) if v and fi <= upto]
            y_range = ({"range": [float(np.floor(np.log10(min(seen)) * 2) / 2),
                                  float(np.ceil(np.log10(max(seen)) * 2) / 2)]} if seen else {})
            out.append(_plot(
                [{"x": fx, "name": k, "mode": "lines", "y": per[k],
                  "line": {"width": 1.2, "color": COLOURS[i % len(COLOURS)]}}
                 for i, k in enumerate(keys)],
                {"title": {"text": f"Displacement per force: the same FRF over (2\u03c0f)\u00b2 ({d_unit})"},
                 "xaxis": xaxis,
                 "yaxis": {"type": "log", "title": {"text": d_unit}, "dtick": 1,
                           "exponentformat": "power", **y_range}}, 380))
            example = ("1e-5 in/lbf is 100 kip/in" if d_unit == "in/lbf"
                       else "1e-8 m/N is 100 kN/mm")
            out.append('<p class="note">Acceleration per force climbs with frequency even when '
                       "nothing resonates. Displacement per force does not: where this curve "
                       "is level the floor is acting as a spring, and its stiffness there is one "
                       f"over the value ({example}); a mode stands up as a peak, and past it the "
                       "curve falls away.</p>")
        out.append(_plot(
            [{"x": p["t_ms"], "y": p["force"], "name": f"hit {p['hit']}", "mode": "lines",
              "line": {"width": 1.3 if p["used"] else 1, "dash": "solid" if p["used"] else "dot",
                       "color": COLOURS[i % len(COLOURS)] if p["used"] else "#999"}}
             for i, p in enumerate(curves["pulses"])],
            {"title": {"text": f"Force pulses ({unit}); dotted: not used"},
             "xaxis": {"title": {"text": "ms about the peak", "standoff": 4}},
             "yaxis": {"title": {"text": unit}}}, 300))
        out.append(_plot(
            [{"x": fx, "y": curves["force_db"], "name": "force", "mode": "lines",
              "line": {"width": 1.3, "color": COLOURS[0]}},
             {"x": [fx[0], fx[-1]], "y": [-20, -20], "name": "20 dB down", "mode": "lines",
              "line": {"dash": "dash", "color": "#888", "width": 1}}],
            {"title": {"text": "Force spectrum, dB about its largest"}, "xaxis": xaxis,
             "yaxis": {"title": {"text": "dB"}}}, 300))
        out.append('<p class="note">The plots open on the band the force reaches. A double '
                   "click on a plot shows the whole of it.</p>")
    elif not doc["hits"]:
        out.append('<p class="note">No hit was found on this force channel, so there is no FRF. '
                   "If the other force channel was the one used, check the sample again with "
                   "it chosen.</p>")
    return "\n".join(out)


def _lower(heading: str) -> str:
    return f"h{min(int(heading[1]) + 1, 6)}"


def write_impact_report(result: dict, out: Path) -> Path:
    """``impacts.html`` beside the other files of a hit check."""
    doc = {k: v for k, v in result.items() if k != "_frf"}
    out = Path(out)
    standard = out.parent.name == "impacts"          # <session>/impacts/<sample>
    session_dir = out.parent.parent if standard else None
    if standard:
        shared = session_dir / PLOTLY_FILE
        if not shared.is_file():
            from plotly.offline import get_plotlyjs
            shared.write_text(get_plotlyjs(), encoding="utf-8")
        plotly = _plotly_shared(f"../../{PLOTLY_FILE}")
    else:
        plotly = _plotly_inline()
    body = impact_body(doc, impacts.curves(result), session_dir.name if session_dir else "")
    body += ('<p class="note">Beside this file: impacts.json (these numbers), hits.csv, '
             "frf.csv (magnitude, phase and coherence of every accelerometer) and "
             "impacts.png.</p>")
    path = out / "impacts.html"
    path.write_text(_page(f"Impact check {doc['sample']}", body, plotly), encoding="utf-8")
    return path


# --------------------------------------------------------------------------- #
# What a session holds
# --------------------------------------------------------------------------- #
def _envelope(time: np.ndarray, values: np.ndarray) -> tuple[list[float], list[float]]:
    """A long trace as the smallest and largest value of each of BUCKETS
    stretches: what a plot of every point would show, in a few thousand points."""
    n = values.size
    if n <= 2 * BUCKETS:
        return _nums(time, 7), _nums(values)
    k = n // BUCKETS
    cut = values[: k * BUCKETS].reshape(BUCKETS, k)
    t = time[: k * BUCKETS].reshape(BUCKETS, k)
    lo, hi = cut.argmin(axis=1), cut.argmax(axis=1)
    first, second = np.minimum(lo, hi), np.maximum(lo, hi)
    rows = np.arange(BUCKETS)
    x = np.column_stack([t[rows, first], t[rows, second]]).ravel()
    y = np.column_stack([cut[rows, first], cut[rows, second]]).ravel()
    return _nums(x, 7), _nums(y)


def _sample_section(table: export.SampleTable, clock, check: dict | None) -> str:
    from vibcore.spectral import amplitude_spectrum
    s = table.sample
    out = [f'<h2 id="{esc(s.id)}">Sample {esc(s.id)}: {esc(s.test_name or "no test name")}</h2>']
    out.append(_facts([
        ("Test name", esc(s.test_name)), ("Location", esc(s.location)), ("Note", esc(s.note)),
        ("Started", esc(f"{clock.stamp(int(table.t_ns[0]))}  ({clock.label})")),
        ("Length", f"{table.time[-1]:.1f} s, {table.time.size} rows at {table.fs:g} samples a second"),
        ("Missing", "nothing" if not table.missing else
         f'<span class="warn">{table.missing} instants are not in the raw data</span>'),
        ("Marks", esc(", ".join(f"{name} at {(t - int(table.t_ns[0])) / 1e9:.1f} s"
                                for name, t in (s.marks or ())))),
    ]))

    rows = []
    for c in table.columns:
        v = c.values.astype(np.float64)
        rng = c.facts.get("range", c.facts.get("range_g"))
        peak = float(np.max(np.abs(v)))
        share = f"{100 * peak / rng:.0f} %" if rng else ""
        if rng and peak >= impacts.CLIP_FRACTION * rng:
            share = f'<span class="warn">{share}: at its full scale</span>'
        rows.append([esc(c.header), f"{v.max():.4g}", f"{v.min():.4g}", f"{v.mean():.4g}",
                     f"{v.std():.4g}", share])
    out.append(_table(["channel", "largest", "smallest", "mean", "RMS about the mean",
                       "largest as a share of full scale"], rows, numeric=(1, 2, 3, 4, 5)))

    accel = [c for c in table.columns if c.unit == "g"]
    other = [c for c in table.columns if c.unit != "g"]
    for group, title in ((accel, "Time history, accelerometers (g)"),
                         (other, "Time history, force channels, as read")):
        if not group:
            continue
        traces = []
        for i, c in enumerate(group):
            x, y = _envelope(table.time, c.values.astype(np.float64))
            traces.append({"x": x, "y": y, "name": c.header, "mode": "lines",
                           "line": {"width": 1, "color": COLOURS[i % len(COLOURS)]}})
        units = sorted({c.unit for c in group})
        out.append(_plot(traces, {"title": {"text": title},
                                  "xaxis": {"title": {"text": "s from the start of the sample",
                                                      "standoff": 4}},
                                  "yaxis": {"title": {"text": ", ".join(units)}}}, 320))
    if accel and table.time.size > 64:
        traces, said = [], ""
        for i, c in enumerate(accel):
            sp = amplitude_spectrum(c.values.astype(np.float64), table.fs, df=SPECTRUM_DF,
                                    amplitude="peak")
            keep = (sp.f >= 1.0) & (sp.f <= min(SPECTRUM_FMAX, table.fs / 2.56))
            traces.append({"x": _nums(sp.f[keep], 6), "y": _nums(np.maximum(sp.amp[keep], 1e-12)),
                           "name": c.name, "mode": "lines",
                           "line": {"width": 1, "color": COLOURS[i % len(COLOURS)]}})
            said = f"lines {sp.df:g} Hz apart, {sp.n_avg} averages"
        out.append(_plot(traces, {
            "title": {"text": f"Narrowband spectrum over the whole sample (g peak; Hann, {said})"},
            "xaxis": {"type": "log", "title": {"text": "Hz", "standoff": 4}},
            "yaxis": {"type": "log", "title": {"text": "g peak"}, "dtick": 1,
                      "exponentformat": "power"}}, 360))
        out.append('<p class="note">The spectrum is the average over the whole sample. For a '
                   "sample of separate hits it shows which frequencies answered, not their "
                   "size during a hit: read that from the hit check.</p>")

    if check:
        out.append(f"<h3>Hit check of this sample (force channel {esc(check['force']['name'])})</h3>")
        good = str(check["verdict"]).startswith("ENOUGH")
        out.append(f'<div class="verdict {"good" if good else "bad"}">{esc(check["verdict"])}</div>')
        out.append(f"<pre>{esc(impacts.text(check))}</pre>")
        link = f"impacts/{s.id}/impacts.html"
        if (table.session / link).is_file():
            out.append(f'<p><a href="{link}">The check with its FRF, coherence and force plots</a> '
                       f"(impacts/{esc(s.id)}/ in the session folder).</p>")
    return "\n".join(out)


def session_body(session: str | Path, tz: str | None = None) -> str:
    from vibcore.io.session import read_session_info
    from viblog import timebase

    session = Path(session)
    doc = json.loads((session / "session.json").read_text(encoding="utf-8"))
    clock = timebase.resolve(doc, tz, session)
    info = read_session_info(session)
    columns, fs = export.columns_of(session)
    setup_name, points, notes, setup_file = export._setup_notes(session)
    config = doc.get("config") or {}
    project = doc.get("project") or {}
    nodes = doc.get("nodes") or []
    chassis = next((str((n.get("snapshot") or {}).get("chassis") or "") for n in nodes), "")

    def stamp(iso: str) -> str:
        from datetime import datetime, timezone
        try:
            dt = datetime.fromisoformat(iso)
        except (TypeError, ValueError):
            return ""
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return clock.stamp(int(dt.timestamp() * 1e9))

    stopped = stamp(doc.get("stopped_utc") or "")
    out = [f"<h1>Session {esc(session.name)}</h1>",
           f'<p class="sub">What this recording holds. Clock times are {esc(clock.label)}.</p>',
           _facts([
               ("Site", esc(config.get("site"))),
               ("Started", esc(stamp(doc.get("started_utc") or ""))),
               ("Stopped", esc(stopped) + (f" ({doc['duration_s']:.0f} s)" if doc.get("duration_s") else "")
                if stopped else '<span class="warn">no stop record: the recording was not stopped '
                                "with Ctrl+C, or is still running. The last sample may be "
                                "missing from this report.</span>"),
               ("Setup", esc(setup_name or "(not named)")
                + (f", started from <code>{esc(config.get('source_path'))}</code>"
                   if config.get("source_path") else "")
                + (f"; the file is kept in the session as <code>{esc(setup_file)}</code>"
                   if setup_file else "")),
               ("Recorded on", esc(f"{doc.get('host', '')}, by {doc.get('operator', '')}")
                + (" — <b>simulated</b>, not the chassis" if doc.get("simulate") else "")),
               ("Chassis", esc(chassis)),
               ("Sample rate", f"{fs:g} samples a second on every channel"),
               ("Kind of job", esc(f"{project.get('type', '')} ({doc.get('mode', '')} mode)")),
               ("Raw data kept", "only between Start sample and Stop"
                if project.get("raw") == "samples" else esc(project.get("raw"))),
               ("Samples", str(len(info.samples))),
           ])]

    rows = []
    for n in nodes:
        snap = n.get("snapshot") or {}
        ident = snap.get("identity") or {}
        rows.append([n.get("address"), esc(snap.get("device")), esc(ident.get("product_type")),
                     esc(ident.get("serial_num")),
                     f"{snap.get('actual_rate_hz', n.get('sample_rate_hz')):g}",
                     esc(", ".join(n.get("channel_names") or []))])
    out += ["<h2>Modules</h2>",
            '<p class="note">A module of the chassis is a "node" in the files: '
            "<code>raw/node_1</code> is the first.</p>",
            _table(["node", "device", "type", "serial number", "rate (S/s)", "inputs recorded"],
                   rows, numeric=(4,))]

    out += ["<h2>Sensors</h2>",
            '<p class="note">What the setup said of each input when the recording was started. '
            "Values in the files are already in these units.</p>",
            _table(export.COLUMN_HEAD, [[esc(x) for x in r] for r in export.column_rows(columns)])]

    if points or notes:
        out.append("<h2>Field notes of the setup</h2>")
        if points:
            out.append(_table(["point", "what is done there", "where", "note"],
                              [[esc(p.get("name")), esc(p.get("kind")), esc(p.get("where")),
                                esc(p.get("note"))] for p in points]))
        if notes:
            out.append(f"<p>{esc(notes)}</p>")

    # the samples
    index = export.RawIndex(session)
    sections, rows = [], []
    for s in info.samples:
        check = None
        check_file = session / "impacts" / s.id / "impacts.json"
        if check_file.is_file():
            try:
                check = json.loads(check_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                check = None
        said = (f"{esc(check['force']['name'])}: {esc(str(check['verdict']).split(':')[0])}"
                if check else "")
        if s.t_start_ns is None or s.t_stop_ns is None:
            rows.append([esc(s.id), esc(s.test_name), esc(s.location), esc(s.note), "", "",
                         '<span class="warn">no data: not finished, or nothing was written</span>',
                         said])
            continue
        try:
            table = export.read_table(session, s.id, index)
        except (KeyError, ValueError) as e:
            rows.append([esc(s.id), esc(s.test_name), esc(s.location), esc(s.note),
                         esc(clock.stamp(s.t_start_ns)), "",
                         f'<span class="warn">{esc(e.args[0] if e.args else e)}</span>', said])
            continue
        rows.append([f'<a href="#{esc(s.id)}">{esc(s.id)}</a>', esc(s.test_name), esc(s.location),
                     esc(s.note), esc(clock.stamp(int(table.t_ns[0]))), f"{table.time[-1]:.1f}",
                     "nothing" if not table.missing else
                     f'<span class="warn">{table.missing} instants</span>', said])
        sections.append(_sample_section(table, clock, check))
    out += ["<h2>Samples</h2>",
            '<p class="note">A sample is one stretch between Start sample and Stop: one set of '
            "hits, one ambient record. It is a time range of the session, not a folder.</p>",
            _table(["sample", "test name", "location", "note", "started", "length (s)", "missing",
                    "hit check (force channel: result)"], rows, numeric=(5,))
            if rows else "<p>No sample was recorded in this session.</p>"]
    out += sections

    out += ["<h2>Files of the session</h2>",
            _table(["file", "holds"], [
                ["session.json", "the facts above: sensors, modules, samples"],
                ["setup.yaml", "the setup the recording was started with, field notes included"],
                ["raw/node_N/seg_*.parquet", "the raw data of the samples, a folder per module, "
                                             "in pieces of about 10 s; columns t_ns (UTC, "
                                             "nanoseconds), tick, ai0 ..."],
                ["impacts/&lt;sample&gt;/", "the hit check of a sample: impacts.html, impacts.json, "
                                            "hits.csv, frf.csv, impacts.png"],
                ["export/", "samples written as single files with named columns "
                            "(<code>nidaq-viblog export</code>), where that was run"],
                ["metrics/, summary_1s/", "values of every second of the whole run"],
            ]),
            '<p class="note">Made by <code>nidaq-viblog session-report</code>. Time histories '
            f"are drawn as the smallest and largest value of each of {BUCKETS} stretches of "
            "the sample; the numbers in the tables are from every row.</p>"]
    return "\n".join(out)


def write_session_report(session: str | Path, tz: str | None = None,
                         out: str | Path | None = None) -> Path:
    session = Path(session)
    path = Path(out) if out else session / SESSION_REPORT
    path.write_text(_page(f"Session {session.name}", session_body(session, tz), _plotly_inline()),
                    encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="nidaq-viblog session-report",
        description="Write session_report.html: what a session holds. When and with which "
                    "setup it was recorded, the sensor on every input, the field notes, and "
                    "each sample with its name, time history, narrowband spectrum and hit "
                    "check. One file, to open in a browser or hand over.")
    p.add_argument("session", nargs="?", help="session directory (default: the latest)")
    p.add_argument("--root", default="sessions", help="where sessions are (default: sessions)")
    p.add_argument("--tz", help="clock of the times: a zone (America/Denver), utc, local or an "
                                "offset (default: the site's zone where the session names "
                                "one, else the recording computer's)")
    p.add_argument("--out", help="file to write (default: <session>/session_report.html)")
    args = p.parse_args(argv)
    try:
        session = Path(args.session) if args.session else impacts.latest_session(args.root)
        if not (session / "session.json").is_file():
            raise FileNotFoundError(f"{session} is not a session directory (no session.json)")
        path = write_session_report(session, args.tz, args.out)
    except (FileNotFoundError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"wrote {path}  ({path.stat().st_size / 1e6:.1f} MB)")
    return 0
