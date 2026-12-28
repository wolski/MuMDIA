"""Capture the reader observations before the independent audit."""

import json
from pathlib import Path

from job import job

SIDES = ("control", "stock")


def reader(label, side, mode, path, *args, allow_failure=False):
    return job(
        label,
        [f"harness/{side}/target/release/tdf-{side}", mode, path, *args],
        allow_failure=allow_failure,
    )


def run():
    for i, item in enumerate(json.loads(Path("inputs.json").read_text())):
        print(i, item["study"], item["name"], flush=True)
        for mode in ("verify", "inspect", "resume", "calibration"):
            sides = (
                SIDES[:: 1 if i % 2 == 0 else -1]
                if mode in ("verify", "inspect")
                else ["stock"]
            )
            for side in sides:
                d, res = reader(
                    f"observations/{i:02}/{mode}/{side}",
                    side,
                    mode,
                    item["path"],
                    allow_failure=True,
                )
                print(side, mode, res["status"], res["elapsed_ns"] / 1e9, flush=True)
                if res["status"]:
                    print((d / "stderr").read_text()[-500:], flush=True)


if __name__ == "__main__":
    run()
