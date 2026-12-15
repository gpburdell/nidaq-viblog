"""The setup form's document: to a run configuration and back, its checks, its
files, and the comparison with a recording and with the chassis."""

import copy
import json
from pathlib import Path

import pytest
import yaml

from nidaq_viblog import cli, setup_page, setups
from nidaq_viblog.config import load


def _doc() -> dict:
    """A triaxial and a hammer on module 1, a plate on module 3; module 2 unused."""
    return {
        "name": "lab_a_1", "site": "lab_a", "chassis": "cDAQ2", "rate_hz": 5120,
        "settle_s": 0, "bias_check": False,
        "modules": [{"device": "cDAQ2Mod1", "model": "NI-9234", "index": 1},
                    {"device": "cDAQ2Mod2", "model": "NI-9234", "index": 2},
                    {"device": "cDAQ2Mod3", "model": "NI-9237", "index": 3}],
        "sensors": [
            {"label": "N", "kind": "accelerometer", "model": "PCB 356B18", "sn": "1001",
             "use": True, "position": "A1", "location": "slab, 2 ft east of C-4",
             "channels": [
                 {"device": "cDAQ2Mod1", "physical": "ai0", "axis": "x", "sensitivity": 1022.5},
                 {"device": "cDAQ2Mod1", "physical": "ai1", "axis": "y", "sensitivity": 939.8},
                 {"device": "cDAQ2Mod1", "physical": "ai2", "axis": "z", "sensitivity": 1083.3}]},
            {"label": "H", "kind": "hammer", "model": "PCB 086D50", "sn": "77", "use": True,
             "position": "", "location": "",
             "channels": [{"device": "cDAQ2Mod1", "physical": "ai3", "sensitivity": 1.0,
                           "unit": "lbf"}]},
            {"label": "P", "kind": "plate", "model": "heel-drop plate", "sn": "", "use": True,
             "position": "", "location": "",
             "channels": [{"device": "cDAQ2Mod3", "physical": "ai0", "unit": "lbf",
                           "bridge": {"config": "full", "excitation_v": 2.5,
                                      "nominal_ohm": 350, "rated_output_mv_per_v": -2.1461,
                                      "zero_mv_per_v": -0.0511, "capacity": 1000}}]},
            {"label": "F", "kind": "accelerometer", "model": "PCB 393B05", "sn": "2002",
             "use": False, "position": "", "location": "",
             "channels": [{"device": "cDAQ2Mod2", "physical": "ai0", "axis": "z",
                           "sensitivity": 10000}]},
        ],
        "points": [{"name": "H1", "kind": "hammer", "where": "midspan of bay C-D / 3-4",
                    "note": "medium tip"},
                   {"name": "D1", "kind": "heel drop", "where": "1 ft north of H1", "note": ""}],
        "notes": "slab on grade, air handler running",
        "base": {},
    }


def test_the_document_makes_a_configuration_the_run_loads(tmp_path):
    doc = _doc()
    assert setups.check(doc)["errors"] == []
    path = tmp_path / "lab_a_1.yaml"
    path.write_text(setups.to_yaml(doc), encoding="utf-8")
    session_cfg, nidaq = load(path)
    assert session_cfg.site == "lab_a"
    # module 2 has no sensor in use and is left out; module 3 keeps its number
    assert [(m.device, m.index, m.model) for m in nidaq.modules] == [
        ("cDAQ2Mod1", 1, "NI-9234"), ("cDAQ2Mod3", 3, "NI-9237")]
    ch = {c.physical: c for c in nidaq.modules[0].channels}
    assert [ch[a].sensor.sensitivity_mv_per_g for a in ("ai0", "ai1", "ai2", "ai3")] == [
        1022.5, 939.8, 1083.3, 1.0]
    assert (ch["ai2"].axis, ch["ai2"].group, ch["ai2"].position, ch["ai2"].sensor.sn) == (
        "z", "N", "A1", "1001")
    assert (ch["ai3"].quantity, ch["ai3"].unit, ch["ai3"].role) == ("force", "lbf", "excitation")
    plate = nidaq.modules[1].channels[0]
    assert plate.bridge["rated_output_mv_per_v"] == -2.1461 and not plate.iepe


