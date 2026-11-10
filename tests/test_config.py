"""Config loading + validation (native rate, range-vs-threshold, sensor sanity)."""

import textwrap

import pytest
from viblog.config import SessionConfig

from nidaq_viblog.config import NidaqConfig, load

BENCH = "bench.yaml"


def _write(tmp_path, body: str) -> str:
    p = tmp_path / "s.yaml"
    p.write_text(textwrap.dedent(body), encoding="utf-8")
    return str(p)


def test_bench_yaml_loads_both_halves():
    session, nidaq = load(BENCH)
    assert isinstance(session, SessionConfig)
    assert isinstance(nidaq, NidaqConfig)
    assert nidaq.rate_hz == 2048
    # module table grafted onto the viblog config as synthesized nodes (orientation)
    assert session.nodes[0].address == nidaq.modules[0].index
    assert session.nodes[0].orientation == {"ai0": "x", "ai1": "y", "ai2": "z"}


SEISMIC_393B05 = """
    site: t
    nidaq:
      rate_hz: 2560
      modules:
        - device: cDAQ1Mod1
          channels:
            - {physical: ai0, sensor: {model: PCB 393B05, sensitivity_mv_per_g: 10000}}
"""


def test_sensor_range_computed_from_sensitivity(tmp_path):
    _, nidaq = load(_write(tmp_path, SEISMIC_393B05))
    ch = nidaq.modules[0].channels[0]
    assert ch.sensor.range_g == pytest.approx(0.5)  # 5000 mV / 10000 mV/g


def test_bench_triaxial_range():
    _, nidaq = load(BENCH)
    ranges = [c.sensor.range_g for c in nidaq.modules[0].channels]
    assert ranges == pytest.approx([5000 / 1022.5281, 5000 / 939.7713, 5000 / 1083.3009])


def test_off_ladder_rate_is_rejected(tmp_path):
    cfg = _write(tmp_path, """
        site: t
        nidaq:
          rate_hz: 2000
          modules:
            - device: cDAQ1Mod1
              channels:
                - {physical: ai0, sensor: {sensitivity_mv_per_g: 100}}
    """)
    with pytest.raises(ValueError, match="not a native NI-9234 rate"):
        load(cfg)


def test_iepe_channel_needs_sensitivity(tmp_path):
    cfg = _write(tmp_path, """
        site: t
        nidaq:
          rate_hz: 2560
          modules:
            - device: cDAQ1Mod1
              channels:
                - {physical: ai0, iepe: true}
    """)
    with pytest.raises(ValueError, match="sensitivity"):
        load(cfg)


def test_threshold_near_range_warns(tmp_path):
    # 10 V/g sensor → ±0.5 g; a 0.45 g trigger threshold is within 80% of range.
    session = SessionConfig()
    session.trigger.enabled = True
    session.trigger.threshold_g = 0.45
    _, nidaq = load(_write(tmp_path, SEISMIC_393B05))
    warnings = nidaq.validate(session)
    assert any("range" in w for w in warnings), warnings


def test_module_indices_must_be_unique(tmp_path):
    cfg = _write(tmp_path, """
        site: t
        nidaq:
          rate_hz: 2560
          modules:
            - device: cDAQ1Mod1
              index: 5
              channels: [{physical: ai0, sensor: {sensitivity_mv_per_g: 100}}]
            - device: cDAQ1Mod2
              index: 5
              channels: [{physical: ai0, sensor: {sensitivity_mv_per_g: 100}}]
    """)
    with pytest.raises(ValueError, match="unique"):
        load(cfg)


TWO_TRIAXIALS = """
    site: t
    nidaq:
      rate_hz: 2048
      modules:
        - device: cDAQ1Mod1
          channels:
            - {physical: ai0, group: A, orientation: x, sensor: {sensitivity_mv_per_g: 1000}}
            - {physical: ai1, group: A, orientation: y, sensor: {sensitivity_mv_per_g: 1000}}
            - {physical: ai2, group: A, orientation: z, sensor: {sensitivity_mv_per_g: 1000}}
            - {physical: ai3, group: B, orientation: x, sensor: {sensitivity_mv_per_g: 1000}}
        - device: cDAQ1Mod2
          channels:
            - {physical: ai0, group: B, orientation: y, sensor: {sensitivity_mv_per_g: 1000}}
            - {physical: ai1, group: B, orientation: z, sensor: {sensitivity_mv_per_g: 1000}}
"""


def test_two_triaxials_grouped_across_modules(tmp_path):
    session, nidaq = load(_write(tmp_path, TWO_TRIAXIALS))
    assert [n.groups for n in session.nodes] == [
        {"ai0": "A", "ai1": "A", "ai2": "A", "ai3": "B"}, {"ai0": "B", "ai1": "B"}]


def test_partial_grouping_is_rejected(tmp_path):
    body = TWO_TRIAXIALS.replace("{physical: ai1, group: B,", "{physical: ai1,")
    with pytest.raises(ValueError, match="some channels have a 'group'"):
        load(_write(tmp_path, body))


def test_presets_stay_ungrouped():
    for p in ("bench.yaml", "monitor.yaml"):
        session, _ = load(p)
        assert all(not n.groups for n in session.nodes)   # single triaxial: no selector
