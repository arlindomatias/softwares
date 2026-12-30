//! Replaces words in a copy of a Word file, as the window does.
//!
//! cargo run -p nativefy-documents --example word -- in.docx out.docx FROM TO ...

use nativefy_core::Document;
use nativefy_documents::{Opened, open_word, save_word_as};

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let (file, word) = match open_word(args[0].as_ref()).expect("a readable file") {
        Opened::Word(file, word) => (file, word),
        Opened::Text(_, why) => return println!("only imported: {why}"),
    };
    println!("{}", word.summary());
    let (mut document, mut regions) = (Document::new(word.text()), word.regions());
    for pair in args[2..].as_chunks::<2>().0 {
        let before = document.text().to_owned();
        for (at, _) in before.rmatch_indices(&pair[0]) {
            let now = document.text().to_owned();
            let range = at..at + pair[0].len();
            if regions.allow(&now, &range, &pair[1]) {
                let done = document.edit(range, pair[1].as_str()).unwrap();
                assert!(regions.follow(&now, done.changes()));
            } else {
                println!("fixed: {} at {at}", pair[0]);
            }
        }
    }
    let saved = save_word_as(args[1].as_ref(), &word, document.text(), &regions, &file);
    println!("written: {}", saved.expect("a saved file").written);
}
