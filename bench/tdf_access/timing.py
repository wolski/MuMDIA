"""Separate pilot controls and counterbalanced, warm-cache reader timings."""

import hashlib
import json
import sys
from pathlib import Path
from statistics import median

from job import job
from validate import SIDES, reader

MODES = ("headers", "random", "sequential")
PILOTS = 5
PAIRS = 2
NOISE = Path("noise.json")


def warm(item, label):
    job(
        label + "/warm",
        [sys.executable, "-B", "harness/timing.py", "warm", item["path"]],
    )


def measure(label, side, mode, item, ref):
    d, result = reader(f"{label}/{mode}/{side}", side, mode, item["path"])
    name, *values = (d / "stdout").read_text().strip().split("\t")
    n, count, opening, op, total, repeats, peaks, tof, intensity = map(int, values)
    assert name == mode and n == ref["frames"]
    assert count == (min(128, n) if mode == "random" else n)
    if mode == "sequential":
        assert peaks == ref["peaks"]
    assert total >= opening + op
    return {
        "open_ms": opening / 1e6,
        "operation_ms": op / repeats / 1e6,
        "total_ms": total / 1e6,
        "rss_mib": result["maxrss_bytes"] / 2**20,
        "work": [n, count, repeats, peaks, tof, intensity],
    }


def pilot(inputs, reference):
    # Freeze the largest absolute fractional deviation from each control median.
    bounds = {}
    for i, item in enumerate(inputs):
        study = item["study"]
        if study in bounds:
            continue
        print("control pilot", i, study, flush=True)
        label = f"pilot/{i:02}"
        warm(item, label)
        result = {"file_index": i}
        for mode in MODES:
            measure(label + "/prime", "control", mode, item, reference[i])
            observations = [
                measure(f"{label}/{j}", "control", mode, item, reference[i])
                for j in range(PILOTS)
            ]
            assert all(r["work"] == observations[0]["work"] for r in observations)
            result[mode] = {}
            for k in ("open_ms", "operation_ms", "total_ms", "rss_mib"):
                xs = [row[k] for row in observations]
                center = median(xs)
                result[mode][k] = {
                    "samples": xs,
                    "median": center,
                    "bound": max(abs(x / center - 1) for x in xs),
                }
            print(mode, result[mode]["operation_ms"], flush=True)
        bounds[study] = result
    with NOISE.open("x") as f:
        json.dump(bounds, f, indent=2)
    print("frozen", hashlib.sha256(NOISE.read_bytes()).hexdigest(), flush=True)


def pairs(inputs, reference):
    noise = hashlib.sha256(NOISE.read_bytes()).hexdigest()
    assert "frozen " + noise in Path("jobs/pilot-run/stdout").read_text()
    # Warm both binaries and all code paths on the small reference fixture.
    for mode in MODES:
        for side in SIDES:
            reader(f"prime/{mode}/{side}", side, mode, "mzdata/test/data/diaPASEF.d")
    with Path("paired.jsonl").open("x") as out:
        for i, item in enumerate(inputs):
            label = f"timed/{i:02}"
            warm(item, label)
            for mode in MODES:
                for j in range(PAIRS):
                    order = SIDES[:: 1 if (i + j) % 2 == 0 else -1]
                    pair = {
                        s: measure(f"{label}/{j}", s, mode, item, reference[i])
                        for s in order
                    }
                    assert pair["control"]["work"] == pair["stock"]["work"], (
                        i,
                        mode,
                        j,
                    )
                    row = dict(
                        index=i,
                        study=item["study"],
                        mode=mode,
                        repeat=j,
                        order=order,
                        noise_sha256=noise,
                        **pair,
                    )
                    print(json.dumps(row), file=out, flush=True)
                    print(
                        i,
                        mode,
                        j,
                        *[round(pair[s]["total_ms"], 2) for s in SIDES],
                        flush=True,
                    )


if __name__ == "__main__":
    if sys.argv[1] == "warm":
        buf = bytearray(8 * 1024 * 1024)
        for name in ("analysis.tdf", "analysis.tdf_bin"):
            with (Path(sys.argv[2]) / name).open("rb", buffering=0) as f:
                while f.readinto(buf):
                    pass
                print(name, f.tell())
    else:
        action = {"pilot": pilot, "pairs": pairs}[sys.argv[1]]
        action(
            json.loads(Path("inputs.json").read_text()),
            json.loads(Path("reference.json").read_text()),
        )
