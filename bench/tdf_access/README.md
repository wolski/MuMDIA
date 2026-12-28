# Standalone timsTOF reader comparison

Can MuMDIA read spectra and physical diaPASEF frames through one stock `mzdata` handle while preserving raw events, metadata, runtime and memory use?

The two Cargo workspaces compile [one driver](reader.rs) against different dependencies. The control uses the vendored reader from an unmodified MuMDIA export. The stock target turns on `bruker_tdf` and `miniz_oxide` in an unmodified mzdata export. Its direct `timsrust` dependency names types returned by mzdata's own decoder. The stock code opens one `TDFSpectrumReader` per process. The benchmark never supplies SQL results to the reader.

The [joint dependency probe](probes.py) checks whether MuMDIA's SQLite dependency and mzdata can resolve together. Keep the two executables separate even when the probe succeeds. Neither executable runs a search, applies MuMDIA's calibration or centroids spectra.

## Run on macOS

Use a 64-bit little-endian Mac with Python 3.11 or later, Rust 1.96.1 via rustup, Git and the Xcode command line tools. The driver fetches and verifies both current main commits, then exports them into the run directory. Provide paths to two Git repositories that can fetch the public upstreams. Local branches and working trees are left alone. Keep each run in a fresh directory.

Prepare the following study directories under one data root.

| Directory | Instrument | Runs |
|---|---|---:|
| `dia_diapasef` | timsTOF SCP | 6 |
| `dia_plasma` | timsTOF Pro | 12 |
| `dia_timstof_lowinput` | timsTOF Ultra 2 | 12 |

Each study needs a tab-separated `samples.tsv` with a `filename` column, a `raw/` directory containing the listed `.d` directories and a `SHA256SUMS` file. Use standard two-space checksum lines with paths relative to the study, e.g. `raw/example.d/analysis.tdf` and `raw/example.d/analysis.tdf_bin`. Only use trusted, immutable inputs. The stock decoder memory-maps the binary file. The inventory checks the full list, hashes both inputs per directory and records their sizes.

From the repository root, set `MUMDIA_REPO`, `MZDATA_REPO` and `DATA_ROOT` to absolute paths. The build uses the committed lockfiles and a prepopulated Cargo cache in offline mode. If the cache is empty, run `cargo fetch --locked --manifest-path harness/SIDE/Cargo.toml` for each side in an exported scratch copy with the same layout before benchmarking. A changed upstream manifest can require refreshed locks. Preserve the old run and record the new resolution separately.

```bash
run=$(mktemp -d)
cp -R bench/tdf_access "$run/harness"
cd "$run"
bash harness/compare.sh "$MUMDIA_REPO" "$MZDATA_REPO" "$DATA_ROOT"
```

The [driver](compare.sh) records its invocation. Each job stores its command before starting, stdout, stderr, timestamps, exit status, wall time, CPU time, peak RSS and sizes under `jobs/`. See `pins.json`, `host.txt`, `inputs.json` and `jobs/release/` for provenance. The reports and raw logs include local paths. Keep them outside the source tree.

## What to check

* **One handle.** The fixture has nine logical spectrum entries and five physical frames. Read spectrum 0, borrow the raw reader for physical position 1, check Bruker ID 2 with 9,365 peaks in 927 scans and resume at spectrum 1. Repeat the cursor test in each run. Verify the logical entry count independently using MS1 frames and MS2 isolation windows.
* **Raw frames.** Compare ordered BLAKE3 digests and frame counts in `audit.json`. Each field has a little-endian u64 byte length. The first field holds eight u64 values including floating-point bit patterns. Next come quadrupole scan starts, ends, isolation centres, widths, collision energies, scan offsets, TOF indices and intensities. The last two arrays contain u32 elements. All other arrays use 64-bit elements. A mismatch triggers a fresh dump of the first differing frame from each reader.
* **Metadata.** Check run bounds, acquisition type, compression and sample converter outputs. The separate read-only observer checks IDs, MS levels, times, scan and peak counts, calibration model rows and spectrum counts. `reference.json` records frame temperature ranges, calibration reference counts and digitizer sample counts. A matching model row does not establish access to the per-frame calibration inputs.
* **Header access.** Verify the indexed control accessor against both traversals. The common traversal uses a false predicate on `parallel_filter` to visit all headers without decoding. It cannot stand in for indexed borrowing in production.
* **Edge cases.** Inspect `edges.json` and `jobs/joint-resolution/stderr`. The edge probe recreates MuMDIA's two-frame test and separately modifies scratch copies of the five-frame fixture. An eight-byte header with zero declared peaks should produce an empty frame. A frame declaring three peaks with no payload should raise an error. The CLI turns decoder errors into a nonzero exit and records the underlying error. These probes capture incompatibilities even when all real files match.
* **Timing.** Both targets use thin LTO, one codegen unit, mimalloc and four Rayon workers. The control reuses scratch space and visits scans. Stock materializes each raw frame. Both sum TOFs and intensities and count events. Every pair checks these totals. The trace is sequential in batches of 16 or a deterministic shuffle seeded with 492 truncated to 128 physical positions. Each header measurement averages 32 passes.
* **Interpretation.** The harness excludes its own hashing and validation from timings. Opening includes all work performed by the release constructor, including mzdata's internal file checksums. A separate [probe](checksum_probe.py) times those calls on the first file of each study. RSS is the process high-water mark and includes resident mapped pages. It is distinct from heap usage.

The pilot primes the first file of each study, runs five controls per workload and freezes the maximum absolute fractional deviation from the control median in `noise.json`. Both binaries are warmed on the small fixture. The driver reads both input files into the OS cache before each file's trials. It runs one process at a time, twice per reader and workload, reversing order within each file. `paired.jsonl` retains raw timings, order and work totals.

See [summarize.py](summarize.py) for `summary/files.tsv` and `summary/studies.tsv`. The study summaries take the median across files after taking the median across paired changes for each file. Opening and total times use the sequential process. Header and random times exclude opening. For a study, both execution-order medians must exceed the pilot bound in the same direction for a clear increase or decrease. Mixed evidence of a regression or a bound above 20% without a clear direction is inconclusive. These are descriptive comparisons on this machine.
