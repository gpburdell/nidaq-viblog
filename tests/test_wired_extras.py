"""What the wired kit adds for the features it shares with viblog: a rehearsal
signal through this project's source, clipping at a sensor's range, the sensor
facts of the YAML table, and a template that keeps up with viblog's."""

import textwrap

import numpy as np
import pytest
import yaml
from viblog.acquisition.sim import SimNodeSpec, SimSource
from viblog.config import TEMPLATE as VIBLOG_TEMPLATE
from viblog.config import SimNodeConfig

from nidaq_viblog import cli
from nidaq_viblog.backends import SimBackend, _spec_signal
from nidaq_viblog.config import TEMPLATE, load
from nidaq_viblog.nidaq_source import NidaqSource, channel_plan

from helpers import FakeClock, make_config


# -- rehearsal without hardware ------------------------------------------------

def test_the_simulated_chassis_gives_what_viblogs_simulator_gives():
    """Sample by sample, noise apart: tones, a burst, an offset, a floor hit
    at set times and at regular ones."""
    spec = SimNodeSpec(address=1, sample_rate_hz=512.0, n_channels=2, noise_g=0.0,
                       tones=[(12.5, 0.001)], bursts=[(0.5, 0.7, 30.0, 0.05)],
                       offset_g=[0.0, 0.25], modes=[(6.4, 0.03, 0.03), (9.1, -0.02, 0.02)],
                       impact_times=[0.3], impact_every_s=1.0)
    sim = SimSource([spec])
    idx = np.arange(0, 3 * 512)
    for ch in (0, 1):
        ours = _spec_signal(spec, ch, idx / 512.0)
        theirs = np.array([sim._value(spec, int(i), ch) for i in idx])
        assert np.allclose(ours, theirs, atol=1e-12)


def test_a_floor_that_rings_through_the_wired_source():
    cfg = make_config(rate_hz=2048.0, modules=[("cDAQ1Mod1", ["ai0", "ai1"]),
                                               ("cDAQ1Mod2", ["ai0"])], bias_check=False)
    nodes = [SimNodeConfig(address=1, tones=[(12.5, 0.0)], modes=[(8.0, 0.05, 0.02)],
                           impact_times=[0.25])]
    clock = FakeClock(0.0)
    src = NidaqSource.with_sim(cfg, sim_nodes=nodes, time_fn=clock, noise_g=0.0)
    for s in src.backend.sims[:2]:
        s[0].noise_g = 0.0
    src.start()
    clock.t = 1.0
    sweeps, _ = src.get_sweeps()
    one = np.array([s.values for s in sweeps if s.node == 1])
    two = np.array([s.values for s in sweeps if s.node == 2])
    quiet, ringing = one[:int(0.25 * 2048) - 1], one[int(0.25 * 2048):]
    assert np.abs(quiet).max() < 1e-9 and 0.04 < np.abs(ringing).max() <= 0.05
    assert np.allclose(one[:, 0], one[:, 1])              # the same floor under both sensors
    # module 2 has no node of its own in simulate: the backend's two tones
    assert 0.0005 < np.abs(two).max() < 0.002


def test_simulate_runs_viblogs_simulator_with_everything_the_config_says(tmp_path, monkeypatch):
    seen = {}

    class Runner:
        def __init__(self, config, source, session, simulate):
            seen["specs"] = source.specs

        def run(self, duration_s=None):
            return {"nodes": {}}

    monkeypatch.setattr("viblog.runner.Runner", Runner)
    path = tmp_path / "f.yaml"
    path.write_text(open("floor_human.yaml", encoding="utf-8").read().replace(
        "output_dir: sessions", f"output_dir: {tmp_path.as_posix()}"), encoding="utf-8")
    assert cli.main(["run", "--config", str(path), "--simulate", "--duration", "0.1"]) == 0
    (spec,) = seen["specs"]
    assert spec.channel_names == ["ai0", "ai1", "ai2"] and spec.impact_every_s == 20.0
    assert [m[0] for m in spec.modes] == [6.4, 9.1, 14.7]


# -- clipping ------------------------------------------------------------------

