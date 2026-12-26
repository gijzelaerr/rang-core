// SPDX-License-Identifier: MIT
//! See research/fft-layout-411.md for the frozen protocol.
use std::env;
use std::fs::File;
use std::io;

fn main() -> io::Result<()> {
    let mut args = env::args_os().skip(1);
    let mut smoke = false;
    let mut bits = None;
    while let Some(arg) = args.next() {
        match arg.to_str() {
            Some("--bench") => {} // Passed by Cargo to a custom harness.
            Some("--smoke") => smoke = true,
            Some("--bits") => bits = args.next(),
            _ => panic!("expected [--smoke] --bits FILE"),
        }
    }
    let file = File::create_new(bits.expect("give a fresh --bits FILE for comparison"))?;
    fft_layout::run(smoke, file)
}
