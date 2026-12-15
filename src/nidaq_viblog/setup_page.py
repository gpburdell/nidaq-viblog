"""The setup form, on the same local web service as viblog's live page.

``nidaq-viblog serve`` is viblog's service (live page, sessions) with two pages
more: ``/impact`` (:mod:`nidaq_viblog.impact_page`) and ``/setup``, the form that edits the setups of :mod:`nidaq_viblog.setups`,
and the check of a setup against the chassis and against the recording that is
running. The service does not start or stop a recording, and does not touch
the chassis: asking NI-DAQmx which devices are there works beside a run.
"""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path

from fastapi import Body, FastAPI
from fastapi.responses import HTMLResponse

from nidaq_viblog import setups

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
#: where the links to this project's pages go on viblog's page (after its last
#: tab button). Each opens in a tab of its own, so the live page stays up.
_NAV_MARK = '<button id="tabSessions">Sessions</button>'
_NAV_LINK = (_NAV_MARK
             + '\n    <a href="/setup" target="_blank" rel="noopener" style="text-decoration:none">'
               '<button type="button" title="the sensor table and field notes of this setup; '
               'opens in a new tab">Setup &#8599;</button></a>'
             + '\n    <a href="/impact" target="_blank" rel="noopener" style="text-decoration:none">'
               '<button type="button" title="hammer or heel-drop plate test with the force '
               'measured: FRF and coherence; opens in a new tab">Impact test &#8599;</button></a>')


