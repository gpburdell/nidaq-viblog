"""Force channels and the hit check of an impact sample.

One simulated run at 5120 S/s on two NI-9234 modules (a near triaxial
accelerometer and the hammer on the first, a far one and a fourth vertical on
the second) records one sample while the simulated floor is hit every 5 s.
`nidaq-viblog impacts` then has to find the hits, accept them, and find the
floor coherent with the force. The rest checks the verdicts on made-up records.
"""

from __future__ import annotations

import json
import textwrap
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from viblog.runner import Runner
from viblog.service import create_app
from viblog.session import Session

from nidaq_viblog import cli, impacts
from nidaq_viblog.config import NidaqConfig, load
from nidaq_viblog.nidaq_source import NidaqSource, channel_plan
from test_floor_parity import _free_port, _wait

SAMPLE_S = 27.0

CONFIG = """
    site: impact
    project: {{type: equipment, raw_from_start: false}}
    output_dir: {out}
    nidaq:
      rate_hz: 5120
      settle_s: 0
      modules:
        - device: cDAQ1Mod1
          channels:
            - {{physical: ai0, sensor: {{sensitivity_mv_per_g: 1000}}, axis: x, group: N}}
            - {{physical: ai1, sensor: {{sensitivity_mv_per_g: 1000}}, axis: y, group: N}}
            - physical: ai2
              sensor: {{sensitivity_mv_per_g: 1000}}
              axis: z
              group: N
              position: N
              distance_ft: 1.0
              distance_from: hit point S
            - physical: ai3
              quantity: force
              unit: lbf
              sensor: {{model: hammer, sn: "9", sensitivity_mv_per_unit: 0.98}}
              group: H
        - device: cDAQ1Mod2
          channels:
            - {{physical: ai0, sensor: {{sensitivity_mv_per_g: 10000}}, axis: x, group: F}}
            - {{physical: ai1, sensor: {{sensitivity_mv_per_g: 10000}}, axis: y, group: F}}
            - {{physical: ai2, sensor: {{sensitivity_mv_per_g: 10000}}, axis: z, group: F}}
            - {{physical: ai3, sensor: {{sensitivity_mv_per_g: 10000}}, axis: z, group: W}}
    raw: {{segment_seconds: 10}}
    ring_seconds: 30
    poll_ms: 50
    health_interval_s: 0.5
    control: {{port: {port}}}
    simulate:
      nodes:
        - address: 1
          channels: [ai0, ai1, ai2, ai3]
          tones: [[63.0, 0.0002]]
          modes: [[31.5, 0.40, 0.05], [120.0, 0.60, 0.04], [410.0, 0.50, 0.03]]
          impact_every_s: 5
        - address: 2
          channels: [ai0, ai1, ai2, ai3]
          tones: [[63.0, 0.0002]]
          modes: [[31.5, 0.08, 0.05], [120.0, 0.05, 0.04], [410.0, 0.01, 0.03]]
          impact_every_s: 5
"""


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    base = tmp_path_factory.mktemp("sessions")
    port = _free_port()
    path = base / "impact.yaml"
    path.write_text(textwrap.dedent(CONFIG).format(out=base.as_posix(), port=port),
                    encoding="utf-8")
    session_cfg, nidaq_cfg = load(path)
    session = Session(session_cfg)
    source = NidaqSource.with_sim(nidaq_cfg, sim_nodes=session_cfg.sim_nodes)
    runner = Runner(session_cfg, source, session, simulate=True)
    out = {}
    thread = threading.Thread(target=lambda: out.update(runner.run(duration_s=SAMPLE_S + 6.0)))
    thread.start()
    client = TestClient(create_app(ctl_port=port, sessions_root=base))
    _wait(lambda: client.get("/api/live/describe").json(), lambda d: d.get("ok"), 5.0)

    def samples():
        return client.get("/api/live/samples").json()

    client.post("/api/control", json={"raw_enabled": True, "duration_s": SAMPLE_S,
                                      "location": "shaker room",
                                      "test_name": "impact: medium @ S"})
    _wait(samples, lambda s: s.get("open"), 3.0)
    _wait(samples, lambda s: not s.get("open"), SAMPLE_S + 5.0)
    thread.join(timeout=60)
    assert not thread.is_alive()
    return Path(session.dir), out


def test_eight_channels_at_5120_lose_nothing(run) -> None:
    _, summary = run
    assert summary["nodes"], summary
    for node in summary["nodes"].values():
        assert node["missing_sweeps"] == 0 and node["gap_events"] == 0, summary


