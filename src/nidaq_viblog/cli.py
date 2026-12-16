"""nidaq-viblog CLI — the same commands as ``viblog``, on a wired NI DAQ chassis.

Commands:
    nidaq-viblog run --config bench.yaml               record/monitor from the chassis
    nidaq-viblog run --config bench.yaml --sim-nidaq   NidaqSource on its simulation backend
    nidaq-viblog run --config bench.yaml --simulate    viblog's own SimSource (wiring proof)
    nidaq-viblog serve                                 live web UI + session browser, and
                                                       the setup form (/setup): the sensor
                                                       table and field notes of each setup
    nidaq-viblog ctl status | set ...                  runtime control of a running session
    nidaq-viblog review [session]                      interactive HTML review
    nidaq-viblog report [session]                      matplotlib/DOCX appendix + CSV tables
    nidaq-viblog summary [session]                     1 s DG11 time history + VC percentiles
    nidaq-viblog samples [session]                     the samples and heel-drop tests taken
    nidaq-viblog heeldrop [session]                    a heel-drop test's report, written again
    nidaq-viblog impacts [session]                     hit check of an impact sample (hammer,
                                                       force plate): accepted hits, coherence
    nidaq-viblog session-report [session]              session_report.html: what the session
                                                       holds, sensor by sensor and sample by
                                                       sample, with time histories and spectra
    nidaq-viblog export [session] [--sample s003]      samples as files that stand on their
                                                       own: named columns with units, and a
                                                       text file saying what each is
    nidaq-viblog check-setup [setups/x.yaml ...]       check setup files without the chassis:
                                                       the channel table, errors, warnings
    nidaq-viblog init-config bench.yaml                write a commented config template
    nidaq-viblog devices                               enumerate NI-DAQmx devices

Only ``run`` (the acquisition source), ``init-config`` (the wired sensor table)
and ``devices`` are NI-specific. ``ctl``, ``review``, ``report``, ``summary``,
``samples`` and ``heeldrop`` work on the session directory and are viblog's own
commands, passed through unchanged — so the reports and runtime control are
identical to the wireless kit's. ``serve`` is viblog's service with one page
more: the setup form, which writes the files ``run --config`` takes. Two samples of a session
side by side (a floor before and after a change) is viblog's module, run as
``python -m viblog.compare_samples <session> s003 s004``.
"""

from __future__ import annotations

import argparse
import logging
import shutil
import sys
from pathlib import Path

from nidaq_viblog import __version__

log = logging.getLogger(__name__)

# Source-agnostic commands delegated verbatim to viblog's CLI.
SHARED_COMMANDS = {
    "ctl": "talk to a running session (runtime control API)",
    "review": "build an interactive HTML review of a session",
    "report": "generate matplotlib/DOCX report + CSV tables",
    "heeldrop": "write the report of a session's heel-drop test again",
    "samples": "list the samples of a session, or of every session",
    "summary": "report from the 1 s summary: DG11 time history + VC percentile "
               "spectra (DOCX/PNG/CSV)",
}


def _cmd_run(args: argparse.Namespace) -> int:
    from viblog.runner import Runner
    from viblog.session import Session

    from nidaq_viblog.config import load

    if not Path(args.config).exists():
        print(f"error: config file not found: {args.config}\n"
              f"Create one with:  nidaq-viblog init-config {args.config}", file=sys.stderr)
        return 2

    try:
        session_cfg, nidaq_cfg = load(args.config)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    simulate = bool(args.simulate or args.sim_nidaq)
    if args.simulate:
        # Dependency-wiring proof: viblog's own SimSource driven through this CLI.
        from viblog.acquisition.sim import SimNodeSpec, SimSource, specs_from_config
        specs = specs_from_config(session_cfg.sim_nodes)     # as `viblog run --simulate`
        if not specs:
            specs = [SimNodeSpec(address=nidaq_cfg.modules[0].index,
                                 sample_rate_hz=nidaq_cfg.rate_hz,
                                 n_channels=len(nidaq_cfg.modules[0].channels))]
        source = SimSource(specs)
    elif args.sim_nidaq:
        # Exercise THIS project's NidaqSource end-to-end without a chassis.
        from nidaq_viblog.nidaq_source import NidaqSource
        source = NidaqSource.with_sim(nidaq_cfg, sim_nodes=session_cfg.sim_nodes)
    else:
        from nidaq_viblog.nidaq_source import NidaqSource
        source = NidaqSource.with_nidaqmx(nidaq_cfg)

    session = Session(session_cfg)
    print(f"Session: {session.dir}")
    try:
        # the configuration as it was at the start, field notes and all, kept
        # with the data (the setup form compares against the session's facts)
        shutil.copyfile(args.config, session.dir / "setup.yaml")
    except OSError as e:
        log.warning("could not copy %s into the session folder: %s", args.config, e)
    runner = Runner(session_cfg, source, session, simulate=simulate)
    summary = runner.run(duration_s=args.duration)
    print("Summary:")
    for addr, s in summary.get("nodes", {}).items():
        print(f"  module {addr}: {s['sweeps']} sweeps, {s['rows_written']} rows written, "
              f"{s['missing_sweeps']} missing ({s['gap_events']} gap events), "
              f"{s['late_or_dup']} late/dup")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    from nidaq_viblog.setup_page import serve
    print(f"viblog service: http://127.0.0.1:{args.port}  "
          f"(ctl port {args.ctl_port}, sessions {args.root})\n"
          f"setup form:     http://127.0.0.1:{args.port}/setup  "
          f"(setups in {Path(args.setups) / 'setups'})\n"
          f"impact test:    http://127.0.0.1:{args.port}/impact")
    serve(port=args.port, ctl_port=args.ctl_port, sessions_root=args.root,
          setups_root=args.setups)
    return 0


