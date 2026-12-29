//! T14 for incremental analysis: submit to complete report, without debounce.
//!
//! cargo run --release -p nativefy-engine --example schedule

use std::io::{BufWriter, stdin, stdout};
use std::ops::Range;
use std::process::Command;
use std::sync::Mutex;
use std::sync::mpsc::{Receiver, channel};
use std::time::{Duration, Instant};

use nativefy_core::Document;
use nativefy_documents::{Kind, project};
use nativefy_engine::{
    Config, ENGINE_ARGUMENT, Options, Outcome, Program, Report, Request, Scheduler, serve,
};

const REPETITIONS: usize = 40;

fn markdown(text: &str) -> Vec<Range<usize>> {
    project(text, Kind::Markdown).prose
}

/// Synthetic prose. Sentences differ so that Harper's cache does not answer.
fn corpus(words: usize, seed: usize, blank: bool) -> String {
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
        // Paragraphs of about ten sentences.
        let paragraph = pick(23) == 0 || pick(9) == 0;
        text.push_str(if paragraph && blank { ".\n\n" } else { ". " });
    }
    text
}

/// Time to the complete report, and to the first one.
fn timed(
    scheduler: &Scheduler,
    reports: &Receiver<Report>,
    document: &Document,
    focus: usize,
) -> (f64, f64) {
    let start = Instant::now();
    scheduler.submit(Request {
        snapshot: document.snapshot(),
        project: markdown,
        focus,
        config: Config::default(),
    });
    let mut first = None;
    loop {
        let report = reports.recv().expect("the worker reports");
        if report.revision != document.revision() {
            continue;
        }
        let now = start.elapsed().as_secs_f64() * 1e3;
        first.get_or_insert(now);
        match report.outcome {
            Outcome::Partial(_) => {}
            Outcome::Complete(found) => {
                std::hint::black_box(found);
                return (now, first.unwrap());
            }
            Outcome::Failed => panic!("analysis failed"),
        }
    }
}

fn summary(name: &str, mut times: Vec<f64>) {
    times.sort_by(f64::total_cmp);
    let at = |p: usize| times[(times.len() * p).div_ceil(100) - 1];
    println!(
        "{name}\t{:.2}\t{:.2}\t{:.2}",
        at(50),
        at(95),
        times[times.len() - 1]
    );
}

/// This program again, as the analyzer.
fn program() -> Command {
    let mut command = Command::new("/proc/self/exe");
    command.arg(ENGINE_ARGUMENT).env_clear();
    command
}

/// With the argument `thread` the analyzer runs in this process.
fn main() {
    let argument = std::env::args().nth(1);
    if argument.as_deref() == Some(ENGINE_ARGUMENT) {
        let output = BufWriter::new(stdout().lock());
        return serve(stdin().lock(), output).expect("the parent speaks the protocol");
    }
    let apart: Option<Program> = (argument.as_deref() != Some("thread")).then_some(program);
    let (sender, reports) = channel();
    let sender = Mutex::new(sender);
    let options = Options::new(Duration::ZERO);
    let scheduler = Scheduler::with(apart, options, move |report| {
        let _ = sender.lock().unwrap().send(report);
    });
    println!("case\tp50_ms\tp95_ms\tmax_ms");
    let (load, _) = timed(&scheduler, &reports, &Document::new("Ready."), 0);
    println!("load with one word, one run\t{load:.0}");
    for blank in [true, false] {
        let shape = if blank { "paragraphs" } else { "one block" };
        for words in [100, 1_000, 10_000, 50_000] {
            let (mut warm, mut first, mut edited, mut bytes) = (vec![], vec![], vec![], 0);
            let mut document = Document::new("");
            for i in 0..REPETITIONS {
                // New text and a new document: nothing is cached or debounced.
                document = Document::new(corpus(words, 1 + i * 7919 + words, blank));
                bytes = document.text().len();
                let (all, one) = timed(&scheduler, &reports, &document, bytes / 2);
                warm.push(all);
                first.push(one);
            }
            for i in 0..REPETITIONS {
                let text = document.text();
                let at = text[..text.len() / 2].rfind(". ").map_or(0, |at| at + 2);
                let word = ["Now ", "Then ", "Also ", "Here "][i % 4];
                document.edit(at..at, word).unwrap();
                edited.push(timed(&scheduler, &reports, &document, at).0);
            }
            println!("{words} words, {shape}, {bytes} bytes");
            summary("  warm new text, complete", warm);
            summary("  warm new text, first report", first);
            summary("  edited paragraph, complete", edited);
        }
    }
}