def test_the_session_says_what_each_channel_measures(run) -> None:
    session, _ = run
    doc = json.loads((session / "session.json").read_text(encoding="utf-8"))
    facts = {n["address"]: n["snapshot"]["sensors"] for n in doc["nodes"]}
    hammer = facts[1]["ai3"]
    assert (hammer["quantity"], hammer["unit"], hammer["role"]) == ("force", "lbf", "excitation")
    assert hammer["range"] == pytest.approx(5102.04, abs=0.01)
    near = facts[1]["ai2"]
    assert (near["quantity"], near["unit"], near["role"]) == ("acceleration", "g", "response")
    assert near["range_g"] == 5.0 and near["sensitivity_mv_per_g"] == 1000
    assert (near["position"], near["distance_ft"], near["distance_from"]) == (
        "N", 1.0, "hit point S")
    channels, rates = impacts.session_channels(session)
    assert [c.key for c in channels] == ["N-x", "N-y", "N-z", "H", "F-x", "F-y", "F-z", "W-z"]
    assert set(rates.values()) == {5120.0}


def test_the_hit_check_accepts_the_hits_and_finds_the_floor_coherent(run, capsys) -> None:
    session, _ = run
    assert cli.main(["impacts", str(session), "--target", "3"]) == 0
    said = capsys.readouterr().out
    assert "ENOUGH" in said and "Force channel H (lbf)" in said
    result = json.loads((session / "impacts" / "s001" / "impacts.json").read_text("utf-8"))
    assert result["test_name"] == "impact: medium @ S"
    assert result["accepted"] >= 3
    for hit in result["hits"]:
        if hit["used"]:
            assert hit["peak"] == pytest.approx(800.0, rel=0.03)
    # a 4 ms half-sine has its first zero at 375 Hz: the reach is below that
    assert 150 < result["force"]["reach_hz"] < 375
    by_channel = {r["channel"]: r for r in result["responses"]}
    near, far = by_channel["N-z"], by_channel["F-z"]
    assert near["coherent"]["from_hz"] <= 31.5 and near["coherent"]["to_hz"] >= 125
    assert far["share_of_range"] < near["share_of_range"] * 10    # 0.5 g against 5 g range
    assert (session / "impacts" / "s001" / "impacts.png").stat().st_size > 20_000
    assert (session / "impacts" / "s001" / "hits.csv").read_text().count("\n") == len(
        result["hits"]) + 1


# -- verdicts on made-up records ---------------------------------------------

FS = 5120.0


class _Sample:
    id, test_name, location = "s009", "impact: hard @ S", ""


def _record(peaks, *, response_gain=1e-4, response_range=0.5, force_range=5102.0,
            spacing_s=5.0, double_at=None, damping=0.05):
    """A hammer record: a 3 ms pulse per peak, a floor of 40 Hz answering it."""
    n = int((len(peaks) * spacing_s + 1.0) * FS)
    t = np.arange(n) / FS
    force = np.random.default_rng(1).normal(0, 0.3, n)
    resp = np.random.default_rng(2).normal(0, 2e-5, n)
    for k, peak in enumerate(peaks):
        for t0, p in [(1.0 + k * spacing_s, peak)] + (
                [(1.0 + k * spacing_s + 0.2, 0.5 * peak)] if double_at == k else []):
            dt = t - t0
            on = (dt >= 0) & (dt < 0.003)
            force[on] += p * np.sin(np.pi * dt[on] / 0.003)
            ring = dt >= 0
            resp[ring] += (response_gain * p * np.exp(-damping * 2 * np.pi * 40 * dt[ring])
                           * np.sin(2 * np.pi * 40 * dt[ring]))
    np.clip(force, -force_range, force_range, out=force)
    np.clip(resp, -response_range, response_range, out=resp)
    return [
        impacts.Channel("H", 1, "ai3", quantity="force", unit="lbf", role="excitation",
                        group="H", range=force_range, values=force),
        impacts.Channel("F-z", 2, "ai2", group="F", axis="z", range=response_range,
                        values=resp),
    ]


def test_clean_hits_are_all_accepted() -> None:
    r = impacts.check(_Sample, _record([900, 1100, 1000, 950]), FS, target=4)
    assert r["accepted"] == 4 and r["verdict"].startswith("ENOUGH")
    assert all(h["used"] and not h["why_not"] for h in r["hits"])


