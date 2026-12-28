"""Run negative fixtures on scratch copies and probe the joint Cargo graph."""

import json
import shutil
import sqlite3
import struct
from pathlib import Path

from job import job
from validate import SIDES, reader

ROOT = Path("mumdia/rust/mumdia")
TDF = ROOT / "crates/mumdia/src/stages/convert/tdf.rs"


def fixture(path, complete, ms2_peaks):
    if complete:
        shutil.copytree("mzdata/test/data/diaPASEF.d", path)
    else:
        path.mkdir(parents=True)
    db = sqlite3.connect(path / "analysis.tdf")
    with db, (path / "analysis.tdf_bin").open("ab") as stream:
        if complete:
            # Keep the full schema, logical index and other frames intact.
            for frame, peaks in ((1, 0), (2, ms2_peaks)):
                (scans,) = db.execute(
                    "SELECT NumScans FROM Frames WHERE Id=?", (frame,)
                ).fetchone()
                db.execute(
                    "UPDATE Frames SET TimsId=?,NumPeaks=? WHERE Id=?",
                    (stream.tell(), peaks, frame),
                )
                stream.write(struct.pack("<II", 8, scans))
        else:
            sql = (
                TDF.read_text()
                .split("fn headers_only_d(", 1)[1]
                .split("con.execute_batch(&format!(", 1)[1]
                .split('"', 2)[1]
            )
            assert (
                sql.startswith("CREATE TABLE GlobalMetadata") and "{ms2_peaks}" in sql
            )
            db.executescript(sql.format(ms2_peaks=ms2_peaks))
            stream.write(struct.pack("<II", 8, 100) * 2)
    db.close()


def edges():
    rows = []
    for complete in (False, True):
        for peaks in (0, 3):
            case = ("complete" if complete else "minimal") + f"-{peaks}"
            path = Path("edges") / (case + ".d")
            fixture(path, complete, peaks)
            for side in SIDES:
                for mode, args in (("inspect", []), ("one", [0]), ("one", [1])):
                    label = f"edge/{case}/{side}/{mode}{''.join(map(str, args))}"
                    d, res = reader(label, side, mode, path, *args, allow_failure=True)
                    actual = (d / "stdout").read_text().strip().splitlines()
                    message = (d / "stderr").read_text().strip().splitlines()
                    rows.append(
                        {
                            "case": case,
                            "side": side,
                            "mode": mode,
                            "args": args,
                            "status": res["status"],
                            "stdout": actual,
                            "stderr": message,
                        }
                    )
                    print(
                        label,
                        res["status"],
                        message[1:2] if message else actual[:2],
                        flush=True,
                    )
                    if side == "control":
                        if mode == "inspect":
                            assert not res["status"] and len(actual) == (
                                5 if complete else 2
                            )
                        elif peaks and args == [1]:
                            assert res["status"] and "physical position 1" in "\n".join(
                                message
                            )
                        else:
                            assert not res["status"] and actual == [
                                f"{1 + args[0]}\t{927 if complete else 100}\t0"
                            ]
    Path("edges.json").write_text(json.dumps(rows, indent=2))


def resolve():
    path = Path("joint")
    path.mkdir()
    (path / "main.rs").write_text("fn main() {}\n")
    sql = next(
        line
        for line in (ROOT / "Cargo.toml").read_text().splitlines()
        if line.startswith("rusqlite = ")
    )
    mz = next(
        line
        for line in Path("harness/stock/Cargo.toml").read_text().splitlines()
        if line.startswith("mzdata = ")
    ).replace("../../mzdata", "../mzdata")
    (path / "Cargo.toml").write_text(f"""[package]
name = "tdf-link-probe"
version = "0.1.0"
edition = "2021"
[workspace]
[[bin]]
name = "probe"
path = "main.rs"
[dependencies]
{sql}
{mz}
""")
    d, res = job(
        "joint-resolution",
        [
            "cargo",
            "metadata",
            "--offline",
            "--format-version",
            "1",
            "--manifest-path",
            path / "Cargo.toml",
        ],
        allow_failure=True,
    )
    if res["status"]:
        message = (d / "stderr").read_text()
        print(message)
        assert "libsqlite3-sys" in message and "links" in message
    else:
        print("The joint dependency graph resolved.")


if __name__ == "__main__":
    resolve()
    edges()