def test_field_notes_and_unused_sensors_come_back_from_the_file():
    doc = _doc()
    raw = yaml.safe_load(setups.to_yaml(doc))
    assert raw["setup"]["points"][0] == {"name": "H1", "kind": "hammer",
                                         "where": "midspan of bay C-D / 3-4",
                                         "note": "medium tip"}
    back = setups.from_config(raw, "lab_a_1")
    assert back["notes"] == doc["notes"] and back["points"] == doc["points"]
    assert [m["device"] for m in back["modules"]] == ["cDAQ2Mod1", "cDAQ2Mod2", "cDAQ2Mod3"]
    by_label = {s["label"]: s for s in back["sensors"]}
    assert by_label["F"]["use"] is False and by_label["F"]["sn"] == "2002"
    assert by_label["N"]["use"] and len(by_label["N"]["channels"]) == 3
    assert by_label["N"]["location"] == "slab, 2 ft east of C-4"
    # and the second trip changes nothing
    assert setups.from_config(yaml.safe_load(setups.to_yaml(back)), "lab_a_1") == back


@pytest.mark.parametrize("preset", ["source_impact.yaml", "source_operating.yaml",
                                    "bench_frf.yaml", "floor_human.yaml"])
def test_a_preset_opened_and_written_again_runs_the_same_channels(preset, tmp_path):
    raw = yaml.safe_load(Path(preset).read_text(encoding="utf-8"))
    doc = setups.from_config(raw, "copy")
    _, nidaq = load(preset)
    theirs = {f"{m.device}/{c.physical}": c.facts() for m in nidaq.modules for c in m.channels}
    assert setups.setup_facts(doc) == theirs
    # what the form does not show is carried along (processing, raw, project ...)
    written = yaml.safe_load(setups.to_yaml(doc))
    for key in raw:
        if key not in ("nidaq", "setup"):
            assert written[key] == raw[key], key


def _errors(change) -> str:
    doc = _doc()
    change(doc)
    return " | ".join(setups.check(doc)["errors"])


def test_check_says_what_is_wrong():
    assert "sensitivity" in _errors(
        lambda d: d["sensors"][0]["channels"][1].update(sensitivity=None))
    assert "also given to" in _errors(
        lambda d: d["sensors"][1]["channels"][0].update(physical="ai0"))
    assert "NI-9237" in _errors(
        lambda d: d["sensors"][2]["channels"][0].update(device="cDAQ2Mod1", physical="ai3")
        or d["sensors"][1].update(use=False))
    assert "bridge module" in _errors(
        lambda d: d["sensors"][1]["channels"][0].update(device="cDAQ2Mod3", physical="ai1"))
    assert "label" in _errors(lambda d: d["sensors"][0].update(label=""))
    assert "same axis" in _errors(lambda d: d["sensors"][0]["channels"][1].update(axis="x"))
    assert "setup name" in _errors(lambda d: d.update(name="../elsewhere"))
    assert "no sensor is in use" in _errors(
        lambda d: [s.update(use=False) for s in d["sensors"]])
    assert "listed twice" in _errors(lambda d: d["points"][1].update(name="H1"))
    # the run's own loader has the last word: 5000 S/s is not a rate of the module
    assert "native" in _errors(lambda d: d.update(rate_hz=5000))
    # an unused sensor may be incomplete
    assert _errors(lambda d: d["sensors"][3]["channels"][0].update(sensitivity=None)) == ""


def test_check_warns_about_a_sensor_without_a_position():
    doc = _doc()
    doc["sensors"][0].update(position="", location="")
    out = setups.check(doc)
    assert out["errors"] == [] and any("no position" in w for w in out["warnings"])


