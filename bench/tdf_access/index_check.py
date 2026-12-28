"""Check the logical spectrum counts separately from physical frame counts."""

import json
import sqlite3
from pathlib import Path

from inventory_sql import connect


def run():
    rows = []
    source = Path("mzdata/src/io/tdf/sql.rs").read_text()
    lookup = "SELECT WindowGroup FROM DiaFrameMsMsInfo WHERE Frame = ?"
    assert lookup in source
    print(sqlite3.sqlite_version)
    for i, item in enumerate(json.loads(Path("inputs.json").read_text())):
        with connect(item) as db:
            n_ms1, n_ms2 = db.execute("""SELECT sum(MsMsType=0), sum(MsMsType=9)
                                          FROM Frames WHERE NumPeaks>0""").fetchone()
            (windows,) = db.execute("""SELECT count(*) FROM Frames f
                JOIN DiaFrameMsMsInfo d ON d.Frame=f.Id
                JOIN DiaFrameMsMsWindows w ON w.WindowGroup=d.WindowGroup
                WHERE f.NumPeaks>0 AND f.MsMsType=9""").fetchone()
            plan = db.execute("EXPLAIN QUERY PLAN " + lookup, (2,)).fetchall()
        spectra = int(
            Path(f"jobs/observations/{i:02}/resume/stock/stdout")
            .read_text()
            .split("\t")[0]
        )
        assert spectra == windows + n_ms1, (i, spectra, windows, n_ms1)
        print(i, n_ms1, n_ms2, windows, spectra, plan)
        rows.append(
            {
                "index": i,
                "ms1": n_ms1,
                "ms2": n_ms2,
                "windows": windows,
                "spectra": spectra,
                "lookup": plan,
            }
        )
    Path("index.json").write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    run()
