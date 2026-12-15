"""The floor workflow of viblog on the wired kit, through this project's source.

One simulated run of a human-comfort project on two NI-9234 modules (three
single-axis accelerometers A, B, C; C on the second module) goes through what
an operator does on a floor: place the sensors, make a heel-drop test from the
live page, take two named samples, then write the reports. Everything but the
source is viblog's code; this holds the two together.

The computer is wherever the test runs; the floor is said to be in Denver.
"""

from __future__ import annotations

import json
import socket
import textwrap
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from viblog.runner import Runner
from viblog.service import create_app
from viblog.session import Session

from nidaq_viblog import cli
from nidaq_viblog.config import load
from nidaq_viblog.nidaq_source import NidaqSource

# the simulated floor: (frequency Hz, start amplitude g, damping ratio)
FLOOR = [(6.4, 0.030, 0.030), (9.1, 0.020, 0.020), (14.7, 0.020, 0.015)]
# the sensor on the second module moves against the others in the second mode
FLOOR_2 = [(6.4, 0.015, 0.030), (9.1, -0.016, 0.020), (14.7, 0.008, 0.015)]
SAMPLE_S = 11.0

CONFIG = """
    site: wired7
    time_zone: America/Denver
    project: {{type: human, raw_from_start: false}}
    output_dir: {out}
    nidaq:
      rate_hz: 2048
      settle_s: 0
      modules:
        - device: cDAQ1Mod1
          channels:
            - physical: ai0
              sensor: {{model: PCB 393B05, sn: "111", sensitivity_mv_per_g: 10000}}
              orientation: "label up"
              axis: z
              location: "mid-bay"
              group: A
            - physical: ai1
              sensor: {{model: PCB 393B05, sn: "222", sensitivity_mv_per_g: 10000}}
              orientation: "z, vertical"
              group: B
        - device: cDAQ1Mod2
          channels:
            - physical: ai0
              sensor: {{model: PCB 393B05, sn: "333", sensitivity_mv_per_g: 10000}}
              orientation: "z, vertical"
              group: C
    ring_seconds: 60
    poll_ms: 50
    health_interval_s: 0.5
    control: {{port: {port}}}
    simulate:
      nodes:
        - address: 1
          tones: [[12.5, 0.0003]]
          modes: {floor}
          impact_times: [3.0, 9.0, 15.0]
        - address: 2
          tones: [[12.5, 0.0003]]
          modes: {floor_2}
          impact_times: [3.0, 9.0, 15.0]
"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(get, want, timeout_s: float) -> dict:
    deadline = time.monotonic() + timeout_s
    seen = {}
    while time.monotonic() < deadline:
        seen = get()
        if want(seen):
            return seen
        time.sleep(0.1)
    raise AssertionError(f"not reached in {timeout_s} s: {seen}")


@pytest.fixture(scope="module")
def floor(tmp_path_factory):
    base = tmp_path_factory.mktemp("sessions")
    port = _free_port()
    path = base / "floor.yaml"
    path.write_text(textwrap.dedent(CONFIG).format(
        out=base.as_posix(), port=port, floor=json.dumps([list(m) for m in FLOOR]),
        floor_2=json.dumps([list(m) for m in FLOOR_2])), encoding="utf-8")
    session_cfg, nidaq_cfg = load(path)
    session = Session(session_cfg)
    source = NidaqSource.with_sim(nidaq_cfg, sim_nodes=session_cfg.sim_nodes)
    runner = Runner(session_cfg, source, session, simulate=True)
    thread = threading.Thread(target=lambda: runner.run(duration_s=52.0))
    thread.start()
    client = TestClient(create_app(ctl_port=port, sessions_root=base))
    seen = {"describe": _wait(lambda: client.get("/api/live/describe").json(),
                              lambda d: d.get("ok"), 5.0)}
    seen["layout"] = client.post("/api/layout", json={
        "bay": "bay C-4, level 7", "row_a": "north wall",
        "sensors": {"A": "B2", "B": "A2", "C": "A3"}, "heel_drop_at": "B2"}).json()
    seen["start"] = client.post("/api/heeldrop/start",
                                json={"n_drops": 3, "pre_s": 1, "post_s": 3}).json()
    assert seen["start"].get("state") == "settling", seen["start"]

    def heel():
        return client.get("/api/heeldrop/status").json()

    seen["done"] = _wait(heel, lambda s: s.get("state") == "done", 25.0)
    seen["result"] = client.get("/api/heeldrop/result").json()
    seen["status"] = client.get("/api/status").json()

    def samples():
        return client.get("/api/live/samples").json()

    for name in ("walk, damper off", "walk, damper on"):
        _wait(samples, lambda s: not s.get("open"), 5.0)
        client.post("/api/control", json={"raw_enabled": True, "duration_s": SAMPLE_S,
                                          "location": "bay C-4", "test_name": name})
        _wait(samples, lambda s: s.get("open"), 3.0)
        if name.endswith("off"):
            client.post("/api/mark", json={"name": "at mid-bay"})
        _wait(samples, lambda s: not s.get("open"), SAMPLE_S + 5.0)
    seen["samples"] = samples()
    thread.join(timeout=90)
    assert not thread.is_alive()
    yield session, seen


def _doc(session) -> dict:
    return json.loads((Path(session.dir) / "session.json").read_text(encoding="utf-8"))


def test_the_sensor_table_comes_from_the_wired_table(floor) -> None:
    session, seen = floor
    sensors = {s["label"]: s for s in _doc(session)["sensors"]}
    assert set(sensors) == {"A", "B", "C"}
    assert sensors["A"]["model"] == "PCB 393B05" and sensors["A"]["serial"] == "111"
    assert sensors["A"]["location"] == "mid-bay" and sensors["B"]["location"] == ""
    # A's axis is the one given (its note says nothing); B's is read from its note
    assert [c["axis"] for s in "ABC" for c in sensors[s]["channels"]] == ["z", "z", "z"]
    assert (sensors["C"]["channels"][0]["node"], sensors["C"]["channels"][0]["name"]) == (2, "ai0")
    assert sensors["C"]["serial"] == "333"
    # and the live page is told the same
    told = seen["describe"]["heel_drop_sensors"]
    assert {k: (v["node"], v["channel"], v["serial"]) for k, v in told.items()} == {
        "A": (1, "ai0", "111"), "B": (1, "ai1", "222"), "C": (2, "ai0", "333")}


def test_the_session_is_a_human_comfort_project_in_site_time(floor) -> None:
    session, seen = floor
    doc = _doc(session)
    assert doc["format"] == 2 and doc["project"]["type"] == "human"
    assert doc["project"]["recipe"] == "logger_human" and doc["project"]["raw"] == "samples"
    assert doc["project"]["limits"]["espa_pct_g"] == 0.5
    assert doc["time_zone"]["site"] == "America/Denver"
    assert seen["samples"]["time_zone"] == "America/Denver"
    assert [s["column"] for s in doc["processing"]["per_second"]] == ["espa_dg11_pct_g"]
    assert doc["layout"]["sensors"] == {"A": "B2", "B": "A2", "C": "A3"}


def test_a_heel_drop_test_finds_the_floor(floor) -> None:
    session, seen = floor
    assert seen["start"]["state"] == "settling" and seen["start"]["test"] == "hd01"
    summary = seen["result"]["summary"]
    assert summary["n_drops"] == 3 and summary["reference"] == "A"
    for mode, (f, _, zeta) in zip(summary["modes"], FLOOR):
        assert mode["frequency_hz"] == pytest.approx(f, abs=0.1)
        assert mode["damping"] == pytest.approx(zeta, rel=0.3)
    # B is on the same module as A and rings as it does; C, on the other
    # module, moves with A in the first mode and against it in the second
    assert summary["modes"][0]["others"]["B"]["ratio"] == pytest.approx(1.0, rel=0.1)
    assert summary["modes"][0]["others"]["C"]["moves"] == "with"
    assert summary["modes"][0]["others"]["C"]["ratio"] == pytest.approx(0.5, rel=0.2)
    assert summary["modes"][1]["others"]["C"]["moves"] == "against"
    doc = _doc(session)
    (test,) = doc["heel_drop"]                          # one entry a test made in the session
    assert test["test"] == "hd01"
    assert [round(m["frequency_hz"], 1) for m in test["summary"]["modes"]] == [6.4, 9.1, 14.7]
    assert (Path(session.dir) / "heeldrop" / "hd01").is_dir()


def test_the_health_card_is_a_wired_module(floor) -> None:
    _, seen = floor
    nodes = seen["status"]["status"]["nodes"]
    assert set(nodes) == {"1", "2"}
    for n in nodes.values():
        assert n["wired"] is True and n["battery"] is None
        assert n["notes"] == [{"text": "buffer overflows 0", "bad": False}]


def test_samples_are_named_and_listed_in_site_time(floor, capsys) -> None:
    session, seen = floor
    samples = _doc(session)["samples"]
    assert [s["test_name"] for s in samples] == ["heel drop test hd01", "walk, damper off",
                                                 "walk, damper on"]
    walk = samples[1]
    assert walk["location"] == "bay C-4" and [m["name"] for m in walk["marks"]] == ["at mid-bay"]
    assert (walk["t_stop_ns"] - walk["t_start_ns"]) / 1e9 == pytest.approx(SAMPLE_S, abs=1.0)
    assert cli.main(["samples", str(session.dir)]) == 0
    out = capsys.readouterr().out
    assert "America/Denver" in out and "site" in out
    assert "bay C-4 / walk, damper off" in out and "hd01" in out


def test_reports_are_by_sample(floor) -> None:
    from docx import Document
    from viblog.report import build_report, build_summary_report

    session, _ = floor
    sdir = Path(session.dir)
    summary = Document(str(build_summary_report(sdir)))
    cells = [c.text for t in summary.tables for row in t.rows for c in row.cells]
    assert any("walk, damper off" in c for c in cells) and any("walk, damper on" in c for c in cells)
    assert any("America/Denver" in p.text for p in summary.paragraphs) or any(
        "America/Denver" in c for c in cells)
    ids = [s["id"] for s in _doc(session)["samples"]]
    assert all((sdir / "summary_report" / f"sample_{i}_espa_1s.png").is_file() for i in ids[1:])

    build_report(sdir)
    # band spectra of each walking sample alone, from its raw data
    for i in ids[1:]:
        assert (sdir / "report" / f"sample_{i}_accel.png").is_file()
        assert (sdir / "report" / "tables" / f"sample_{i}_vel_third_octave.csv").is_file()


def test_two_samples_side_by_side(floor) -> None:
    from viblog import compare_samples

    session, _ = floor
    sdir = Path(session.dir)
    _, off, on = [s["id"] for s in _doc(session)["samples"]]
    out = compare_samples.build(sdir, off, on, labels=("off", "on"))
    assert out.is_file() and out.suffix == ".docx"
    numbers = json.loads((out.parent / "numbers.json").read_text(encoding="utf-8"))
    assert numbers, "numbers.json is empty"
    # the floor's frequencies are those of the heel-drop test made in this session
    assert compare_samples.floor_frequencies(_doc(session)) == pytest.approx(
        [6.4, 9.1, 14.7], abs=0.1)
