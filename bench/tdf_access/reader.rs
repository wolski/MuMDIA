//! Both targets run the same driver. Only the data access code varies.
#[cfg(feature = "stock")]
use mzdata::{io::tdf::TDFSpectrumReader, prelude::SpectrumLike};
use rayon::prelude::*;
use std::hint::black_box;
use std::io::{self, Write};
use std::sync::Mutex;
use std::time::Instant;
#[cfg(not(feature = "stock"))]
use timsrust::readers::{FrameScratch, MetadataReader};
use timsrust::{converters::ConvertableDomain, readers::FrameReader, Frame, MSLevel, Metadata};

#[global_allocator]
static ALLOCATOR: mimalloc::MiMalloc = mimalloc::MiMalloc;

#[cfg(not(all(target_pointer_width = "64", target_endian = "little")))]
compile_error!("The canonical format uses little-endian u64 offsets and IEEE binary64");

#[cfg(feature = "stock")]
fn rt(f: &Frame) -> f64 {
    f.rt
}
#[cfg(not(feature = "stock"))]
fn rt(f: &Frame) -> f64 {
    f.rt_in_seconds
}
fn level(f: &Frame) -> u64 {
    match f.ms_level {
        MSLevel::MS1 => 1,
        MSLevel::MS2 => 2,
        MSLevel::Unknown => 0,
    }
}

// The same bytes feed the hash or a diagnostic dump of a specific frame.
fn encode(f: &Frame, mut field: impl FnMut(&[u8])) {
    let q = &f.quadrupole_settings;
    let mut add = |bytes: &[u8]| {
        field(&bytes.len().to_le_bytes());
        field(bytes);
    };
    add(bytemuck::cast_slice(&[
        f.index as u64,
        level(f),
        rt(f).to_bits(),
        f.window_group as u64,
        q.index as u64,
        f.intensity_correction_factor.to_bits(),
        (f.scan_offsets.len() - 1) as u64,
        f.tof_indices.len() as u64,
    ]));
    add(bytemuck::cast_slice(&q.scan_starts));
    add(bytemuck::cast_slice(&q.scan_ends));
    add(bytemuck::cast_slice(&q.isolation_mz));
    add(bytemuck::cast_slice(&q.isolation_width));
    add(bytemuck::cast_slice(&q.collision_energy));
    add(bytemuck::cast_slice(&f.scan_offsets));
    add(bytemuck::cast_slice(&f.tof_indices));
    add(bytemuck::cast_slice(&f.intensities));
}

fn metadata(m: &Metadata, r: &FrameReader) {
    println!(
        "meta\t{}\t{:?}\t{}",
        r.len(),
        r.get_acquisition(),
        m.compression_type
    );
    for x in [
        m.lower_rt,
        m.upper_rt,
        m.lower_im,
        m.upper_im,
        m.lower_mz,
        m.upper_mz,
        m.im_converter.convert(0.),
        m.im_converter.convert(500.),
        m.mz_converter.convert(0.),
        m.mz_converter.convert(200000.),
    ] {
        println!("value\t{:016x}", x.to_bits());
    }
}

#[cfg(feature = "stock")]
fn calibration(r: &TDFSpectrumReader) {
    let models = r.calibration_models();
    let print_row = |kind: &str, id: u32, model: u8, values: &[Option<f64>]| {
        print!("{kind}\t{id}\t{model}");
        for v in values {
            match v {
                Some(x) => print!("\t{:016x}", x.to_bits()),
                None => print!("\tnull"),
            }
        }
        println!();
    };
    for c in &models.mz {
        print_row(
            "mz",
            c.id,
            c.model_type,
            &[
                Some(c.digitizer_timebase),
                Some(c.digitizer_delay),
                Some(c.t1),
                Some(c.t2),
                Some(c.dc1),
                Some(c.dc2),
                c.c0,
                c.c1,
                c.c2,
                c.c3,
                c.c4,
            ],
        );
    }
    for c in &models.tims {
        print_row(
            "im",
            c.id,
            c.model_type,
            &[c.c0, c.c1, c.c2, c.c3, c.c4, c.c6, c.c7],
        );
    }
}

#[cfg(not(feature = "stock"))]
type Scratch = FrameScratch;
#[cfg(feature = "stock")]
type Scratch = ();

fn full(r: &FrameReader, i: usize, _scratch: &mut Scratch) -> Frame {
    #[cfg(feature = "stock")]
    let frame = r.get(i);
    #[cfg(not(feature = "stock"))]
    let frame = r.decode_into(i, _scratch).and_then(|view| view.to_frame());
    frame.unwrap_or_else(|e| panic!("physical position {i}: {e:?}"))
}

fn verify(r: &FrameReader) {
    // Bound live frame storage. Rayon preserves the order of each indexed batch.
    for base in (0..r.len()).step_by(512) {
        let rows: Vec<_> = (base..(base + 512).min(r.len()))
            .into_par_iter()
            .map_init(Scratch::default, |scratch, i| {
                let f = full(r, i, scratch);
                let n = f.tof_indices.len();
                assert_eq!(f.intensities.len(), n);
                assert_eq!(f.scan_offsets.first(), Some(&0));
                assert_eq!(f.scan_offsets.last(), Some(&n));
                assert!(f.scan_offsets.is_sorted());
                let mut digest = blake3::Hasher::new();
                encode(&f, |b| {
                    digest.update(b);
                });
                format!(
                    "frame\t{i}\t{}\t{}\t{:016x}\t{}\t{n}\t{}",
                    f.index,
                    level(&f),
                    rt(&f).to_bits(),
                    f.scan_offsets.len() - 1,
                    digest.finalize()
                )
            })
            .collect();
        println!("{}", rows.join("\n"));
    }
}

