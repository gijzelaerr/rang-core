//! Reader R of research/msv4-image.md section 5 (prototype, out of tree):
//! reads GeMClean's input variables of one partition of a store with zarrs
//! in GeMClean's row chunks, chunk-aligned along time (the last decoded
//! block of each variable kept), and assembles row-major cells, pads
//! dropped. Prints the read seconds as JSON.
use num_complex::Complex32;
use std::sync::Arc;
use std::time::Instant;
use zarrs::array::Array;
use zarrs::array::ArraySubset;
use zarrs::filesystem::FilesystemStore;

struct Block<T> {
    t0: u64,
    t1: u64,
    data: Vec<T>,
}

fn main() {
    let a: Vec<String> = std::env::args().collect();
    let (store, part, data_var, weight_var) = (&a[1], &a[2], &a[3], &a[4]);
    let step: u64 = a[5].parse().unwrap();
    let started = Instant::now();
    let fs = Arc::new(FilesystemStore::new(store).unwrap());
    let open = |v: &str| Array::open(fs.clone(), &format!("/{part}/{v}")).unwrap();
    let vis = open(data_var);
    let flag = open("FLAG");
    let wgt = open(weight_var);
    let uvw = open("UVW");
    let shape = vis.shape().to_vec();
    let (nt, nb, nf, nc) = (shape[0], shape[1], shape[2], shape[3]);
    let cells = (nf * nc) as usize;
    let rows_total = nt * nb;
    // Chunk extent along time of each variable.
    let ct = |arr: &Array<FilesystemStore>| -> u64 {
        arr.chunk_grid().chunk_shape(&vec![0; arr.dimensionality()]).unwrap().unwrap()[0].get()
    };
    let (ct_v, ct_f, ct_w, ct_u) = (ct(&vis), ct(&flag), ct(&wgt), ct(&uvw));
    let flag_u8 = flag.data_type().to_string().contains("uint8");
    fn get<T: zarrs::array::ElementOwned + Clone>(
        arr: &Array<FilesystemStore>, cache: &mut Option<Block<T>>, ct: u64, nt: u64, t: u64,
    ) -> u64 {
        let c = t / ct;
        let (t0, t1) = (c * ct, ((c + 1) * ct).min(nt));
        if cache.as_ref().map_or(true, |b| b.t0 != t0) {
            let mut start = vec![0u64; arr.dimensionality()];
            let mut size = arr.shape().to_vec();
            start[0] = t0;
            size[0] = t1 - t0;
            let sub = ArraySubset::new_with_start_shape(start, size).unwrap();
            let data: Vec<T> = arr.retrieve_array_subset::<Vec<T>>(&sub).unwrap();
            *cache = Some(Block { t0, t1, data });
        }
        t0
    }
    let mut cv: Option<Block<Complex32>> = None;
    let mut cf_b: Option<Block<bool>> = None;
    let mut cf_u: Option<Block<u8>> = None;
    let mut cw: Option<Block<f32>> = None;
    let mut cu: Option<Block<f64>> = None;
    let (mut out_v, mut out_f, mut out_w, mut out_u): (Vec<Complex32>, Vec<u8>, Vec<f32>, Vec<f64>) =
        (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    let mut checksum = 0.0f64;
    let mut rows_read = 0u64;
    let mut start = 0u64;
    while start < rows_total {
        let count = step.min(rows_total - start);
        out_v.clear(); out_f.clear(); out_w.clear(); out_u.clear();
        for r in start..start + count {
            let (t, b) = (r / nb, r % nb);
            let t0 = get(&uvw, &mut cu, ct_u, nt, t);
            let ub = cu.as_ref().unwrap();
            let ui = (((t - t0) * nb + b) * 3) as usize;
            let u = &ub.data[ui..ui + 3];
            let t0v = get(&vis, &mut cv, ct_v, nt, t);
            let vb = cv.as_ref().unwrap();
            let vi = (((t - t0v) * nb + b) as usize) * cells;
            let v = &vb.data[vi..vi + cells];
            // A pad: UVW and VISIBILITY all NaN (rang.msv4's rule).
            if u.iter().all(|x| x.is_nan()) && v.iter().all(|x| x.re.is_nan() || x.im.is_nan()) {
                continue;
            }
            out_u.extend_from_slice(u);
            out_v.extend_from_slice(v);
            if flag_u8 {
                let t0f = get(&flag, &mut cf_u, ct_f, nt, t);
                let fb = cf_u.as_ref().unwrap();
                let fi = (((t - t0f) * nb + b) as usize) * cells;
                out_f.extend_from_slice(&fb.data[fi..fi + cells]);
            } else {
                let t0f = get(&flag, &mut cf_b, ct_f, nt, t);
                let fb = cf_b.as_ref().unwrap();
                let fi = (((t - t0f) * nb + b) as usize) * cells;
                out_f.extend(fb.data[fi..fi + cells].iter().map(|&x| x as u8));
            }
            let t0w = get(&wgt, &mut cw, ct_w, nt, t);
            let wb = cw.as_ref().unwrap();
            let wi = (((t - t0w) * nb + b) as usize) * cells;
            out_w.extend_from_slice(&wb.data[wi..wi + cells]);
            rows_read += 1;
        }
        checksum += out_w.iter().map(|&w| w as f64).sum::<f64>() + out_f.len() as f64;
        start += count;
    }
    let _ = (cv.map(|b| b.t1), cf_b.map(|b| b.t1), cf_u.map(|b| b.t1), cw.map(|b| b.t1));
    println!(
        "{}",
        serde_json::json!({"reader": "R zarrs 0.23.14", "store": store, "rows": rows_read,
            "step": step, "seconds": started.elapsed().as_secs_f64(), "checksum": checksum,
            "time_chunks": [ct_v, ct_f, ct_w, ct_u]})
    );
}
