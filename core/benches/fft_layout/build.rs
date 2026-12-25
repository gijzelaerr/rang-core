// SPDX-License-Identifier: MIT
//! Compile the checkout's private FFT passes with local, in-module callers.
//! Only the copies under Cargo's OUT_DIR get the extra items.

use std::fs::{self, OpenOptions};
use std::io::{self, Write};
use std::path::Path;

fn copy_tree(src: &Path, dst: &Path) -> io::Result<()> {
    fs::create_dir_all(dst)?;
    for file in fs::read_dir(src)? {
        let file = file?;
        let to = dst.join(file.file_name());
        if file.file_type()?.is_dir() {
            copy_tree(&file.path(), &to)?;
        } else if file.path().extension().is_some_and(|ext| ext == "rs") {
            fs::copy(file.path(), to)?;
        }
    }
    Ok(())
}

fn main() -> io::Result<()> {
    let out = std::path::PathBuf::from(std::env::var_os("OUT_DIR").unwrap());
    let src = out.join("core/src");
    println!(r#"cargo:rustc-check-cfg=cfg(feature, values("gpu"))"#);
    println!("cargo:rerun-if-changed=../../src");
    copy_tree(Path::new("../../src"), &src)?;
    // Preserve the relative include in the simulation module.
    let antenna = "data/meerkat.itrf.txt";
    println!("cargo:rerun-if-changed=../../../{antenna}");
    fs::create_dir_all(out.join("data"))?;
    fs::copy(format!("../../../{antenna}"), out.join(antenna))?;

    for (file, item) in [
        (
            "wgridder.rs",
            r#"include!(concat!(env!("CARGO_MANIFEST_DIR"), "/grid.rs"));"#,
        ),
        (
            "gemclean/convolver_body.rs",
            r#"include!(concat!(env!("CARGO_MANIFEST_DIR"), "/convolver.rs"));"#,
        ),
        ("gemclean.rs", "pub(crate) use conv64::bench_convolver;"),
    ] {
        writeln!(
            OpenOptions::new().append(true).open(src.join(file))?,
            "\n{item}"
        )?;
    }
    fs::write(
        out.join("modules.rs"),
        "#[path = \"core/src/lib.rs\"] mod production;",
    )
}
