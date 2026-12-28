//! Memory and time of the adapter in one fresh process. Linux only.
//!
//! cargo run --release -p nativefy-engine --example memory -- 1000

use std::time::Instant;

use nativefy_core::Document;
use nativefy_engine::{Analyzer, Dialect};

/// Proportional and resident set size in decimal MB.
fn memory() -> (f64, f64) {
    let rollup = std::fs::read_to_string("/proc/self/smaps_rollup").expect("Linux");
    let field = |name: &str| {
        let line = rollup.lines().find(|l| l.starts_with(name)).expect(name);
        let kib: f64 = line.split_whitespace().nth(1).unwrap().parse().unwrap();
        kib * 1024.0 / 1e6
    };
    (field("Pss:"), field("Rss:"))
}

fn step(name: &str, millis: Option<f64>) {
    let (pss, rss) = memory();
    let millis = millis.map_or(String::new(), |ms| format!("{ms:.1}"));
    println!("{name}\t{pss:.1}\t{rss:.1}\t{millis}");
}

/// Synthetic prose. Sentences differ so that Harper's cache does not answer.
fn corpus(words: usize, seed: usize) -> String {
    const SUBJECTS: [&str; 8] = [
        "The team",
        "Our laboratory",
        "The patient",
        "A reviewer",
        "This method",
        "The model",
        "Each sample",
        "The committee",
    ];
    const VERBS: [&str; 8] = [
        "measured",
        "reported",
        "compared",
        "reviewed",
        "described",
        "tested",
        "recorded",
        "analyzed",
    ];
    const OBJECTS: [&str; 8] = [
        "the response",
        "a small cohort",
        "the colour of each dish",
        "protein expression",
        "the final results",
        "an unusual signal",
        "the control group",
        "several outcomes",
    ];
    const TAILS: [&str; 8] = [
        "during the second week",
        "with great care",
        "before the meeting",
        "at room temperature",
        "in a a separate run",
        "and then stopped",
        "for later study",
        "without any delay",
    ];
    let mut text = String::new();
    let (mut count, mut n) = (0, seed);
    while count < words {
        n = n.wrapping_mul(1_103_515_245).wrapping_add(12_345) % (1 << 31);
        let pick = |shift: usize| (n >> shift) % 8;
        let mut sentence = format!(
            "{} {} {} {}",
            SUBJECTS[pick(3)],
            VERBS[pick(7)],
            OBJECTS[pick(11)],
            TAILS[pick(15)]
        );
        // One misspelling in about eight sentences.
        if pick(19) == 0 {
            sentence.push_str(" as we recieve it");
        }
        count += sentence.split_whitespace().count();
        text.push_str(&sentence);
        text.push_str(if pick(23) == 0 { ".\n\n" } else { ". " });
    }
    text
}

fn analyze(analyzer: &mut Analyzer, text: String) -> f64 {
    let document = Document::new(text);
    let whole = 0..document.text().len();
    let snapshot = document.snapshot();
    let start = Instant::now();
    std::hint::black_box(analyzer.analyze(&snapshot, std::slice::from_ref(&whole)));
    start.elapsed().as_secs_f64() * 1e3
}

fn main() {
    let words: usize = std::env::args()
        .nth(1)
        .map_or(1000, |n| n.parse().expect("a word count"));
    println!("step\tpss_mb\trss_mb\tms");
    let mut analyzer = Analyzer::new(Dialect::American);
    step("before_load", None);
    let load = analyze(&mut analyzer, "Ready.".to_owned());
    step("loaded", Some(load));
    let first = analyze(&mut analyzer, corpus(words, 1));
    step("first_text", Some(first));
    let warm = analyze(&mut analyzer, corpus(words, 2));
    step("warm_new_text", Some(warm));
    let cached = analyze(&mut analyzer, corpus(words, 2));
    step("warm_same_text", Some(cached));
    analyzer.release();
    step("released", None);
    analyzer.set_dialect(Dialect::British);
    let reload = analyze(&mut analyzer, "Ready.".to_owned());
    step("switched_loaded", Some(reload));
    let british = analyze(&mut analyzer, corpus(words, 2));
    step("switched_text", Some(british));
}
