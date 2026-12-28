//! Verify that the common traversal visits the same headers as MuMDIA's indexed accessor.
use timsrust::{readers::FrameReader, MSLevel};

fn main() {
    let path = std::env::args_os().nth(1).expect("expected .d directory");
    let reader = FrameReader::new(path).unwrap();
    for i in 0..reader.len() {
        let frame = reader.frame_header(i).unwrap();
        let level = match frame.ms_level {
            MSLevel::MS1 => 1,
            MSLevel::MS2 => 2,
            MSLevel::Unknown => 0,
        };
        println!(
            "header\t{}\t{level}\t{:016x}",
            frame.index,
            frame.rt_in_seconds.to_bits()
        );
    }
}
