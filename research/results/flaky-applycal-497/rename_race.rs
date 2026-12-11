// writer: std::fs::write(tmp) + std::fs::rename(tmp, target) in a loop;
// reader: std::fs::read(target) in a loop, counting errors by kind.
use std::collections::HashMap;
use std::time::{Duration, Instant};
fn main() {
    let a: Vec<String> = std::env::args().collect();
    let dir = std::path::PathBuf::from(&a[2]);
    let secs: u64 = a[3].parse().unwrap();
    let target = dir.join("table.f3");
    let t0 = Instant::now();
    if a[1] == "writer" {
        std::fs::create_dir_all(&dir).unwrap();
        let tmp = dir.join("table.f3_tmp");
        let (mut n, mut err) = (0u64, 0u64);
        while t0.elapsed() < Duration::from_secs(secs) {
            std::fs::write(&tmp, vec![b'y'; 3000]).unwrap();
            if let Err(e) = std::fs::rename(&tmp, &target) { err += 1; if err < 3 { eprintln!("{e}"); } }
            n += 1;
        }
        println!("writer renames {n} errors {err}");
    } else {
        let mut errs: HashMap<String, u64> = HashMap::new();
        let mut n = 0u64;
        while t0.elapsed() < Duration::from_secs(secs) {
            if let Err(e) = std::fs::read(&target) { *errs.entry(e.to_string()).or_default() += 1; }
            n += 1;
        }
        println!("reader {n} {errs:?}");
    }
}
