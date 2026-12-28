"""Export two exact, previously fetched commits, or verify the raw run inventory."""

import csv
import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SOURCES = {
    "mumdia": "https://github.com/CompOmics/MuMDIA.git",
    "mzdata": "https://github.com/mobiusklein/mzdata.git",
}


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


def export(repo_paths):
    pins = {}
    for name, repo in zip(SOURCES, repo_paths, strict=True):
        sha, ref = git(repo, "ls-remote", SOURCES[name], "refs/heads/main").split()
        assert ref == "refs/heads/main"
        git(repo, "fetch", "--no-tags", "--no-write-fetch-head", SOURCES[name], sha)
        assert git(repo, "rev-parse", sha + "^{commit}") == sha
        pins[name] = {
            "url": SOURCES[name],
            "commit": sha,
            "tree": git(repo, "rev-parse", sha + "^{tree}"),
        }
        Path(name).mkdir()
        with subprocess.Popen(
            ["git", "-C", repo, "archive", sha], stdout=subprocess.PIPE
        ) as p:
            subprocess.run(["tar", "-xf", "-", "-C", name], stdin=p.stdout, check=True)
            assert p.wait() == 0
    Path("pins.json").write_text(json.dumps(pins, indent=2))
    print(pins)


def verify(root):
    def digest(path):
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()

    def check(item):
        study, path, expected = item
        row = {"study": study, "path": str(path), "name": path.stem}
        for filename in ("analysis.tdf", "analysis.tdf_bin"):
            f = path / filename
            actual = digest(f)
            if actual != expected[str(f.relative_to(path.parent.parent))]:
                raise ValueError(f"bad hash: {f}")
            row[filename] = actual
            row[filename + "_bytes"] = f.stat().st_size
        print(study, path.name, flush=True)
        return row

    tasks = []
    for study, n in (
        ("dia_diapasef", 6),
        ("dia_plasma", 12),
        ("dia_timstof_lowinput", 12),
    ):
        d = root / study
        sums = {
            line[66:]: line[:64] for line in (d / "SHA256SUMS").read_text().splitlines()
        }
        with (d / "samples.tsv").open() as fp:
            paths = [
                d / "raw" / row["filename"]
                for row in csv.DictReader(fp, delimiter="\t")
            ]
        assert len(paths) == len(set(paths)) == n and set(paths) == set(
            (d / "raw").glob("*.d")
        )
        tasks.extend((study, p, sums) for p in paths)
    with ThreadPoolExecutor(3) as pool:
        inputs = list(pool.map(check, tasks))
    assert len({d["name"] for d in inputs}) == 30
    for f in Path("mzdata/test/data/diaPASEF.d").glob("analysis.tdf*"):
        print(f, digest(f))
    Path("inputs.json").write_text(json.dumps(inputs, indent=2))


if __name__ == "__main__":
    if sys.argv[1] == "export":
        export(sys.argv[2:])
    elif sys.argv[1] == "inventory":
        verify(Path(sys.argv[2]).resolve())
    else:
        raise SystemExit("expected export or inventory")
