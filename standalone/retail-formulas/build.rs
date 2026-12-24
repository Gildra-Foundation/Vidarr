use std::{env, path::Path, process::Command};
fn main() {
    println!("cargo:rerun-if-changed=data");
    println!("cargo:rerun-if-changed=compile.py");
    println!("cargo:rerun-if-changed=caster_data.py");
    println!("cargo:rerun-if-changed=specialization_data.py");
    println!("cargo:rerun-if-changed=apl.tsv");
    println!("cargo:rerun-if-changed=stock_compile.py");
    println!("cargo:rerun-if-changed=stock_items.py");
    println!("cargo:rerun-if-changed=rating_data.py");
    println!("cargo:rerun-if-changed=source.py");
    let out = Path::new(&env::var_os("OUT_DIR").unwrap()).join("tables.rs");
    assert!(Command::new("python3")
        .arg("compile.py")
        .arg(out)
        .status()
        .expect("Python 3 required for table generation")
        .success());
}
