"""Audit logged results against each other and an independent read-only reference."""

import hashlib
import json
import struct
import sys
from itertools import zip_longest
from pathlib import Path

from inventory_sql import connect
from validate import SIDES, reader

SCALARS = (
    "id",
    "level",
    "rt_bits",
    "window_group",
    "quadrupole_index",
    "correction_bits",
    "scans",
    "peaks",
)
ARRAYS = (
    "scan_starts",
    "scan_ends",
    "isolation_mz_bits",
    "isolation_width_bits",
    "collision_energy_bits",
    "scan_offsets",
    "tof_indices",
    "intensities",
)
BOUNDS = (
    "run",
    "lower_rt",
    "upper_rt",
    "lower_im",
    "upper_im",
    "lower_mz",
    "upper_mz",
    "im(0)",
    "im(500)",
    "mz(0)",
    "mz(200000)",
)


def bits(value):
    return struct.pack(">d", value).hex() if value is not None else "null"


def models(db):
    for kind, table, cols in [
        (
            "mz",
            "MzCalibration",
            "DigitizerTimebase,DigitizerDelay,T1,T2,dC1,dC2,C0,C1,C2,C3,C4",
        ),
        ("im", "TimsCalibration", "C0,C1,C2,C3,C4,C6,C7"),
    ]:
        for i, model, *values in db.execute(
            f"SELECT Id,ModelType,{cols} FROM {table} ORDER BY Id"
        ):
            yield "\t".join([kind, str(i), str(model), *map(bits, values)])


def fields(raw):
    offset = 0
    for name in ("scalars", *ARRAYS):
        (n,) = struct.unpack_from("<Q", raw, offset)
        offset += 8
        data = raw[offset : offset + n]
        assert len(data) == n
        offset += n
        fmt = "<I" if name in ("tof_indices", "intensities") else "<Q"
        values = [x for (x,) in struct.iter_unpack(fmt, data)]
        if name == "scalars":
            for k, x in zip(SCALARS, values, strict=True):
                yield k, [x]
        else:
            yield name, values
    assert offset == len(raw)


def first_diff(a, b):
    for j, (x, y) in enumerate(zip_longest(a, b)):
        if x != y:
            return {"position": j, "control": x, "stock": y}
    return None


def explain(raw_a, raw_b):
    for (name, a), (key, b) in zip(fields(raw_a), fields(raw_b), strict=True):
        assert name == key
        diff = first_diff(a, b)
        if diff:
            return dict(field=name, **diff)
    raise ValueError("The frame difference did not reproduce")


def output(folder):
    result = json.loads((folder / "result.json").read_text())
    if result["status"]:
        raise ValueError(f"{folder} failed: {(folder / 'stderr').read_text()[-500:]}")
    return (folder / "stdout").read_text().splitlines()


def audit(i, item, ref, label):
    directory = Path(f"jobs/observations/{i:02}")
    a, b = (output(directory / "verify" / side) for side in SIDES)
    n = ref["frames"]
    meta_diff = first_diff(a[:11], b[:11])
    if meta_diff:
        meta_diff["field"] = BOUNDS[meta_diff["position"]]
    assert a[0].split("\t") == ["meta", str(n), "DIAPASEF", "2"]
    rows = a[11:]
    different = [p for p, (x, y) in enumerate(zip_longest(rows, b[11:])) if x != y]
    mismatch = None
    if different:
        p = different[0]
        if p < min(len(rows), len(b) - 11):
            paths = [
                reader(f"{label}/dumps/{i:02}/{side}", side, "dump", item["path"], p)[0]
                for side in SIDES
            ]
            mismatch = dict(
                frame_position=p,
                **explain(*[(d / "stdout").read_bytes() for d in paths]),
            )
        else:
            mismatch = {
                "field": "frame_count",
                "position": p,
                "control": len(rows),
                "stock": len(b) - 11,
            }
    with connect(item) as db:
        expected = []
        headers = []
        for p, (idx, kind, rt, scans, peaks) in enumerate(
            db.execute(
                "SELECT Id,MsMsType,Time,NumScans,NumPeaks FROM Frames ORDER BY Id"
            )
        ):
            ms = {0: 1, 9: 2}[kind]
            expected.append(f"frame\t{p}\t{idx}\t{ms}\t{bits(rt)}\t{scans}\t{peaks}")
            headers.append(f"header\t{idx}\t{ms}\t{bits(rt)}")
        reference = sorted(models(db))
    sql_diff = first_diff(expected, [r.rsplit("\t", 1)[0] for r in rows])
    hdr = {s: first_diff(headers, output(directory / "inspect" / s)) for s in SIDES}
    cal = first_diff(reference, sorted(output(directory / "calibration" / "stock")))
    (resume,) = output(directory / "resume" / "stock")
    logical, physical, fid, scans, peaks, first, second = resume.split("\t")
    assert int(physical) == n and int(logical) >= 2 and first != second
    assert [fid, scans, peaks] == [expected[1].split("\t")[j] for j in (2, 5, 6)]
    result = {
        "index": i,
        "name": item["name"],
        "study": item["study"],
        "frames": n,
        "events": ref["peaks"],
        "spectra": int(logical),
        "empty": ref["empty"],
        "different_frames": len(different),
        "first": mismatch,
        "metadata": meta_diff,
        "headers": hdr,
        "sql_frame_diff": sql_diff,
        "calibration_diff": cal,
        "calibration_rows": len(reference),
        "hashes": {
            s: hashlib.sha256(
                (directory / "verify" / s / "stdout").read_bytes()
            ).hexdigest()
            for s in SIDES
        },
    }
    result["passed"] = not any([mismatch, meta_diff, sql_diff, cal, *hdr.values()])
    print(i, result["passed"], mismatch, meta_diff, hdr, sql_diff, cal, flush=True)
    return result


def run(label, count):
    inputs = json.loads(Path("inputs.json").read_text())
    ref = json.loads(Path("reference.json").read_text())
    assert len(inputs) == len(ref) == 30 and 0 < count <= len(inputs)
    results = [audit(i, inputs[i], ref[i], label) for i in range(count)]
    Path(label + ".json").write_text(json.dumps(results, indent=2))
    print("files", count, "passed", sum(r["passed"] for r in results))
    print(
        {
            k: sum(r[k] for r in results)
            for k in (
                "frames",
                "events",
                "spectra",
                "different_frames",
                "calibration_rows",
            )
        }
    )

    if not all(r["passed"] for r in results):
        raise SystemExit(f"Reader mismatch. See {label}.json")


if __name__ == "__main__":
    run(sys.argv[1], int(sys.argv[2]))
