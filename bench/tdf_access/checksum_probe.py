"""Time the library's file checksums separately. Never subtract from open time."""

import json
from pathlib import Path
from statistics import median

from job import job
from timing import warm


def probe():
    inputs = json.loads(Path("inputs.json").read_text())
    pilot = json.loads(Path("noise.json").read_text())
    runs = [json.loads(line) for line in Path("paired.jsonl").read_text().splitlines()]
    results = {}
    for study, config in pilot.items():
        i = config["file_index"]
        item = inputs[i]
        label = f"checksum/{i:02}"
        warm(item, label)
        checksums = set()
        times = []
        for j in range(3):
            d, _ = job(
                f"{label}/{j}",
                ["harness/stock/target/release/tdf-checksum", item["path"]],
            )
            ns, db, raw = (d / "stdout").read_text().strip().split("\t")
            checksums.add((db, raw))
            times.append(int(ns) / 1e6)
        assert len(checksums) == 1
        opened = [r["stock"]["open_ms"] for r in runs if r["index"] == i]
        assert len(opened) == 6
        results[study] = {"index": i, "checksum_ms": times, "open_ms": opened}
        print(
            study,
            "checksum ms",
            median(times),
            "opening ms",
            median(opened),
            flush=True,
        )
    Path("checksums.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    probe()
