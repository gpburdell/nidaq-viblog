"""The referenced impact test: a page of ``nidaq-viblog serve`` (``/impact``).

The heel-drop test of viblog's live page reads the floor's frequency and
damping from the response alone. Here the force is measured too, by the
instrumented hammer or by the heel-drop plate, so each set of hits gives a
frequency response function (acceleration per unit force) with its coherence.

The page starts and stops a sample through the same control as the live page
(named ``impact: <tip> @ <point>`` or ``plate: @ <point>``), and after Stop
shows what :mod:`nidaq_viblog.impacts` makes of it: the hits accepted, the
FRF and coherence of every accelerometer, the FRF's peaks with their damping,
and whether the set is enough. The files of the command-line check are
written as well (``<session>/impacts/<sample>/``). The unreferenced heel-drop
test stays where it is, on the live page.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import yaml
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from nidaq_viblog import impacts

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
SESSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def _pick_session(root: Path, ctl_port: int, name: str = "") -> tuple[Path | None, bool, str]:
    """(session folder, is it the one being recorded, what to say if none)."""
    from nidaq_viblog.setup_page import running_session
    run = running_session(ctl_port)
    if name:
        if not SESSION_RE.match(name) or not (root / name / "session.json").is_file():
            return None, False, f"no session {name} in {root}"
        return root / name, bool(run["running"] and Path(run["dir"]).name == name), ""
    if run["running"]:
        return Path(run["dir"]), True, ""
    try:
        return impacts.latest_session(root), False, ""
    except FileNotFoundError:
        return None, False, "no recording is running and there is no session yet"


def context(root: Path, ctl_port: int, session: str = "") -> dict:
    """What the page needs to offer a test: the force channels and the
    accelerometers of the session, the points noted in its setup, its samples."""
    sdir, live, why = _pick_session(root, ctl_port, session)
    sessions = sorted((p.parent.name for p in root.glob("*/session.json")), reverse=True)[:40]
    if sdir is None:
        return {"ok": False, "error": why, "sessions": sessions}
    channels, rates = impacts.session_channels(sdir)
    forces: dict[str, dict] = {}
    for c in channels:
        if c.quantity != "force":
            continue
        name = c.group or c.key
        f = forces.setdefault(name, {"name": name, "kind": "plate" if c.dc else "hammer",
                                     "unit": c.unit, "range": None, "inputs": []})
        f["inputs"].append({"node": c.node, "channel": c.name})
        if c.range != float("inf"):
            f["range"] = c.range
        if c.dc:
            f["kind"] = "plate"
    points: list[dict] = []
    setup_name = ""
    for name in ("setup_edited.yaml", "setup.yaml"):       # the notes as last saved
        try:
            kept = (yaml.safe_load((sdir / name).read_text(encoding="utf-8")) or {}).get("setup") or {}
        except (OSError, yaml.YAMLError):
            continue
        points = [p for p in kept.get("points") or [] if isinstance(p, dict) and p.get("name")]
        setup_name = str(kept.get("name") or "")
        break
    doc = json.loads((sdir / "session.json").read_text(encoding="utf-8"))
    samples = []
    for s in doc.get("samples") or []:
        t0, t1 = s.get("t_start_ns"), s.get("t_stop_ns")
        samples.append({"id": s.get("id"), "test_name": s.get("test_name") or "",
                        "location": s.get("location") or "", "note": s.get("note") or "",
                        "seconds": round((t1 - t0) / 1e9, 1) if t0 and t1 else None,
                        "checked": (sdir / "impacts" / str(s.get("id")) / "impacts.json").is_file()})
    return {
        "ok": True, "session": sdir.name, "live": live, "sessions": sessions,
        "setup": setup_name, "rate_hz": next(iter(rates.values()), None),
        "forces": list(forces.values()),
        "responses": [{"key": c.key, "position": c.position, "axis": c.axis}
                      for c in channels if c.quantity == "acceleration"],
        "points": points, "samples": samples,
        "defaults": {"target": impacts.TARGET_HITS, "min_force": 50.0, "block_s": 4.0,
                     "min_coherence": 0.8},
    }


def result(root: Path, ctl_port: int, *, session: str = "", sample: str = "",
           force: str = "", min_force: float = 50.0, target: int = impacts.TARGET_HITS,
           fmax: float = 1000.0, modes_fmax: float = 100.0, min_coherence: float = 0.8,
           block_s: float = 4.0) -> dict:
    """Check one sample (the last where none is named) and hand back what the
    page draws. ``retry`` is set where the sample cannot be read *yet*."""
    sdir, _, why = _pick_session(root, ctl_port, session)
    if sdir is None:
        return {"ok": False, "error": why}
    try:
        chosen, channels, fs = impacts.read_sample(sdir, sample or None)
        res = impacts.check(chosen, channels, fs, force=force or None, min_force=min_force,
                            block_s=block_s, fmax=min(fmax, 0.39 * fs), target=target,
                            min_coherence=min_coherence, modes_fmax=modes_fmax)
    except (FileNotFoundError, KeyError, ValueError) as e:
        text = str(e.args[0] if e.args else e)
        return {"ok": False, "error": text,
                "retry": "no raw data that can be read yet" in text or "has no sample yet" in text}
    except OSError as e:                     # a file the recording is writing this moment
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "retry": True}
    out_dir = sdir / "impacts" / res["sample"]
    try:
        files = [str(f) for f in impacts.write(res, out_dir)]
    except OSError as e:                     # the numbers are still worth showing
        log.warning("could not write the impact files to %s: %s", out_dir, e)
        files = []
    doc = {k: v for k, v in res.items() if k != "_frf"}
    return {"ok": True, "session": sdir.name, "result": doc, "curves": impacts.curves(res),
            "text": impacts.text(res), "files": files, "folder": str(out_dir)}


def add_routes(app: FastAPI, sessions_root: str | Path, ctl_port: int) -> None:
    root = Path(sessions_root)

    @app.get("/impact", response_class=HTMLResponse)
    def impact_page():
        return (STATIC_DIR / "impact.html").read_text(encoding="utf-8")

    @app.get("/api/impact/context")
    def impact_context(session: str = ""):
        try:
            return context(root, ctl_port, session)
        except Exception as e:  # noqa: BLE001 - say it on the page, keep the service up
            log.exception("impact context failed")
            return {"ok": False, "error": f"{type(e).__name__}: {e}", "sessions": []}

    def _said(text: str, status: int = 404) -> HTMLResponse:
        import html
        return HTMLResponse(f"<p style='font:15px system-ui;margin:30px'>{html.escape(text)}</p>",
                            status_code=status)

    @app.get("/api/impact/report", response_class=HTMLResponse)
    def impact_report(session: str = "", sample: str = ""):
        """The report of a hit check, as it lies in the session folder."""
        from nidaq_viblog import htmlreport
        sdir, _, why = _pick_session(root, ctl_port, session)
        if sdir is None:
            return _said(why)
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", sample or ""):
            return _said("no sample named")
        path = sdir / "impacts" / sample / "impacts.html"
        if not path.is_file():
            return _said(f"Sample {sample} of {sdir.name} has no report yet: check it on the "
                         "impact page first.")
        # on disk it refers to plotly.min.js in the session folder; here the service has it
        return path.read_text(encoding="utf-8").replace(
            f'src="../../{htmlreport.PLOTLY_FILE}"', 'src="/plotly.min.js"')

    @app.get("/api/impact/session-report", response_class=HTMLResponse)
    def session_report(session: str = "", tz: str = ""):
        """What a session holds, written into its folder and shown."""
        from nidaq_viblog import htmlreport
        sdir, _, why = _pick_session(root, ctl_port, session)
        if sdir is None:
            return _said(why)
        try:
            return htmlreport.write_session_report(sdir, tz or None).read_text(encoding="utf-8")
        except Exception as e:  # noqa: BLE001 - say it in the tab, keep the service up
            log.exception("session report failed")
            return _said(f"The report of {sdir.name} could not be made: "
                         f"{type(e).__name__}: {e}", 500)

    @app.get("/api/impact/result")
    def impact_result(session: str = "", sample: str = "", force: str = "",
                      min_force: float = 50.0, target: int = impacts.TARGET_HITS,
                      fmax: float = 1000.0, modes_fmax: float = 100.0,
                      min_coherence: float = 0.8, block_s: float = 4.0):
        try:
            return result(root, ctl_port, session=session, sample=sample, force=force,
                          min_force=min_force, target=target, fmax=fmax,
                          modes_fmax=modes_fmax, min_coherence=min_coherence, block_s=block_s)
        except Exception as e:  # noqa: BLE001
            log.exception("impact check failed")
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