// The filter visits the private header array. Returning false prevents decoding.
// This is traversal only: it does not provide a borrow keyed by physical position.
fn inspect_headers(r: &FrameReader) {
    let ids = Mutex::new(Vec::new());
    let n = r
        .parallel_filter(|f| {
            ids.lock()
                .unwrap()
                .push((f.index, level(f), rt(f).to_bits()));
            false
        })
        .count();
    assert_eq!(n, 0);
    let mut ids = ids.into_inner().unwrap();
    ids.sort_unstable();
    assert_eq!(ids.len(), r.len());
    for (id, ms, t) in ids {
        println!("header\t{id}\t{ms}\t{t:016x}");
    }
}

fn load_events(r: &FrameReader, i: usize, _scratch: &mut Scratch) -> [u64; 3] {
    let mut stats = [0; 3];
    let mut consume = |tof: &[u32], intensity: &[u32]| {
        stats[0] += tof.len() as u64;
        stats[1] += tof.iter().map(|&x| u64::from(x)).sum::<u64>();
        stats[2] += intensity.iter().map(|&x| u64::from(x)).sum::<u64>();
    };
    #[cfg(feature = "stock")]
    {
        let f = r.get(i).unwrap();
        consume(&f.tof_indices, &f.intensities);
    }
    #[cfg(not(feature = "stock"))]
    {
        let f = r.decode_into(i, _scratch).unwrap();
        f.visit_scan_range(0..f.scan_count(), |_, t, x| consume(t, x))
            .unwrap();
    }
    stats
}

fn measure(r: &FrameReader, mode: &str, start: Instant, open: u128) {
    let n = r.len();
    let mut trace: Vec<usize> = (0..n).collect();
    if mode == "random" {
        let mut seed = 492u64;
        for i in (1..n).rev() {
            seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
            trace.swap(i, (seed >> 16) as usize % (i + 1));
        }
        trace.truncate(128);
    }
    let t = Instant::now();
    let mut work = [0; 3];
    let repetitions = if mode == "headers" { 32 } else { 1 };
    if mode == "headers" {
        for _ in 0..repetitions {
            let hits = r
                .parallel_filter(|f| {
                    black_box((f.index, level(f), rt(f), &f.quadrupole_settings));
                    false
                })
                .count();
            assert_eq!(hits, 0);
        }
    } else {
        let add = |a: [u64; 3], b: [u64; 3]| [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
        work = trace
            .par_chunks(16)
            .map_init(Scratch::default, |scratch, chunk| {
                chunk
                    .iter()
                    .fold([0; 3], |acc, &i| add(acc, load_events(r, i, scratch)))
            })
            .reduce(|| [0; 3], add);
    }
    let op = t.elapsed().as_nanos();
    let total = start.elapsed().as_nanos();
    println!(
        "{mode}\t{n}\t{}\t{open}\t{op}\t{total}\t{repetitions}\t{}\t{}\t{}",
        trace.len(),
        work[0],
        work[1],
        work[2]
    );
}

fn main() {
    let args: Vec<_> = std::env::args().collect();
    let mode = args[1].as_str();
    let path = &args[2];
    black_box(rayon::current_num_threads());
    let start = Instant::now();
    #[cfg(feature = "stock")]
    let mut spectra = TDFSpectrumReader::new(path).unwrap();
    #[cfg(feature = "stock")]
    if mode == "calibration" {
        calibration(&spectra);
        return;
    }
    #[cfg(feature = "stock")]
    if mode == "resume" {
        let logical = spectra.len();
        let first = spectra.next().unwrap();
        let physical = spectra.frame_reader().raw_frame_reader();
        let count = physical.len();
        let frame = physical.get(1).unwrap();
        let next = spectra.next().unwrap();
        assert_eq!((first.index(), next.index()), (0, 1));
        assert_eq!(next.id(), spectra.get(1).unwrap().unwrap().id());
        assert_eq!(logical, spectra.len());
        println!(
            "{logical}\t{count}\t{}\t{}\t{}\t{}\t{}",
            frame.index,
            frame.scan_offsets.len() - 1,
            frame.tof_indices.len(),
            first.id(),
            next.id()
        );
        return;
    }
    #[cfg(feature = "stock")]
    let (meta, reader) = {
        let f = spectra.frame_reader();
        (f.raw_metadata(), f.raw_frame_reader())
    };
    #[cfg(not(feature = "stock"))]
    let (meta, reader) = (
        &MetadataReader::new(path).unwrap(),
        &FrameReader::new(path).unwrap(),
    );
    let open = start.elapsed().as_nanos();
    match mode {
        "verify" => {
            metadata(meta, reader);
            verify(reader);
        }
        "inspect" => inspect_headers(reader),
        "sequential" | "random" | "headers" => measure(reader, mode, start, open),
        "dump" => {
            let frame = full(reader, args[3].parse().unwrap(), &mut Scratch::default());
            let mut out = io::stdout().lock();
            encode(&frame, |b| out.write_all(b).unwrap());
        }
        "one" => {
            let frame = full(reader, args[3].parse().unwrap(), &mut Scratch::default());
            println!(
                "{}\t{}\t{}",
                frame.index,
                frame.scan_offsets.len() - 1,
                frame.tof_indices.len()
            );
        }
        _ => panic!("unknown mode"),
    }
}
