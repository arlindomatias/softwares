//! Prints every alert on real prose. Each input line is `id<TAB>text`.
//!
//! cargo run --release -p nativefy-engine --example prose -- us prose.tsv > alerts.tsv
//! A third argument names a language pack.

use nativefy_core::Document;
use nativefy_engine::{Analyzer, Dialect};

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let dialect = match args[0].as_str() {
        "us" => Dialect::American,
        "gb" => Dialect::British,
        other => panic!("dialect {other}"),
    };
    let mut analyzer = Analyzer::new(dialect);
    if let Some(pack) = args.get(2) {
        let words = std::fs::read_to_string(pack).expect("pack");
        analyzer.set_packs(&[words.into()].into());
    }
    for line in std::fs::read_to_string(&args[1]).expect("prose").lines() {
        let (id, text) = line.split_once('\t').expect("id and text");
        let document = Document::new(text);
        let whole = 0..text.len();
        for f in analyzer.analyze(&document.snapshot(), std::slice::from_ref(&whole)) {
            println!(
                "{id}\t{}\t{}\t{}\t{}\t{}\t{:?}\t{:?}",
                f.rule,
                f.range.start,
                f.range.end,
                f.expected,
                f.replacements.join("|"),
                f.category,
                f.confidence
            );
        }
    }
}
