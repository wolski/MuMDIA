"""Read-only reference for the audit. Never supply data to either reader."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path


def connect(item):
    uri = (Path(item["path"]) / "analysis.tdf").as_uri() + "?mode=ro&immutable=1"
    return closing(sqlite3.connect(uri, uri=True))


def inventory():
    out = []
    for i, item in enumerate(json.loads(Path("inputs.json").read_text())):
        with connect(item) as db:
            cols = [r[1] for r in db.execute("PRAGMA table_info(Frames)")]
            row = {"index": i, "study": item["study"], "columns": cols}
            counts = db.execute(
                "SELECT count(*), sum(NumPeaks), sum(NumPeaks=0) FROM Frames"
            ).fetchone()
            row.update(zip(("frames", "peaks", "empty"), counts))
            for field in ("MzCalibration", "TimsCalibration", "T1", "T2"):
                if field in cols:
                    row[field] = db.execute(
                        f"SELECT count({field}),count(distinct {field}),min({field}),max({field}) FROM Frames"
                    ).fetchone()
            row["digitizer"] = db.execute(
                "SELECT Value FROM GlobalMetadata WHERE Key='DigitizerNumSamples'"
            ).fetchone()
            row["input_bytes"] = (
                item["analysis.tdf_bytes"] + item["analysis.tdf_bin_bytes"]
            )
            print(
                i,
                row["study"],
                *counts,
                row.get("MzCalibration"),
                row.get("T1"),
                row.get("T2"),
                flush=True,
            )
            out.append(row)
    print(
        "Totals",
        {
            k: sum(r[k] for r in out)
            for k in ("frames", "peaks", "empty", "input_bytes")
        },
    )
    Path("reference.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    inventory()
