//! Isolate the two calls from mzdata's release-mode build_file_description.
use mzdata::io::checksum_file;
use std::path::PathBuf;
use std::time::Instant;

#[global_allocator]
static ALLOCATOR: mimalloc::MiMalloc = mimalloc::MiMalloc;

fn main() {
    let path = PathBuf::from(std::env::args_os().nth(1).expect("expected .d directory"));
    let start = Instant::now();
    let db = checksum_file(&path.join("analysis.tdf")).unwrap();
    let raw = checksum_file(&path.join("analysis.tdf_bin")).unwrap();
    println!("{}\t{db}\t{raw}", start.elapsed().as_nanos());
}
