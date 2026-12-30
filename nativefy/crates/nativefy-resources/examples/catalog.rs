//! Checks a folder that is about to be published, as the program would, and
//! installs its packs in a data folder.
//!
//! cargo run -p nativefy-resources --example catalog -- FOLDER PUBLIC_KEY APP_VERSION DATA

use std::fs;
use std::path::Path;

use nativefy_resources::{Catalog, PublicKey, Store};

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let folder = Path::new(&args[0]);
    let key = PublicKey::from_base64(&args[1]).expect("a public key");
    let bytes = fs::read(folder.join("catalog.toml")).expect("the catalog");
    let signature = fs::read_to_string(folder.join("catalog.toml.minisig")).expect("a signature");
    let catalog = Catalog::verify(&bytes, &signature, &[key]).expect("a sound catalog");
    let app = args[2].clone().try_into().expect("a version");
    let mut store = Store::open(Path::new(&args[3]), app);
    store.accept(&catalog).expect("not older");
    for pack in &catalog.packs {
        let words = fs::read(folder.join(&pack.file)).expect("the pack");
        store.install(pack, words).expect("a sound pack");
        let count = store.load(&pack.id).expect("it loads").lines().count();
        println!("{} {}: {count} words", pack.id, pack.version);
    }
}
