//! Benchmark the same 16 race/level views one-by-one and together.
use retail_market::{
    catalog::{Catalog, Wearer},
    dbc,
    intake::MAX_COPPER,
    levels,
    prepared::Prepared,
};
use serde_json::json;
use std::path::Path;

fn main() -> Result<(), String> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [base, root, name, realm, method] = args.as_slice() else {
        panic!("arguments")
    };
    let data = Path::new(base);
    let db = dbc::load(data)?;
    let table = levels::load(data)?;
    let catalog = Catalog::load(Path::new(root), name)?;
    let block = match method.as_str() {
        "single" => 1,
        "shared" => 16,
        _ => return Err("unsupported method".into()),
    };
    let mut cases = Vec::new();
    for wearers in Wearer::SUPPORTED.chunks(block) {
        cases.extend(
            Prepared::load_many(
                &catalog,
                realm.parse().unwrap(),
                MAX_COPPER,
                &db,
                &table,
                wearers,
            )?
            .into_vec(),
        );
    }
    assert_eq!(cases.len(), 16);
    for (i, p) in cases.into_iter().enumerate() {
        assert_eq!(p.wearer().index(), i);
        println!(
            "{}",
            json!({
                "wearer":format!("{:?}",p.wearer()),"race":p.wearer().race(),"level":p.wearer().level(),
                "digest":p.receipt().digest,"rows":p.receipt().rows,"audit":p.audit(),
                "bytes":p.retained_bytes()
            })
        );
    }
    Ok(())
}
