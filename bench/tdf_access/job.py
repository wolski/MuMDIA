"""Record a job before launch. Run from a fresh results directory, on macOS."""

import datetime
import json
import os
import shlex
import sys
import time
from pathlib import Path


def stamp():
    return datetime.datetime.now(datetime.UTC).isoformat()


def size(path):
    if path.is_file():
        return path.stat().st_size
    return sum(
        f.stat().st_size for f in path.rglob("*") if f.is_file() and not f.is_symlink()
    )


def job(label, argv, outputs=(), *, threads=4, allow_failure=False):
    folder = Path("jobs") / label
    folder.mkdir(parents=True, exist_ok=False)
    argv = list(map(str, argv))
    env = {
        "RAYON_NUM_THREADS": str(threads),
        "CARGO_BUILD_JOBS": "6",
        "CARGO_INCREMENTAL": "0",
        "RUSTUP_TOOLCHAIN": "1.96.1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    command = ["env", *(f"{k}={v}" for k, v in env.items()), *argv]
    (folder / "command.sh").write_text(
        f"cd {shlex.quote(str(Path.cwd()))} && {shlex.join(command)}\n"
    )
    meta = {"label": str(label), "start": stamp(), "env": env, "args": argv}
    (folder / "start.json").write_text(json.dumps(meta, indent=2))
    with (folder / "stdout").open("wb") as out, (folder / "stderr").open("wb") as err:
        actions = [
            (os.POSIX_SPAWN_DUP2, out.fileno(), 1),
            (os.POSIX_SPAWN_DUP2, err.fileno(), 2),
        ]
        start = time.monotonic_ns()
        pid = os.posix_spawnp(
            argv[0], argv, {**os.environ, **env}, file_actions=actions
        )
        _, status, stats = os.wait4(pid, 0)
        elapsed = time.monotonic_ns() - start
    meta.update(
        finish=stamp(),
        elapsed_ns=elapsed,
        status=os.waitstatus_to_exitcode(status),
        maxrss_bytes=stats.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
        cpu_s=stats.ru_utime + stats.ru_stime,
        log_bytes=size(folder / "stdout") + size(folder / "stderr"),
        output_bytes={str(p): size(Path(p)) for p in outputs},
    )
    (folder / "result.json").write_text(json.dumps(meta, indent=2))
    if meta["status"] and not allow_failure:
        raise RuntimeError(
            f"{label} exited {meta['status']}: {(folder / 'stderr').read_text()[-1800:]}"
        )
    return folder, meta


if __name__ == "__main__":
    name, outputs, *args = sys.argv[1:]
    folder, result = job(name, args, filter(None, outputs.split(",")))
    print(name, result["status"], result["elapsed_ns"] / 1e9, result["output_bytes"])
    print((folder / "stdout").read_text()[-1200:])
