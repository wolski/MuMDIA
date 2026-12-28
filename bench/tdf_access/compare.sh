#!/bin/bash
# Run from a new directory containing only the copied harness.
set -euo pipefail
if [[ $# != 3 || -e jobs ]]; then
    echo "Usage in a fresh run directory: bash harness/compare.sh MUMDIA_REPO MZDATA_REPO DATA_ROOT" >&2
    exit 1
fi
unset PYTHONOPTIMIZE
export RUSTUP_TOOLCHAIN=1.96.1
printf 'cd %q && bash harness/compare.sh %q %q %q\n' "$PWD" "$@" > invocation.sh
{
    date -u
    sw_vers
    sysctl -n machdep.cpu.brand_string hw.memsize hw.ncpu
    python3 -V
    rustc -Vv
    cargo -V
    ulimit -a
} > host.txt
python3 -B harness/job.py export mumdia,mzdata python3 -B harness/prepare.py export "$1" "$2"
python3 -B harness/job.py inventory inputs.json python3 -B harness/prepare.py inventory "$3"
bash harness/build.sh release > release.log
python3 -B harness/job.py diagnostics "" python3 -B harness/test_audit.py -v
d=mzdata/test/data/diaPASEF.d
python3 -B harness/job.py fixture/resume "" harness/stock/target/release/tdf-stock resume "$d"
grep -q $'^9\t5\t2\t927\t9365\t' jobs/fixture/resume/stdout
for mode in verify inspect; do
    for side in control stock; do
        python3 -B harness/job.py "fixture/$mode/$side" "" "harness/$side/target/release/tdf-$side" "$mode" "$d"
    done
    diff -u "jobs/fixture/$mode/control/stdout" "jobs/fixture/$mode/stock/stdout"
done
python3 -B harness/job.py probes joint,edges,edges.json python3 -B harness/probes.py
python3 -B harness/job.py reference reference.json python3 -B harness/inventory_sql.py
python3 -B harness/job.py validate jobs/observations python3 -B harness/validate.py
python3 -B harness/job.py audit audit.json python3 -B harness/audit.py audit 30
python3 -B harness/job.py indexed-check jobs/indexed python3 -B harness/check_headers.py
python3 -B harness/job.py index index.json python3 -B harness/index_check.py
for side in stock control; do shasum -a 256 --check "jobs/release/$side.sha256"; done
python3 -B harness/job.py pilot-run noise.json,jobs/pilot python3 -B harness/timing.py pilot
python3 -B harness/job.py pairs-run paired.jsonl,jobs/timed python3 -B harness/timing.py pairs
python3 -B harness/job.py summary summary python3 -B harness/summarize.py 30 summary
python3 -B harness/job.py checksum-run checksums.json,jobs/checksum python3 -B harness/checksum_probe.py