def test_store_saves_lists_and_opens(tmp_path):
    (tmp_path / "preset.yaml").write_text(
        Path("source_impact.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "other.yaml").write_text("not: a run configuration\n", encoding="utf-8")
    store = setups.SetupStore(tmp_path)
    doc = _doc()
    saved = store.save(doc)
    assert saved["ok"] and Path(saved["file"]) == tmp_path / "setups" / "lab_a_1.yaml"
    assert saved["command"] == "uv run nidaq-viblog run --config setups/lab_a_1.yaml"
    again = store.save(doc)                      # not replaced without being asked
    assert not again["ok"] and again["exists"]
    assert store.save(doc, overwrite=True)["ok"]
    listed = store.list()
    assert [s["name"] for s in listed["setups"]] == ["lab_a_1"]
    assert [s["label"] for s in listed["setups"][0]["sensors"]] == ["N", "H", "P"]
    assert [s["name"] for s in listed["presets"]] == ["preset"]
    opened = store.open("lab_a_1")
    assert opened["points"] == doc["points"] and not opened["from_preset"]
    assert store.open("preset", preset=True)["from_preset"]
    with pytest.raises(ValueError):
        store.open("../preset")
    bad = copy.deepcopy(doc)
    bad["sensors"][0]["channels"][0]["sensitivity"] = 0
    assert not store.save(bad, overwrite=True)["ok"]
    assert store.open("lab_a_1")["sensors"][0]["channels"][0]["sensitivity"] == 1022.5


HARDWARE = {"ok": True, "driver": "20.1", "devices": [
    {"name": "cDAQ2", "product_type": "cDAQ-9174", "serial": 1, "simulated": False,
     "chassis": "", "inputs": 0},
    {"name": "cDAQ2Mod1", "product_type": "NI 9234", "serial": 11, "simulated": False,
     "chassis": "cDAQ2", "inputs": 4},
    {"name": "cDAQ2Mod2", "product_type": "NI 9234", "serial": 12, "simulated": False,
     "chassis": "cDAQ2", "inputs": 4},
    {"name": "cDAQ2Mod3", "product_type": "NI 9237", "serial": 13, "simulated": False,
     "chassis": "cDAQ2", "inputs": 4},
    {"name": "SimDev1Mod1", "product_type": "NI 9234", "serial": 0, "simulated": True,
     "chassis": "SimDev1", "inputs": 4},
]}


def test_the_chassis_gives_the_module_list_and_is_compared():
    found = setups.modules_of(HARDWARE)
    assert found["chassis"] == "cDAQ2"            # the real one, not the simulated one
    assert [(m["device"], m["model"], m["index"]) for m in found["modules"]] == [
        ("cDAQ2Mod1", "NI-9234", 1), ("cDAQ2Mod2", "NI-9234", 2), ("cDAQ2Mod3", "NI-9237", 3)]
    doc = _doc()
    out = setups.compare_hardware(doc, HARDWARE)
    assert out["ok"] and [r["device"] for r in out["rows"]] == ["cDAQ2Mod1", "cDAQ2Mod3"]
    swapped = copy.deepcopy(HARDWARE)
    swapped["devices"][3]["product_type"] = "NI 9234"     # a 9234 where the bridge should be
    del swapped["devices"][1]                             # and module 1 pulled out
    out = setups.compare_hardware(doc, swapped)
    assert not out["ok"] and [r["state"] for r in out["rows"]] == ["missing", "different"]
    assert not setups.compare_hardware(doc, {"ok": False, "error": "no driver"})["ok"]


def _run(path: Path, out: Path, seconds: float = 0.6) -> Path:
    """A short simulated recording of a setup file, as `run --sim-nidaq` makes it."""
    text = path.read_text(encoding="utf-8").replace("output_dir: sessions",
                                                    f"output_dir: {out.as_posix()}")
    path.write_text(text, encoding="utf-8")
    assert cli.main(["run", "--config", str(path), "--sim-nidaq",
                     "--duration", str(seconds)]) == 0
    return sorted(p for p in out.iterdir() if p.is_dir())[-1]


def test_a_recording_is_compared_with_the_setup_channel_by_channel(tmp_path):
    store = setups.SetupStore(tmp_path)
    doc = _doc()
    doc["base"] = {**copy.deepcopy(setups.DEFAULT_BASE), "control": {"port": 0}}
    saved = store.save(doc)
    assert saved["ok"], saved
    sdir = _run(Path(saved["file"]), tmp_path / "sessions")
    # the file the run was started with is kept with the data, field notes and all
    kept = yaml.safe_load((sdir / "setup.yaml").read_text(encoding="utf-8"))
    assert kept["setup"]["points"][1]["name"] == "D1"
    sdoc = json.loads((sdir / "session.json").read_text(encoding="utf-8"))

    same = setups.compare_running(doc, sdoc)
    assert same["same"] and same["differences"] == 0
    assert [r["input"] for r in same["rows"]] == [
        "cDAQ2Mod1/ai0", "cDAQ2Mod1/ai1", "cDAQ2Mod1/ai2", "cDAQ2Mod1/ai3", "cDAQ2Mod3/ai0"]

    other = copy.deepcopy(doc)                    # another accelerometer was put on
    other["sensors"][0].update(model="PCB 393B05", sn="3003")
    other["sensors"][0]["channels"][2]["sensitivity"] = 10010.0
    other["sensors"][3]["use"] = True             # and the far one connected
    out = setups.compare_running(other, sdoc)
    assert not out["same"]
    by_input = {r["input"]: r for r in out["rows"]}
    assert by_input["cDAQ2Mod1/ai3"]["state"] == "same"
    z = by_input["cDAQ2Mod1/ai2"]
    assert z["state"] == "different" and z["sensor"] == "N-Z"
    assert {i["what"] for i in z["items"]} == {"model", "serial no.", "sensitivity"}
    assert "setup 10010.0, recording 1083.3" in z["text"]
    assert by_input["cDAQ2Mod2/ai0"]["state"] == "only setup"
    assert out["differences"] == 4

    slower = copy.deepcopy(doc)
    slower["rate_hz"] = 2560
    assert not setups.compare_running(slower, sdoc)["rate"]["same"]


def test_the_service_has_the_form_beside_the_live_page(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(setups, "read_hardware", lambda: HARDWARE)
    (tmp_path / "preset.yaml").write_text(
        Path("source_impact.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    client = TestClient(setup_page.create_app(ctl_port=1, sessions_root=tmp_path / "sessions",
                                              setups_root=tmp_path))
    assert 'href="/setup"' in client.get("/").text        # viblog's page, with the link
    page = client.get("/setup").text
    assert "Field notes" in page and "Confirm against the chassis" in page

    assert client.get("/api/setup/open").json()["doc"]["sensors"] == []
    preset = client.get("/api/setup/open", params={"name": "preset", "preset": True}).json()
    assert preset["ok"] and {s["label"] for s in preset["doc"]["sensors"]} >= {"N", "F", "H"}
    assert not client.get("/api/setup/open", params={"name": "none"}).json()["ok"]

    doc = _doc()
    checked = client.post("/api/setup/check", json={"doc": doc}).json()
    assert checked["ok"] and "sensitivity_mv_per_g: 1083.3" in checked["yaml"]
    saved = client.post("/api/setup/save", json={"doc": doc}).json()
    assert saved["ok"] and (tmp_path / "setups" / "lab_a_1.yaml").is_file()
    assert not client.post("/api/setup/save", json={"doc": doc}).json()["ok"]
    listed = client.get("/api/setup/list").json()
    assert [s["name"] for s in listed["setups"]] == ["lab_a_1"]
    assert listed["running"]["running"] is False

    hw = client.get("/api/setup/hardware").json()
    assert hw["chassis"] == "cDAQ2" and len(hw["modules"]) == 3
    confirmed = client.post("/api/setup/confirm", json={"doc": doc}).json()
    assert confirmed["hardware"]["ok"]
    assert confirmed["running"]["running"] is False
    assert "no recording is running" in confirmed["running"]["text"]


def test_check_setup_reads_a_file_as_the_run_would(tmp_path, capsys):
    good = tmp_path / "lab_a_1.yaml"
    good.write_text(setups.to_yaml(_doc()), encoding="utf-8")
    assert cli.main(["check-setup", str(good)]) == 0
    said = capsys.readouterr().out
    assert "cDAQ2Mod1/ai2" in said and "N-Z" in said and "1083.3 mV/g" in said
    assert "+/-4.616 g" in said and "-2.1461 mV/V" in said and "+/-1000 lbf" in said
    assert "point H1" in said and "on file, not in use: F PCB 393B05 sn 2002" in said
    assert "can be run" in said

    # written by hand: an input given to two sensors, and a rate the module has not got
    raw = yaml.safe_load(good.read_text(encoding="utf-8"))
    raw["nidaq"]["modules"][0]["channels"][3]["physical"] = "ai0"
    bad = tmp_path / "twice.yaml"
    bad.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    raw["nidaq"]["rate_hz"] = 5000
    worse = tmp_path / "rate.yaml"
    worse.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    assert cli.main(["check-setup", str(bad), str(worse)]) == 2
    said = capsys.readouterr().out
    assert "also given to" in said and "native" in said and said.count("CANNOT BE RUN") == 2


def test_the_example_setups_of_the_guide_can_be_run_and_survive_the_form():
    """docs/WRITING_SETUPS.md hands these files to whoever writes setups by
    hand: each must load, and opening and saving it on the form must leave the
    channel table as it was written."""
    folder = Path(__file__).resolve().parents[1] / "docs" / "setup_examples"
    files = sorted(folder.glob("*.yaml"))
    assert len(files) >= 3
    for f in files:
        text, ok = setups.report(f)
        assert ok, text
        raw = yaml.safe_load(f.read_text(encoding="utf-8"))
        assert raw["setup"]["name"] == f.stem
        doc = setups.from_config(raw, f.stem)
        assert setups.check(doc)["errors"] == []
        again = yaml.safe_load(setups.to_yaml(doc))
        assert again["nidaq"] == raw["nidaq"], f.name
        assert again["setup"]["points"] == raw["setup"]["points"]
        assert len(again["setup"].get("unused", [])) == len(raw["setup"].get("unused", []))


def test_serve_takes_viblogs_arguments_and_the_setups_folder(monkeypatch):
    seen = {}
    monkeypatch.setattr(setup_page, "serve", lambda **kw: seen.update(kw))
    assert cli.main(["serve", "--port", "8081", "--ctl-port", "47556", "--root", "s",
                     "--setups", "job"]) == 0
    assert seen == {"port": 8081, "ctl_port": 47556, "sessions_root": "s",
                    "setups_root": "job"}
