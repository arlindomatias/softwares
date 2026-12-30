//! Prints the built-in dictionary as `word<TAB>common`, for packs/build.py.

use harper_core::spell::{Dictionary, FstDictionary};
use std::io::Write;

fn main() {
    let dictionary = FstDictionary::curated();
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    for word in dictionary.words_iter() {
        let common = dictionary
            .get_word_metadata(word)
            .is_some_and(|meta| meta.common);
        let word: String = word.iter().collect();
        writeln!(out, "{word}\t{}", u8::from(common)).expect("stdout");
    }
}
