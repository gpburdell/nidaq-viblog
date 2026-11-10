"""End-to-end: NidaqSource driven by the real viblog Runner (no hardware).

This is the WORKPLAN phase-0 "simulated end-to-end proof" as an automated test:
the NI source, viblog's runner, ledger, sinks and Parquet output all exercised
together. Uses the simulation backend and a short real-time run.
"""

from pathlib import Path

from viblog.runner import Runner
from viblog.session import Session

from nidaq_viblog.config import load
from nidaq_viblog.nidaq_source import NidaqSource


def test_record_session_writes_clean_dataset(tmp_path):
    session_cfg, nidaq_cfg = load("bench.yaml")
    session_cfg.output_dir = str(tmp_path)

    nidaq_cfg.settle_s = 0.0            # short runs: keep every sample
    source = NidaqSource.with_sim(nidaq_cfg)
    session = Session(session_cfg)
    runner = Runner(session_cfg, source, session, simulate=True)
    summary = runner.run(duration_s=0.6)

    node = summary["nodes"]["1"]
    assert node["sweeps"] > 0
    assert node["missing_sweeps"] == 0
    assert node["gap_events"] == 0
    assert node["rows_written"] == node["sweeps"]

    # raw Parquet + session.json landed on disk
    sess_dir = Path(session.dir)
    assert (sess_dir / "session.json").exists()
    assert list(sess_dir.glob("raw/**/*.parquet"))


def test_monitor_mode_runs_with_trigger(tmp_path):
    session_cfg, nidaq_cfg = load("bench.yaml")
    session_cfg.output_dir = str(tmp_path)
    session_cfg.mode = "monitor"
    session_cfg.validate()          # forces processing on, trigger default for monitor
    session_cfg.trigger.enabled = True
    session_cfg.trigger.threshold_g = 0.01

    nidaq_cfg.settle_s = 0.0            # short runs: keep every sample
    source = NidaqSource.with_sim(nidaq_cfg)
    session = Session(session_cfg)
    runner = Runner(session_cfg, source, session, simulate=True)
    summary = runner.run(duration_s=0.6)
    assert summary["nodes"]["1"]["missing_sweeps"] == 0


def test_two_triaxials_reach_live_groups_and_session_json(tmp_path):
    """Grouping flows config -> LiveStore -> session.json (sim, two modules)."""
    import json
    import textwrap

    from test_config import TWO_TRIAXIALS
    cfg_path = tmp_path / "two.yaml"
    cfg_path.write_text(textwrap.dedent(TWO_TRIAXIALS), encoding="utf-8")
    session_cfg, nidaq_cfg = load(cfg_path)
    session_cfg.output_dir = str(tmp_path)
    session_cfg.control_port = 0
    nidaq_cfg.settle_s = 0.0
    session = Session(session_cfg)
    runner = Runner(session_cfg, NidaqSource.with_sim(nidaq_cfg), session, simulate=True)
    summary = runner.run(duration_s=0.6)
    assert summary["nodes"]["1"]["missing_sweeps"] == 0
    assert summary["nodes"]["2"]["missing_sweeps"] == 0
    assert runner.live.groups() == {"A": [[1, "ai0"], [1, "ai1"], [1, "ai2"]],
                                    "B": [[1, "ai3"], [2, "ai0"], [2, "ai1"]]}
    doc = json.loads((Path(session.dir) / "session.json").read_text(encoding="utf-8"))
    assert doc["groups"] == {"1": {"ai0": "A", "ai1": "A", "ai2": "A", "ai3": "B"},
                             "2": {"ai0": "B", "ai1": "B"}}