def test_the_frf_gives_the_floors_frequency_and_damping() -> None:
    """A floor of 40 Hz with 5 % damping: found at 40 Hz, and its half-power
    width (4 Hz, sixteen lines) gives the damping."""
    r = impacts.check(_Sample, _record([900, 1100, 1000, 950]), FS, target=4)
    (mode,) = r["responses"][0]["modes"]
    assert mode["f_hz"] == pytest.approx(40.0, abs=0.5)
    assert mode["damping"] == pytest.approx(0.05, rel=0.25) and mode["coherence"] > 0.95
    assert "40.00 Hz" in impacts.text(r) or "Hz (" in impacts.text(r)
    # the curves a page draws stop at fmax and carry one pulse per hit
    r = impacts.check(_Sample, _record([900, 1100, 1000, 950]), FS, target=4, fmax=200)
    c = impacts.curves(r)
    assert c["f_hz"][0] >= 4.0 and c["f_hz"][-1] <= 200.0 and len(c["pulses"]) == 4
    z = c["responses"]["F-z"]
    assert z["unit"] == "g/lbf" and len(z["magnitude"]) == len(c["f_hz"]) == len(z["coherence"])
    assert c["f_hz"][int(np.argmax(z["magnitude"]))] == pytest.approx(40.0, abs=0.5)


def test_a_mode_narrower_than_the_lines_gets_a_bound_not_a_damping() -> None:
    """0.2 % at 40 Hz is 0.16 Hz wide; the lines of a 4 s block are 0.25 Hz
    apart. The width cannot be read: say what the damping is less than."""
    r = impacts.check(_Sample, _record([900, 1100, 1000, 950], damping=0.002,
                                       response_gain=2e-5), FS, target=4)
    mode = min(r["responses"][0]["modes"], key=lambda m: abs(m["f_hz"] - 40.0))
    assert mode["f_hz"] == pytest.approx(40.0, abs=0.5)
    assert mode["damping"] is None and mode["damping_below"] == pytest.approx(0.5 / 80.0, abs=1e-4)
    assert "under 0.6 %" in impacts.text(r)


def test_the_impact_page_checks_a_sample_and_hands_back_its_curves(run) -> None:
    from nidaq_viblog import setup_page
    session, _ = run
    client = TestClient(setup_page.create_app(ctl_port=1, sessions_root=session.parent,
                                              setups_root=session.parent))
    live = client.get("/").text                    # viblog's page: both links, in new tabs
    assert 'href="/impact" target="_blank"' in live and 'href="/setup" target="_blank"' in live
    assert "Referenced impact test" in client.get("/impact").text

    ctx = client.get("/api/impact/context").json()  # no recording: the last session
    assert ctx["ok"] and not ctx["live"] and ctx["session"] == session.name
    assert ctx["forces"] == [{"name": "H", "kind": "hammer", "unit": "lbf",
                              "range": pytest.approx(5102.0, rel=1e-3),
                              "inputs": [{"node": 1, "channel": "ai3"}]}]
    assert {"N-z", "F-z"} <= {r["key"] for r in ctx["responses"]}
    assert [s["id"] for s in ctx["samples"]] == ["s001"]

    d = client.get("/api/impact/result", params={"target": 3, "fmax": 500}).json()
    assert d["ok"] and d["result"]["verdict"].startswith("ENOUGH")
    assert d["result"]["test_name"] == "impact: medium @ S"
    assert d["curves"]["f_hz"][-1] <= 500 and "N-z" in d["curves"]["responses"]
    near = next(r for r in d["result"]["responses"] if r["channel"] == "N-z")
    assert any(abs(m["f_hz"] - 31.5) < 1.0 for m in near["modes"])     # the simulated floor
    assert (session / "impacts" / "s001" / "frf.csv").read_text().startswith("f_hz,")
    assert "_frf" not in d["result"]

    assert not client.get("/api/impact/result", params={"sample": "s099"}).json()["ok"]
    assert not client.get("/api/impact/context", params={"session": "../x"}).json()["ok"]


def test_a_hit_that_clips_the_force_channel_is_left_out() -> None:
    r = impacts.check(_Sample, _record([900, 6000, 1000]), FS, target=3)
    assert [h["used"] for h in r["hits"]] == [True, False, True]
    assert "force clipped" in r["hits"][1]["why_not"]
    assert r["verdict"].startswith("REPEAT OR ADD HITS: 2 accepted of 3")


