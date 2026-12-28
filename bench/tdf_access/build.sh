#!/bin/bash
set -euo pipefail
# Run in the comparison directory after prepare.py export.
label=$1
for side in stock control; do
    dir=harness/$side
    if [[ ! -f "$dir/Cargo.lock" ]]; then
        source_lock=mzdata/Cargo.lock
        if [[ $side == control ]]; then source_lock=mumdia/rust/mumdia/Cargo.lock; fi
        cp "$source_lock" "$dir/Cargo.lock"
        python3 -B harness/job.py "$label/$side-resolve" "$dir/Cargo.lock" cargo metadata --offline --format-version 1 --manifest-path "$dir/Cargo.toml"
    fi
    python3 -B harness/job.py "$label/$side-tree" "" cargo tree --locked --offline --manifest-path "$dir/Cargo.toml" --prefix none
    python3 -B harness/job.py "$label/$side-build" "$dir/target" cargo build --release --locked --offline --manifest-path "$dir/Cargo.toml"
    shasum -a 256 "$dir"/{Cargo.lock,Cargo.toml,target/release/tdf-"$side"} harness/reader.rs > "jobs/$label/$side.sha256"
done
shasum -a 256 harness/control/src/bin/tdf-headers.rs harness/control/target/release/tdf-headers > "jobs/$label/indexed.sha256"
shasum -a 256 harness/stock/src/bin/tdf-checksum.rs harness/stock/target/release/tdf-checksum > "jobs/$label/checksum.sha256"
