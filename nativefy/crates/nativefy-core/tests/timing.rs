//! Buffer cost at the 50,000 word target. Run in release:
//! `cargo test --release -p nativefy-core --test timing -- --ignored --nocapture`

use std::hint::black_box;
use std::time::Instant;

use nativefy_core::{Document, Protection};

fn median(runs: usize, mut run: impl FnMut()) -> std::time::Duration {
    let mut times: Vec<_> = (0..runs)
        .map(|_| {
            let start = Instant::now();
            run();
            start.elapsed()
        })
        .collect();
    times.sort();
    times[runs / 2]
}

#[test]
#[ignore = "timing"]
fn fifty_thousand_words() {
    let paragraph = "The results of the café study indicates a change. ".repeat(10);
    let text = format!("{paragraph}\r\n\r\n").repeat(556);
    println!(
        "{} words, {} bytes",
        text.split_whitespace().count(),
        text.len()
    );
    let mut document = Document::new(text.clone());
    let middle = text.len() / 2;
    let middle = (middle..).find(|&at| text.is_char_boundary(at)).unwrap();

    let typed = median(101, || {
        let held = document.snapshot();
        document.edit(middle..middle, "x").unwrap();
        black_box(held);
    });
    println!("one keystroke with a live snapshot: {typed:?}");

    document = Document::new(text.clone());
    let whole = median(101, || {
        let mut new = document.text().to_owned();
        new.insert(middle, 'x');
        document.replace_text(&new);
    });
    println!("replace_text with its input copy: {whole:?}");

    let indexed = median(101, || {
        black_box(document.snapshot().offsets().byte(100_000));
    });
    println!("build offset index: {indexed:?}");

    let snapshot = document.snapshot();
    let index = snapshot.offsets();
    let lookups = median(101, || {
        for scalar in 0..10_000 {
            black_box(index.byte(scalar * 27));
        }
    });
    println!("10,000 lookups: {lookups:?}");

    document = Document::new(text.clone());
    let snapshot = document.snapshot();
    let batch: Vec<_> = text
        .match_indices("indicates")
        .map(|(at, word)| snapshot.propose(at..at + word.len(), "indicate").unwrap())
        .collect();
    let protection = Protection::new(&snapshot, Vec::new()).unwrap();
    let start = Instant::now();
    document.apply_all(&batch, &protection).unwrap();
    println!("batch of {}: {:?}", batch.len(), start.elapsed());
    let start = Instant::now();
    document.undo().unwrap();
    println!("undo of it: {:?}", start.elapsed());
    assert_eq!(document.text(), text);
}