def test_a_hit_that_puts_a_response_at_its_range_is_left_out() -> None:
    # 1e-4 g per lbf: 6000 lbf would be 0.6 g on a +/-0.5 g sensor
    r = impacts.check(_Sample, _record([900, 6000, 1000], force_range=1e9), FS, target=3)
    assert [h["used"] for h in r["hits"]] == [True, False, True]
    assert "at its range: F-z" in r["hits"][1]["why_not"]


def test_a_double_hit_is_left_out() -> None:
    r = impacts.check(_Sample, _record([900, 1000, 950], double_at=1), FS, target=3)
    assert [h["used"] for h in r["hits"]] == [True, False, True]
    assert "double hit" in r["hits"][1]["why_not"]


def test_when_every_hit_is_bad_nothing_is_reported_as_a_result() -> None:
    r = impacts.check(_Sample, _record([6000, 6000]), FS)
    assert r["accepted"] == 0 and r["responses"] == [] and r["_frf"] is None
    assert r["verdict"].startswith("REPEAT")


def test_no_hit_says_to_check_the_channel() -> None:
    r = impacts.check(_Sample, _record([]), FS)
    assert r["hits"] == [] and r["verdict"].startswith("NO HIT FOUND")


def test_with_a_hammer_and_a_plate_connected_the_one_that_was_hit_is_used() -> None:
    channels = _record([900, 1000, 950])
    idle = impacts.Channel("P", 3, "ai0", quantity="force", unit="lbf", role="excitation",
                           group="P", range=1000.0,
                           values=np.random.default_rng(3).normal(0, 0.5, channels[0].values.size))
    r = impacts.check(_Sample, [*channels, idle], FS, target=3)
    assert r["force"]["name"] == "H" and r["accepted"] == 3
    with pytest.raises(KeyError):
        impacts.check(_Sample, channels, FS, force="nope")


# -- the config of a force channel -------------------------------------------

def _nidaq(tmp_path, channel: str, model: str = "NI-9234") -> NidaqConfig:
    p = tmp_path / "c.yaml"
    p.write_text(textwrap.dedent(f"""
        nidaq:
          rate_hz: 5120
          modules:
            - device: cDAQ1Mod1
              model: {model}
              channels:
                - {channel}
        """), encoding="utf-8")
    return NidaqConfig.from_yaml(p)


class _NoTrigger:
    class trigger:
        enabled = False


def test_a_force_channel_keeps_its_unit_and_range(tmp_path) -> None:
    cfg = _nidaq(tmp_path, "{physical: ai3, quantity: force, unit: N, "
                           "sensor: {sensitivity_mv_per_unit: 0.2}}")
    assert cfg.validate(_NoTrigger) == []
    c = cfg.modules[0].channels[0]
    assert (c.quantity, c.unit, c.role, c.iepe) == ("force", "N", "excitation", True)
    assert c.range == pytest.approx(25000.0)
    plan = channel_plan(cfg)
    assert (plan.quantity, plan.unit, plan.range_g) == (["force"], ["N"], [25000.0])


def test_a_wrong_unit_or_quantity_is_refused(tmp_path) -> None:
    for channel in ("{physical: ai0, quantity: force, unit: g, sensor: {sensitivity_mv_per_unit: 1}}",
                    "{physical: ai0, quantity: pressure, sensor: {sensitivity_mv_per_g: 100}}",
                    "{physical: ai0, role: hammer, sensor: {sensitivity_mv_per_g: 100}}"):
        with pytest.raises(ValueError):
            _nidaq(tmp_path, channel).validate(_NoTrigger)


def test_a_bridge_channel_needs_its_table_and_takes_its_range_from_the_capacity(tmp_path) -> None:
    good = ("{physical: ai0, quantity: force, unit: lbf, iepe: false, group: P, bridge: "
            "{config: full, excitation_v: 10, nominal_ohm: 350, rated_output_mv_per_v: 2.0, "
            "capacity: 1000}}")
    cfg = _nidaq(tmp_path, good, model="NI-9237")
    warnings = cfg.validate(_NoTrigger)
    assert len(warnings) == 1 and "NI-9237 shares the task" in warnings[0]
    c = cfg.modules[0].channels[0]
    assert c.range == 1000.0 and c.iepe is False and c.facts()["bridge"]["capacity"] == 1000
    assert channel_plan(cfg).bridge[0]["rated_output_mv_per_v"] == 2.0
    with pytest.raises(ValueError):          # no capacity
        _nidaq(tmp_path, good.replace(", capacity: 1000", ""), model="NI-9237").validate(_NoTrigger)
    # a plate that reads negative under load, with its empty reading taken off
    plate = good.replace("rated_output_mv_per_v: 2.0", "rated_output_mv_per_v: -2.146, zero_mv_per_v: -0.0511")
    cfg = _nidaq(tmp_path, plate, model="NI-9237")
    cfg.validate(_NoTrigger)
    assert channel_plan(cfg).bridge[0]["rated_output_mv_per_v"] == -2.146
    with pytest.raises(ValueError):          # a rated output of 0 is no calibration
        _nidaq(tmp_path, good.replace("rated_output_mv_per_v: 2.0", "rated_output_mv_per_v: 0"),
               model="NI-9237").validate(_NoTrigger)
    with pytest.raises(ValueError):          # an NI-9237 channel with no bridge table
        _nidaq(tmp_path, "{physical: ai0, sensor: {sensitivity_mv_per_g: 100}}",
               model="NI-9237").validate(_NoTrigger)


