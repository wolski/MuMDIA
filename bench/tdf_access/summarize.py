"""Per-file paired changes and study medians. Keep runs equally weighted."""

import csv
import hashlib
import json
import sys
from pathlib import Path
from statistics import median

from timing import MODES, PAIRS, SIDES

METRICS = (
    ("sequential", "open_ms", "Open and index (ms)"),
    ("headers", "operation_ms", "Header pass (ms)"),
    ("random", "operation_ms", "128 random frames (ms)"),
    ("sequential", "operation_ms", "Decode all frames (ms)"),
    ("sequential", "total_ms", "Open through last frame (ms)"),
    ("headers", "rss_mib", "Headers RSS (MiB)"),
    ("random", "rss_mib", "Random RSS (MiB)"),
    ("sequential", "rss_mib", "Full read RSS (MiB)"),
)


def classify(bound, changes):
    if min(changes) > bound:
        return "higher"
    if max(changes) < -bound:
        return "lower"
    if bound > 0.20 or max(changes) > bound:
        return "inconclusive"
    return "within"


def write_tsv(path, rows):
    with path.open("x", newline="") as f:
        writer = csv.DictWriter(f, rows[0].keys(), delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def summarize(count, out):
    inputs = json.loads(Path("inputs.json").read_text())
    noise = json.loads(Path("noise.json").read_text())
    digest = hashlib.sha256(Path("noise.json").read_bytes()).hexdigest()
    with Path("paired.jsonl").open() as f:
        pairs = [json.loads(next(f)) for _ in range(count * len(MODES) * PAIRS)]
        if count == len(inputs):
            assert not f.read()
    assert 0 < count <= len(inputs) and all(p["noise_sha256"] == digest for p in pairs)
    files = []
    for i, item in enumerate(inputs[:count]):
        study = item["study"]
        for mode, key, metric in METRICS:
            bound = noise[study][mode][key]["bound"]
            runs = [p for p in pairs if p["index"] == i and p["mode"] == mode]
            assert [r["repeat"] for r in runs] == list(range(PAIRS))
            assert runs[0]["order"] == runs[1]["order"][::-1]
            assert all(
                r["study"] == study and r["control"]["work"] == r["stock"]["work"]
                for r in runs
            )
            changes = [p["stock"][key] / p["control"][key] - 1 for p in runs]
            delta = [p["stock"][key] - p["control"][key] for p in runs]
            files.append(
                dict(
                    index=i,
                    name=item["name"],
                    study=study,
                    metric=metric,
                    **{s: median(p[s][key] for p in runs) for s in SIDES},
                    delta=median(delta),
                    change_pct=100 * median(changes),
                    low_pct=100 * min(changes),
                    high_pct=100 * max(changes),
                    control_bound_pct=100 * bound,
                    result=classify(bound, changes),
                    **{
                        p["order"][0] + "_first_pct": 100 * d
                        for p, d in zip(runs, changes)
                    },
                )
            )
    groups = []
    for study in dict.fromkeys(r["study"] for r in files):
        for mode, key, metric in METRICS:
            rows = [r for r in files if r["study"] == study and r["metric"] == metric]
            bound = noise[study][mode][key]["bound"]
            orders = [median(r[s + "_first_pct"] for r in rows) / 100 for s in SIDES]
            summary = dict(
                study=study,
                metric=metric,
                files=len(rows),
                **{
                    k: median(r[k] for r in rows)
                    for k in (
                        *SIDES,
                        "delta",
                        "change_pct",
                        "control_first_pct",
                        "stock_first_pct",
                    )
                },
                low_pct=min(r["change_pct"] for r in rows),
                high_pct=max(r["change_pct"] for r in rows),
                control_bound_pct=100 * bound,
                result=classify(bound, orders),
                files_higher=sum(r["result"] == "higher" for r in rows),
            )
            groups.append(summary)
            print(
                study,
                metric,
                *(
                    round(summary[k], 3)
                    for k in (*SIDES, "change_pct", "control_bound_pct")
                ),
                summary["result"],
                summary["files_higher"],
            )
    out.mkdir()
    write_tsv(out / "files.tsv", files)
    write_tsv(out / "studies.tsv", groups)
    (out / "summary.json").write_text(json.dumps(groups, indent=2))


if __name__ == "__main__":
    summarize(int(sys.argv[1]), Path(sys.argv[2]))