def test_a_channel_at_its_range_is_said_on_the_health_card(caplog):
    cfg = make_config(rate_hz=1000.0, modules=[("cDAQ1Mod1", ["ai0", "ai1"])], bias_check=False)
    cfg.modules[0].channels[1].sensor.sensitivity_mv_per_g = 1000.0     # +/-5 g: never reached
    clock = FakeClock(0.0)
    backend = SimBackend(channel_plan(cfg), cfg.rate_hz, tones=[(10.0, 0.8)], noise_g=0.0,
                         time_fn=clock)
    src = NidaqSource(cfg, backend)
    src.start()
    assert src.health_notes() == {1: {"wired": True, "notes": [
        {"text": "buffer overflows 0", "bad": False}]}}
    clock.t = 0.5
    with caplog.at_level("WARNING"):
        sweeps, _ = src.get_sweeps()
    values = np.array([s.values for s in sweeps])
    # the 10 V/g sensor reads no more than its +/-0.5 g; the 1 V/g one reads the 0.8 g
    assert np.abs(values[:, 0]).max() == pytest.approx(0.5) and np.abs(values[:, 1]).max() > 0.75
    notes = src.health_notes()[1]["notes"]
    assert len(notes) == 2 and notes[1]["bad"]
    assert notes[1]["text"].startswith("ai0 clipped: reached its ±0.5 g range (")
    assert "CLIPPED" in caplog.text and caplog.text.count("CLIPPED") == 1
    clock.t = 1.0
    with caplog.at_level("WARNING"):
        src.get_sweeps()
    assert caplog.text.count("CLIPPED") == 1               # said once, counted on


# -- the sensor table ------------------------------------------------------------

def _write(tmp_path, body):
    path = tmp_path / "c.yaml"
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return path


ONE = """
    site: t
    nidaq:
      rate_hz: 2048
      modules:
        - device: cDAQ1Mod1
          channels:
            - {{physical: ai0, sensor: {{model: M, sn: "7", sensitivity_mv_per_g: 1000}}{more}}}
            - {{physical: ai1, sensor: {{model: M, sn: "8", sensitivity_mv_per_g: 1000}}}}
    {rest}
"""


def test_axis_and_location_of_a_channel(tmp_path):
    _, nidaq = load(_write(tmp_path, ONE.format(more=', axis: Z, location: "bay 3"', rest="")))
    first = nidaq.modules[0].channels[0]
    assert (first.axis, first.location) == ("z", "bay 3")
    src = NidaqSource.with_sim(nidaq)
    said = src.start()[0].snapshot["sensors"]
    assert said["ai0"]["axis"] == "z" and said["ai0"]["location"] == "bay 3"
    assert "axis" not in said["ai1"] and said["ai1"]["sn"] == "8"
    with pytest.raises(ValueError, match="axis must be x, y or z"):
        load(_write(tmp_path, ONE.format(more=", axis: up", rest="")))


def test_a_sensors_table_names_the_channels_as_in_viblog(tmp_path):
    rest = "sensors:\n      - {label: A, node: 1, channels: {ai0: z}}\n" \
           "      - {label: B, node: 1, channels: {ai1: z}}"
    session, _ = load(_write(tmp_path, ONE.format(more="", rest=rest)))
    assert session.nodes[0].groups == {"ai0": "A", "ai1": "B"}


# -- the template keeps up with viblog's ------------------------------------------

SHARED = ("mode", "project", "output_dir", "raw", "processing", "trigger", "ring_seconds",
          "control", "poll_ms", "health_interval_s")


def test_the_shared_sections_of_the_template_are_viblogs():
    """Everything but the accelerometer table is viblog's, so the template says
    the same there. When viblog's template gains a setting, this fails until
    the template here has it too."""
    ours, theirs = yaml.safe_load(TEMPLATE), yaml.safe_load(VIBLOG_TEMPLATE)
    for key in SHARED:
        assert ours[key] == theirs[key], key
    assert "# time_zone: America/Denver" in TEMPLATE and "# time_zone: America/Denver" in VIBLOG_TEMPLATE
    # what a simulated node may be given, comments included (the wireless-only battery apart)
    for word in ("tones:", "gaps:", "bursts:", "modes:", "impact_every_s:"):
        assert word in TEMPLATE.split("simulate:")[1], word
    assert set(ours) - set(theirs) == {"source", "nidaq"}
    assert set(theirs) - set(ours) == {"gateway", "nodes"}


def test_the_floor_preset_is_three_vertical_sensors_for_a_comfort_project():
    session, nidaq = load("floor_human.yaml")
    assert session.project_type == "human" and session.mode == "record"
    assert session.nodes[0].groups == {"ai0": "A", "ai1": "B", "ai2": "C"}
    assert [c.axis for c in nidaq.modules[0].channels] == ["z", "z", "z"]
    assert session.processing.espa.enabled and session.processing.bands == "base 10"
    assert session.sim_nodes[0].modes and session.sim_nodes[0].channel_names == ["ai0", "ai1", "ai2"]