def _cmd_init_config(args: argparse.Namespace) -> int:
    from nidaq_viblog.config import TEMPLATE
    path = Path(args.path)
    if path.exists() and not args.force:
        print(f"error: {path} exists (use --force to overwrite)", file=sys.stderr)
        return 2
    path.write_text(TEMPLATE, encoding="utf-8")
    print(f"Wrote {path}")
    return 0


def _cmd_devices(args: argparse.Namespace) -> int:
    try:
        import nidaqmx.system
    except Exception as e:  # noqa: BLE001
        print(f"error: could not import nidaqmx ({e}).\n"
              f"Install the NI-DAQmx driver/runtime:  python -m nidaqmx installdriver",
              file=sys.stderr)
        return 2
    try:
        system = nidaqmx.system.System.local()
        devices = list(system.devices)
    except Exception as e:  # noqa: BLE001
        print(f"error: NI-DAQmx driver present but device enumeration failed ({e}).\n"
              f"Is the runtime installed and a chassis connected?", file=sys.stderr)
        return 2
    if not devices:
        print("No NI-DAQmx devices found. Check the chassis connection and NI MAX.")
        return 1
    print(f"NI-DAQmx driver {system.driver_version}. Devices:")
    for d in devices:
        try:
            ai = [c.name for c in d.ai_physical_chans]
        except Exception:  # noqa: BLE001
            ai = []
        print(f"  {d.name:12s} {d.product_type:18s} sn={d.dev_serial_num}  "
              f"ai_channels={len(ai)}")
    return 0


def _delegate(argv: list[str]) -> int:
    """Run a source-agnostic command through viblog's own CLI."""
    from viblog.cli import main as viblog_main
    return viblog_main(argv)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in SHARED_COMMANDS:
        return _delegate(argv)
    if argv and argv[0] == "impacts":
        from nidaq_viblog.impacts import main as impacts_main
        return impacts_main(argv[1:])
    if argv and argv[0] == "session-report":
        from nidaq_viblog.htmlreport import main as report_main
        return report_main(argv[1:])
    if argv and argv[0] == "export":
        from nidaq_viblog.export import main as export_main
        return export_main(argv[1:])
    if argv and argv[0] == "check-setup":
        from nidaq_viblog.setups import main as setups_main
        return setups_main(argv[1:])

    parser = argparse.ArgumentParser(prog="nidaq-viblog", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"nidaq-viblog {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="record/monitor a session from the NI chassis")
    p_run.add_argument("--config", required=True, help="session YAML (see: nidaq-viblog init-config)")
    g = p_run.add_mutually_exclusive_group()
    g.add_argument("--simulate", action="store_true",
                   help="use viblog's SimSource (dependency-wiring proof, no hardware)")
    g.add_argument("--sim-nidaq", action="store_true", dest="sim_nidaq",
                   help="use NidaqSource with the simulation backend (no hardware)")
    p_run.add_argument("--duration", type=float, default=None,
                       help="seconds (default: until Ctrl+C)")
    p_run.set_defaults(func=_cmd_run)

    p_srv = sub.add_parser("serve", help="start the local web service: live page, "
                                         "sessions, and the setup form at /setup")
    p_srv.add_argument("--port", type=int, default=8080, help="HTTP port (default 8080)")
    p_srv.add_argument("--ctl-port", type=int, default=47555, dest="ctl_port",
                       help="acquisition control port (default 47555)")
    p_srv.add_argument("--root", default="sessions", help="sessions directory")
    p_srv.add_argument("--setups", default=".",
                       help="the job's folder: setups are kept in <folder>/setups, and "
                            "the run configurations in the folder itself are offered as "
                            "presets (default: the current folder)")
    p_srv.set_defaults(func=_cmd_serve)

    # Listed for --help; actually dispatched by _delegate() above.
    for name, help_text in SHARED_COMMANDS.items():
        sub.add_parser(name, help=f"{help_text} (see: nidaq-viblog {name} --help)")

    sub.add_parser("impacts", help="hit check of an impact sample: accepted hits, "
                                   "coherent band, enough or repeat "
                                   "(see: nidaq-viblog impacts --help)")

    sub.add_parser("session-report", help="write session_report.html: what a session holds "
                                          "(see: nidaq-viblog session-report --help)")
    sub.add_parser("export", help="write samples as files that stand on their own: named "
                                  "columns with units, and what each column is "
                                  "(see: nidaq-viblog export --help)")
    sub.add_parser("check-setup", help="check setup files without the chassis: channel "
                                       "table, errors, warnings "
                                       "(see: nidaq-viblog check-setup --help)")

    p_init = sub.add_parser("init-config", help="write a config template")
    p_init.add_argument("path")
    p_init.add_argument("--force", action="store_true")
    p_init.set_defaults(func=_cmd_init_config)

    p_dev = sub.add_parser("devices", help="enumerate NI-DAQmx devices (needs the driver)")
    p_dev.set_defaults(func=_cmd_devices)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