def running_session(ctl_port: int) -> dict:
    """The recording that is running: its folder and its session.json, or
    ``{"running": False, "text": ...}``."""
    from viblog.control import send_command
    try:
        d = send_command(ctl_port, {"cmd": "describe"}, timeout_s=3.0)
    except OSError:
        return {"running": False, "text": "no recording is running "
                f"(nothing answers on control port {ctl_port})"}
    if not d.get("ok") or not d.get("session_dir"):
        return {"running": False, "text": "a recording answers but does not say what it "
                "is: " + str(d.get("error", ""))}
    sdir = Path(d["session_dir"])
    try:
        doc = json.loads((sdir / "session.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return {"running": False, "text": f"the recording's session.json cannot be read: {e}"}
    return {"running": True, "dir": sdir, "doc": doc}


def confirm(doc: dict, store: setups.SetupStore, ctl_port: int) -> dict:
    """Is this setup what is connected, and what is being recorded?"""
    checked = setups.check(doc)
    out: dict = {"ok": True, "check": checked,
                 "hardware": setups.compare_hardware(doc, setups.read_hardware())}
    run = running_session(ctl_port)
    if not run["running"]:
        out["running"] = {"running": False, "text": run["text"]}
        return out
    sdoc, sdir = run["doc"], run["dir"]
    source = str((sdoc.get("config") or {}).get("source_path") or "")
    info: dict = {"running": True, "session": sdir.name,
                  "started": str(sdoc.get("started_local") or "")[:19].replace("T", " "),
                  "config_file": source, "simulate": bool(sdoc.get("simulate"))}
    try:
        mine = store.path(str(doc.get("name", ""))).resolve()
        info["same_file"] = (store.root / source).resolve() == mine or Path(source).resolve() == mine
    except (ValueError, OSError):
        info["same_file"] = False
    if checked["errors"]:
        info["text"] = "the setup has errors: put them right, then confirm again"
        info["rows"], info["same"] = [], False
    else:
        info.update(setups.compare_running(doc, sdoc))
        n = info["differences"]
        info["text"] = (
            "the recording that is running uses this setup"
            if info["same"] and info["same_file"] else
            "the recording that is running has the channels of this setup, sensor for "
            "sensor (it was started with another file)" if info["same"] else
            f"the recording that is running differs from this setup in {n} "
            f"place{'s' if n != 1 else ''}: stop it and start it with this setup, or "
            "open the setup it was started with")
        if info["same"] and info["simulate"]:
            info["text"] += " (a simulated run: not the chassis)"
    out["running"] = info
    return out


def add_routes(app: FastAPI, store: setups.SetupStore, ctl_port: int) -> None:
    @app.get("/setup", response_class=HTMLResponse)
    def setup_page():
        return (STATIC_DIR / "setup.html").read_text(encoding="utf-8")

    @app.get("/api/setup/list")
    def setup_list():
        out = store.list()
        run = running_session(ctl_port)
        out["running"] = ({"running": True, "session": run["dir"].name,
                           "config_file": str((run["doc"].get("config") or {})
                                              .get("source_path") or "")}
                          if run["running"] else {"running": False, "text": run["text"]})
        out["kinds"] = list(setups.KINDS)
        out["point_kinds"] = list(setups.POINT_KINDS)
        out["default_bridge"] = dict(setups.DEFAULT_BRIDGE)
        return out

    @app.get("/api/setup/open")
    def setup_open(name: str = "", preset: bool = False):
        try:
            return {"ok": True, "doc": store.open(name, preset=preset) if name
                    else setups.blank()}
        except (ValueError, OSError, KeyError, TypeError) as e:
            return {"ok": False, "error": str(e)}

    @app.post("/api/setup/check")
    def setup_check(body: dict = Body(...)):
        doc = body.get("doc") or {}
        result = setups.check(doc)
        text = ""
        if not result["errors"]:
            text = setups.to_yaml(doc)
        return {"ok": not result["errors"], **result, "yaml": text}

    @app.post("/api/setup/save")
    def setup_save(body: dict = Body(...)):
        doc = body.get("doc") or {}
        try:
            result = store.save(doc, overwrite=bool(body.get("overwrite")))
        except (ValueError, OSError) as e:
            return {"ok": False, "errors": [str(e)], "warnings": []}
        if result.get("ok"):
            result["note"] = _keep_with_recording(doc, store, ctl_port)
        return result

    @app.get("/api/setup/hardware")
    def setup_hardware(chassis: str = ""):
        hw = setups.read_hardware()
        return {**hw, **setups.modules_of(hw, chassis)}

    @app.post("/api/setup/confirm")
    def setup_confirm(body: dict = Body(...)):
        try:
            return confirm(body.get("doc") or {}, store, ctl_port)
        except Exception as e:  # noqa: BLE001 - say it on the page, keep the service up
            log.exception("confirming a setup failed")
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _keep_with_recording(doc: dict, store: setups.SetupStore, ctl_port: int) -> str:
    """Field notes are often written after the recording was started. When the
    setup just saved is the one that is running (same file, same channels), put
    the saved file beside the session's own copy, as ``setup_edited.yaml``."""
    try:
        run = running_session(ctl_port)
        if not run["running"]:
            return ""
        source = str((run["doc"].get("config") or {}).get("source_path") or "")
        mine = store.path(str(doc["name"])).resolve()
        if (store.root / source).resolve() != mine and Path(source).resolve() != mine:
            return ""
        if not setups.compare_running(doc, run["doc"])["same"]:
            return ("The recording that is running was started with this setup as it was "
                    "before: stop it and start it again for the change to take effect.")
        shutil.copyfile(mine, run["dir"] / "setup_edited.yaml")
        return (f"The recording that is running ({run['dir'].name}) uses this setup: the "
                "notes as saved now are in its folder as setup_edited.yaml.")
    except Exception:  # noqa: BLE001 - the save itself is done
        log.exception("could not put the saved setup beside the running session")
        return ""


def create_app(ctl_port: int = 47555, sessions_root: str | Path = "sessions",
               setups_root: str | Path = ".") -> FastAPI:
    from viblog.service import STATIC_DIR as VIBLOG_STATIC
    from viblog.service import create_app as viblog_app

    app = viblog_app(ctl_port=ctl_port, sessions_root=sessions_root)
    # viblog's page with a link to the form in its header. viblog itself is
    # not changed: if its header is ever written differently the page is
    # served as it is, and the form is still at /setup.
    app.router.routes[:] = [r for r in app.router.routes
                            if not (getattr(r, "path", None) == "/"
                                    and "GET" in (getattr(r, "methods", None) or ()))]

    @app.get("/", response_class=HTMLResponse)
    def index():
        html = (VIBLOG_STATIC / "index.html").read_text(encoding="utf-8")
        return html.replace(_NAV_MARK, _NAV_LINK, 1)

    add_routes(app, setups.SetupStore(setups_root), ctl_port)
    from nidaq_viblog import impact_page
    impact_page.add_routes(app, sessions_root, ctl_port)
    return app


def serve(port: int = 8080, ctl_port: int = 47555, sessions_root: str = "sessions",
          setups_root: str = ".") -> None:
    import uvicorn
    app = create_app(ctl_port=ctl_port, sessions_root=sessions_root, setups_root=setups_root)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
