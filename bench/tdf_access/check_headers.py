"""Compare native indexed reads against the traversal used by both readers."""

import json
from pathlib import Path

from job import job


def check(label, path, expected):
    d, _ = job(f"indexed/{label}", ["harness/control/target/release/tdf-headers", path])
    raw = (d / "stdout").read_bytes()
    for side in ("control", "stock"):
        assert raw == (Path("jobs") / expected.format(side) / "stdout").read_bytes(), (
            label,
            side,
        )
    print(label, len(raw.splitlines()))


if __name__ == "__main__":
    check("fixture", "mzdata/test/data/diaPASEF.d", "fixture/inspect/{}")
    for i, item in enumerate(json.loads(Path("inputs.json").read_text())):
        check(f"{i:02}", item["path"], f"observations/{i:02}/inspect/{{}}")
    for path in sorted(Path("edges").glob("*.d")):
        check(path.stem, path, f"edge/{path.stem}/{{}}/inspect")
