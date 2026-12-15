"""Feature parity with viblog: same commands, same config sections, same outputs.

The only intended difference between nidaq-viblog and viblog is accelerometer
configuration (the ``nidaq:`` sensor table instead of ``gateway:``/``nodes:``).
"""

from pathlib import Path

import pytest
from viblog.runner import Runner
from viblog.session import Session

from nidaq_viblog import cli
from nidaq_viblog.config import load
from nidaq_viblog.nidaq_source import NidaqSource


@pytest.mark.parametrize("command", sorted(cli.SHARED_COMMANDS))
def test_shared_commands_delegate_to_viblog(monkeypatch, command):
    seen = {}
    monkeypatch.setattr(cli, "_delegate", lambda argv: seen.setdefault("argv", argv) and 0)
    cli.main([command, "--root", "x"])
    assert seen["argv"] == [command, "--root", "x"]


def test_shared_commands_match_viblog_cli():
    """Every viblog command is passed through, except the ones that only make
    sense for the wireless kit: run and init-config (its own here), and compare
    (a session against a SensorConnect export) and battery (the nodes' batteries).
    serve is viblog's service with the setup form added (test_setups.py)."""
    import argparse

    from viblog import cli as vcli

    captured = {}
    real = argparse.ArgumentParser.parse_args

    def grab(self, *a, **k):
        for act in self._actions:
            if isinstance(act, argparse._SubParsersAction):
                captured["cmds"] = set(act.choices)
        raise SystemExit(0)

    argparse.ArgumentParser.parse_args = grab
    try:
        with pytest.raises(SystemExit):
            vcli.main(["--help"])
    finally:
        argparse.ArgumentParser.parse_args = real
    assert captured["cmds"] - {"run", "init-config", "compare", "battery", "serve"} == set(cli.SHARED_COMMANDS)


def test_init_config_template_loads(tmp_path):
    path = tmp_path / "t.yaml"
    assert cli.main(["init-config", str(path)]) == 0
    session_cfg, nidaq_cfg = load(path)
    assert session_cfg.profile == "ch34-footfall"
    assert session_cfg.processing.modalities == ("accel", "vel")
    assert nidaq_cfg.modules[0].channels[0].sensor.sensitivity_mv_per_g == 10000
    assert [n.address for n in session_cfg.nodes] == [1]


def test_monitor_preset_loads():
    session_cfg, nidaq_cfg = load("monitor.yaml")
    assert session_cfg.mode == "monitor"
    assert session_cfg.trigger.enabled
    assert session_cfg.processing.enabled
    assert nidaq_cfg.modules[0].channel_names() == ("ai0", "ai1", "ai2")


def test_review_and_summary_build_from_nidaq_session(tmp_path):
    from viblog.report import build_summary_report
    from viblog.review import build_review

    session_cfg, nidaq_cfg = load("bench.yaml")
    session_cfg.output_dir = str(tmp_path)
    session = Session(session_cfg)
    nidaq_cfg.settle_s = 0.0
    Runner(session_cfg, NidaqSource.with_sim(nidaq_cfg), session,
           simulate=True).run(duration_s=4.0)

    sess_dir = Path(session.dir)
    assert list(sess_dir.glob("summary_1s/*.parquet"))
    review = build_review(sess_dir, modalities=("accel", "vel"))
    assert Path(review).exists()
    summary = build_summary_report(sess_dir)
    assert Path(summary).exists()