def test_the_presets_load() -> None:
    root = Path(__file__).resolve().parents[1]
    _, op = load(root / "source_operating.yaml")
    _, im = load(root / "source_impact.yaml")
    assert op.rate_hz == im.rate_hz == 5120.0
    assert sum(len(m.channels) for m in op.modules) == sum(len(m.channels) for m in im.modules) == 8
    assert [c.quantity for m in im.modules for c in m.channels].count("force") == 1


# -- a person on a force plate (bench, 2026-12-15) ----------------------------

def _plate_record(weight=195.0, peaks=(430.0, 360.0, 365.0, 400.0), *, dc=True):
    """Heel drops on a plate: the person steps on at 3 s and off near the end;
    for each drop the plate unloads for 0.25 s as the heels fall, then takes a
    40 ms pulse. A floor of 12 Hz answers the force less the standing weight."""
    n = int((8.0 + len(peaks) * 6.0 + 6.0) * FS)
    t = np.arange(n) / FS
    dyn = np.zeros(n)
    for k, peak in enumerate(peaks):
        t0 = 8.0 + k * 6.0
        fall = (t >= t0 - 0.25) & (t < t0)
        dyn[fall] -= 0.9 * weight * np.sin(np.pi * (t[fall] - (t0 - 0.25)) / 0.25)
        hit = (t >= t0) & (t < t0 + 0.04)
        dyn[hit] += peak * np.sin(np.pi * (t[hit] - t0) / 0.04)
    on = (t >= 3.0) & (t < t[-1] - 3.0)
    force = np.where(on, weight, 0.0) + dyn + np.random.default_rng(3).normal(0, 0.25, n)
    w, z = 2 * np.pi * 12.0, 0.05
    h = np.exp(-z * w * t[: int(3 * FS)]) * np.sin(w * t[: int(3 * FS)])
    resp = 2e-6 * np.convolve(dyn, h)[:n] + np.random.default_rng(4).normal(0, 2e-5, n)
    return [
        impacts.Channel("P", 3, "ai0", quantity="force", unit="lbf", role="excitation",
                        group="P", range=1000.0, dc=dc, values=force),
        impacts.Channel("N-z", 1, "ai2", group="N", axis="z", range=5.0, values=resp),
    ]


def test_heel_drops_on_a_plate_are_measured_from_the_standing_weight() -> None:
    r = impacts.check(_Sample, _plate_record(), FS, target=4, fmax=100)
    drops = [h for h in r["hits"] if h["used"]]
    assert len(drops) == r["accepted"] == 4, impacts.text(r)
    assert [h["peak"] for h in drops] == pytest.approx([430, 360, 365, 400], rel=0.05)
    assert all(h["standing"] == pytest.approx(195, abs=3) for h in drops)
    # stepping on and off so sharply that it reads as a peak is not a drop
    assert all("stepping on or off" in h["why_not"] for h in r["hits"] if not h["used"])
    assert r["settings"]["baseline_s"] == 2.0 and r["settings"]["force_window_s"] == 0.3
    assert r["verdict"].startswith("ENOUGH") and "standing" in impacts.text(r)
    band = r["responses"][0]["coherent"]
    assert band["from_hz"] <= 8 and band["to_hz"] >= 16      # about the floor's 12 Hz


def test_a_hammer_record_is_read_as_before() -> None:
    r = impacts.check(_Sample, _record([900, 1100, 1000, 950]), FS, target=4)
    assert r["settings"]["baseline_s"] == 0.0 and r["settings"]["force_window_s"] == 0.03
    assert r["settings"]["pretrigger_s"] == 0.05 and r["hits"][0]["standing"] is None
    assert "standing" not in impacts.text(r)
