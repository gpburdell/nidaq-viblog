"""A sample of a session as one file that stands on its own.

The raw data of a session is kept the way the recorder writes it: a folder per
module, 10 s pieces, columns named after the inputs (``ai0``), no units, and a
sample only as a start and a stop time in ``session.json``. That is right for
recording and awkward to hand to anyone. This writes, per sample:

* ``<session>_<sample>.csv`` (or ``.parquet``, ``.mat``): one row per instant,
  a time column in seconds from the start of the sample, then every channel of
  every module under the sensor's name with its unit, ``N-Z (g)``, ``H (lbf)``.
  The force and the responses are in one file, as an FRF needs them.
* ``<session>_<sample>.txt``: what the sample is (test name, clock time, rate)
  and what each column is (sensor, model, serial number, sensitivity, range,
  input, position), with the field notes of the setup.

Nothing is changed in the session. Values are as recorded: g and the force
unit, the sensitivity already applied by the driver. Nothing is filtered,
zeroed or resampled, so a plate channel still carries the weight standing on
it.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from nidaq_viblog import impacts

FORMATS = ("csv", "parquet", "mat")
TIME_COLUMN = "Time (s)"


@dataclass
class Column:
    name: str                   # "N-Z"
    unit: str                   # "g"
    node: int
    physical: str               # "ai2"
    facts: dict = field(default_factory=dict, repr=False)
    values: np.ndarray = field(default_factory=lambda: np.empty(0), repr=False)

    @property
    def header(self) -> str:
        return f"{self.name} ({self.unit})"


@dataclass
class SampleTable:
    session: Path
    sample: object              # vibcore's Sample: id, test_name, location, note, times
    fs: float
    t_ns: np.ndarray            # UTC time of every row
    time: np.ndarray            # seconds from the first row, on the sample grid
    columns: list[Column]
    missing: int                # instants inside the sample that no row has

    @property
    def stem(self) -> str:
        return f"{self.session.name}_{self.sample.id}"


def _doc(session: Path) -> dict:
    return json.loads((session / "session.json").read_text(encoding="utf-8"))


def closed_samples(session: str | Path) -> list:
    """The samples of a session that have a start and a stop."""
    from vibcore.io.session import read_session_info
    return [s for s in read_session_info(Path(session)).samples
            if s.t_start_ns is not None and s.t_stop_ns is not None]


def columns_of(session: str | Path) -> tuple[list[Column], float]:
    """The channels of a session under the names the files use, with what the
    session says of each, and the sample rate. No data."""
    session = Path(session)
    channels, rates = impacts.session_channels(session)
    if len(set(rates.values())) != 1:
        raise ValueError(f"the modules of {session.name} run at different rates: {rates}")
    facts = {int(n["address"]): (n.get("snapshot") or {}) for n in _doc(session).get("nodes", [])}
    columns: list[Column] = []
    used: set[str] = set()
    for c in channels:
        if c.group and c.axis:
            name = f"{c.group}-{c.axis.upper()}"
        else:
            name = c.key.replace("/", "-")
        if name in used:
            name = f"{name}-m{c.node}-{c.name}"
        used.add(name)
        snap = facts.get(c.node, {})
        columns.append(Column(
            name=name, unit=c.unit, node=c.node, physical=c.name,
            facts={**((snap.get("sensors") or {}).get(c.name) or {}),
                   "device": snap.get("device", "")}))
    return columns, next(iter(rates.values()))


class RawIndex:
    """Which raw piece of a module holds which times, so that a sample is read
    from the pieces it lies in and not from all of them (a session of a day
    has hundreds)."""

    def __init__(self, session: str | Path) -> None:
        self.session = Path(session)
        self._spans: dict[int, list[tuple[Path, int, int]]] = {}

    def _pieces(self, node: int) -> list[tuple[Path, int, int]]:
        if node not in self._spans:
            import polars as pl
            spans = []
            for seg in sorted((self.session / "raw" / f"node_{node}").glob("seg_*.parquet")):
                try:
                    t = pl.read_parquet(seg, columns=["t_ns"])["t_ns"]
                except Exception:  # noqa: BLE001 - the piece the recorder has open
                    continue
                if len(t):
                    spans.append((seg, int(t.min()), int(t.max())))
            self._spans[node] = spans
        return self._spans[node]

    def rows(self, node: int, names: list[str], t0: int, t1: int):
        """(t_ns, {channel: values}) of a node between two times."""
        import polars as pl
        frames = []
        for seg, first, last in self._pieces(node):
            if last < t0 or first > t1:
                continue
            df = pl.read_parquet(seg, columns=["t_ns", *names]).filter(
                (pl.col("t_ns") >= t0) & (pl.col("t_ns") <= t1))
            if df.height:
                frames.append(df)
        if not frames:
            return np.empty(0, dtype=np.int64), {n: np.empty(0, dtype=np.float32) for n in names}
        df = pl.concat(frames).unique(subset="t_ns").sort("t_ns")
        return (df["t_ns"].to_numpy().astype(np.int64),
                {n: df[n].to_numpy().astype(np.float32) for n in names})


def read_table(session: str | Path, sample_id: str, index: RawIndex | None = None) -> SampleTable:
    """One sample with every channel on the rows all modules have. Give the
    same *index* when reading several samples of a session."""
    session = Path(session)
    samples = {s.id: s for s in closed_samples(session)}
    if sample_id not in samples:
        raise KeyError(f"no finished sample {sample_id} in {session.name}; it has "
                       f"{', '.join(samples) or 'none'}")
    sample = samples[sample_id]
    columns, fs = columns_of(session)
    index = index or RawIndex(session)

    rows, common = {}, None
    for node in sorted({c.node for c in columns}):
        names = [c.physical for c in columns if c.node == node]
        rows[node] = index.rows(node, names, sample.t_start_ns, sample.t_stop_ns)
        t = rows[node][0]
        common = t if common is None else np.intersect1d(common, t, assume_unique=True)
    if common is None or common.size < 2:
        raise ValueError(f"sample {sample_id} has no raw data that can be read "
                         "(if it has just been stopped, wait 10 s and try again)")

    # the rows on the sample grid: a lost stretch shows as a jump in time
    step = np.rint((common - common[0]) * fs / 1e9).astype(np.int64)
    for c in columns:
        t, values = rows[c.node]
        c.values = values[c.physical][np.isin(t, common, assume_unique=True)]
    return SampleTable(session=session, sample=sample, fs=fs, t_ns=common, time=step / fs,
                       columns=columns, missing=int(step[-1] + 1 - step.size))


# --------------------------------------------------------------------------- #
# The description
# --------------------------------------------------------------------------- #
def _sensitivity(f: dict) -> str:
    b = f.get("bridge")
    if b:
        return (f"bridge {b.get('rated_output_mv_per_v')} mV/V at "
                f"{b.get('capacity')} {f.get('unit', '')}, {b.get('excitation_v')} V")
    s = f.get("sensitivity_mv_per_unit", f.get("sensitivity_mv_per_g"))
    return f"{s:g} mV/{f.get('unit', 'g')}" if s else ""


COLUMN_HEAD = ("column", "measures", "sensor", "axis", "model", "serial", "sensitivity",
               "full scale", "input", "position")


def column_rows(columns: list[Column]) -> list[tuple[str, ...]]:
    """What each column is, in the order of COLUMN_HEAD."""
    body = []
    for c in columns:
        f = c.facts
        rng = f.get("range", f.get("range_g"))
        where = " - ".join(x for x in (str(f.get("position") or ""), str(f.get("location") or "")) if x)
        body.append((c.header, str(f.get("quantity") or "acceleration"), str(f.get("group") or ""),
                     str(f.get("axis") or ""), str(f.get("model") or ""), str(f.get("sn") or ""),
                     _sensitivity(f), f"+/-{rng:g} {c.unit}" if rng else "",
                     f"{f.get('device') or 'module ' + str(c.node)}/{c.physical}", where))
    return body


def _setup_notes(session: Path) -> tuple[str, list[dict], str, str]:
    """(setup name, points, notes, file read) from the setup kept with the session."""
    import yaml
    for name in ("setup_edited.yaml", "setup.yaml"):
        path = session / name
        if not path.is_file():
            continue
        try:
            kept = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("setup") or {}
        except (OSError, yaml.YAMLError):
            continue
        return (str(kept.get("name") or ""),
                [p for p in kept.get("points") or [] if isinstance(p, dict)],
                str(kept.get("notes") or ""), name)
    return "", [], "", ""


def describe(table: SampleTable, tz: str | None = None, data_file: str = "") -> str:
    """The text that goes with the data file: what the sample and each column are."""
    from viblog import timebase
    doc = _doc(table.session)
    clock = timebase.resolve(doc, tz, table.session)
    s = table.sample
    setup_name, points, notes, setup_file = _setup_notes(table.session)
    source = str((doc.get("config") or {}).get("source_path") or "")
    lines = [
        f"Sample {s.id} of session {table.session.name}",
        "",
        f"Data file     {data_file}" if data_file else None,
        f"Test name     {s.test_name or '(none given)'}",
        f"Location      {s.location or '(none given)'}",
        f"Note          {s.note}" if s.note else None,
        f"Started       {clock.stamp(int(table.t_ns[0]))}  {clock.label}",
        f"Duration      {table.time[-1]:.2f} s, {table.time.size} rows at {table.fs:g} samples a second",
        ("Missing       none: every instant of the sample is there" if not table.missing else
         f"Missing       {table.missing} instants are not in the file; the time column "
         "jumps where they were"),
        f"Setup         {setup_name or '(not named)'}"
        + (f", started from {source}" if source else "")
        + (f" (kept in the session as {setup_file})" if setup_file else ""),
        f"Recorded on   {doc.get('host', '')}, {'simulated' if doc.get('simulate') else 'chassis'} "
        f"{next((c.facts.get('device', '')[:-4] for c in table.columns if c.facts.get('device')), '')}",
        "",
        f"Columns: {TIME_COLUMN}, seconds from the first row of the sample, then",
    ]
    head, body = COLUMN_HEAD, column_rows(table.columns)
    widths = [max(len(r[i]) for r in [head, *body]) for i in range(len(head))]
    for r in [head, *body]:
        lines.append("  " + "  ".join(v.ljust(w) for v, w in zip(r, widths)).rstrip())
    lines += [
        "",
        "Values are as recorded, in the unit of each column. The sensitivity was applied",
        "when the data was recorded; nothing was filtered, zeroed or resampled. A force",
        "plate reads the weight standing on it as well as the force of a drop.",
        "All columns were sampled at the same instants (one clock for all modules).",
    ]
    if points or notes:
        lines += ["", "Field notes of the setup"]
        for p in points:
            note = f" ({p.get('note')})" if p.get("note") else ""
            lines.append(f"  {str(p.get('name') or ''):<8}{str(p.get('kind') or ''):<15}"
                         f"{p.get('where') or ''}{note}")
        if notes:
            lines.append(f"  Notes: {notes}")
    return "\n".join(x for x in lines if x is not None) + "\n"


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #
def write(table: SampleTable, out: str | Path | None = None, fmt: str = "csv",
          tz: str | None = None) -> list[Path]:
    """Write the data file and its description; returns the two paths."""
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of {', '.join(FORMATS)}")
    folder = Path(out) if out else table.session / "export"
    folder.mkdir(parents=True, exist_ok=True)
    data = folder / f"{table.stem}.{fmt}"
    text = describe(table, tz, data.name)
    if fmt == "mat":
        from scipy.io import savemat
        savemat(data, {
            "t": table.time, "fs": float(table.fs),
            "data": np.column_stack([c.values.astype(np.float64) for c in table.columns]),
            "names": np.array([c.name for c in table.columns], dtype=object),
            "units": np.array([c.unit for c in table.columns], dtype=object),
            "sample": table.sample.id, "test_name": table.sample.test_name or "",
            "session": table.session.name, "t0_utc_ns": np.int64(table.t_ns[0]),
        }, do_compression=True)
    else:
        import polars as pl
        df = pl.DataFrame({TIME_COLUMN: table.time, **{c.header: c.values for c in table.columns}})
        if fmt == "csv":
            df.write_csv(data)
        else:
            import pyarrow.parquet as pq
            meta = {"sample": table.sample.id, "session": table.session.name,
                    "test_name": table.sample.test_name or "", "fs_hz": f"{table.fs:g}",
                    "t0_utc_ns": str(int(table.t_ns[0])), "description": text}
            pq.write_table(df.to_arrow().replace_schema_metadata(meta), data,
                           compression="zstd")
    note = folder / f"{table.stem}.txt"
    note.write_text(text, encoding="utf-8")
    return [data, note]


def export(session: str | Path, samples: list[str] | None = None, out: str | Path | None = None,
           fmt: str = "csv", tz: str | None = None) -> tuple[list[Path], list[str]]:
    """Write the samples named (every finished one where none is): the files
    written, and what could not be written and why."""
    session = Path(session)
    wanted = samples or [s.id for s in closed_samples(session)]
    written: list[Path] = []
    problems: list[str] = []
    index = RawIndex(session)
    for sid in wanted:
        try:
            written += write(read_table(session, sid, index), out, fmt, tz)
        except (KeyError, ValueError) as e:
            problems.append(str(e.args[0]) if e.args else str(e))
    return written, problems


# --------------------------------------------------------------------------- #
# Command line
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="nidaq-viblog export",
        description="Write samples of a session as files that stand on their own: one "
                    "file a sample with a time column and every channel under its "
                    "sensor's name and unit, and a text file saying what each column is.")
    p.add_argument("session", nargs="?", help="session directory (default: the latest)")
    p.add_argument("--root", default="sessions", help="where sessions are (default: sessions)")
    p.add_argument("--sample", action="append", default=[],
                   help="sample id, e.g. s007; several with commas or by repeating "
                        "(default: every finished sample)")
    p.add_argument("--format", choices=FORMATS, default="csv", dest="fmt",
                   help="csv (default; any program reads it), parquet (a tenth of the "
                        "size, the description inside the file) or mat (MATLAB)")
    p.add_argument("--out", help="folder for the files (default: <session>/export)")
    p.add_argument("--tz", help="clock of the start time in the text file: a zone "
                                "(America/Denver), utc, local or an offset (default: the "
                                "site's zone where the session names one, else the "
                                "recording computer's)")
    args = p.parse_args(argv)
    try:
        session = Path(args.session) if args.session else impacts.latest_session(args.root)
        if not (session / "session.json").is_file():
            raise FileNotFoundError(f"{session} is not a session directory (no session.json)")
        wanted = [x.strip() for item in args.sample for x in item.split(",") if x.strip()]
        written, problems = export(session, wanted or None, args.out, args.fmt, args.tz)
    except (FileNotFoundError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    for path in written:
        size = path.stat().st_size
        print(f"wrote {path}  ({size / 1e6:.1f} MB)" if size >= 1e5 else f"wrote {path}")
    for problem in problems:
        print(f"not written: {problem}", file=sys.stderr)
    if not written and not problems:
        print(f"{session.name} has no finished sample", file=sys.stderr)
    return 0 if written and not problems else 2
