//! T02 for incremental analysis: convergence, staleness and recovery.

use std::ops::Range;
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::mpsc::{Receiver, Sender, channel};
use std::time::{Duration, Instant};

use nativefy_core::{Document, Finding};
use nativefy_documents::{Kind, project};
use nativefy_engine::{
    Analyzer, Config, Dialect, Incremental, Outcome, Project, Report, Request, Scheduler, blocks,
    full_pass,
};
use proptest::collection::vec;
use proptest::prelude::*;
use proptest::sample::select;
use proptest::test_runner::{Config as Cases, TestRunner};

fn plain(text: &str) -> Vec<Range<usize>> {
    project(text, Kind::Text).prose
}

fn markdown(text: &str) -> Vec<Range<usize>> {
    project(text, Kind::Markdown).prose
}

fn request(document: &Document, project: Project, focus: usize) -> Request {
    Request {
        snapshot: document.snapshot(),
        project,
        focus,
        config: Config::default(),
    }
}

fn run(incremental: &mut Incremental, request: &Request) -> Vec<Finding> {
    incremental.run(request, || false, |_| {}).unwrap()
}

fn words(findings: &[Finding]) -> Vec<&str> {
    findings.iter().map(|f| f.expected.as_str()).collect()
}

/// Weighted towards what moves sentence, block, fence and code boundaries.
const PIECES: &[&str] = &[
    "The results indicates a change. ",
    "She go home",
    "teh ",
    "a apple",
    "the the ",
    "We recieve data",
    "it is more better",
    "colour ",
    "word",
    "affect",
    "flat ",
    "had had",
    "12 ",
    "mg ",
    " ",
    "  ",
    ". ",
    ".",
    ", ",
    "? ",
    "!",
    "\"",
    "'",
    "(",
    ")",
    "`",
    "``",
    "```",
    "```\n",
    "~~~\n",
    "\n",
    "\n",
    "\n\n",
    "\n\n",
    "\r\n",
    "\r\n\r\n",
    "\r",
    "\t",
    "    ",
    "# ",
    "- ",
    "> ",
    "| ",
    "---\n",
    "<code>",
    "</code>",
    "<!--",
    "-->",
    "[link](",
    "http://x.org/a_b",
    "me@x.org",
    "😀",
    "👨‍👩‍👧",
    "e\u{301}",
    "\u{301}",
    "Caf\u{e9} ",
];

#[derive(Clone, Debug)]
enum Op {
    Insert(usize, &'static str),
    Delete(usize, usize),
    Paste(usize, usize, Vec<&'static str>),
    Undo,
    Redo,
}

fn op() -> impl Strategy<Value = Op> {
    let at = 0..10_000usize;
    prop_oneof![
        6 => (at.clone(), select(PIECES)).prop_map(|(at, p)| Op::Insert(at, p)),
        3 => (at.clone(), 1..12usize).prop_map(|(at, n)| Op::Delete(at, n)),
        2 => (at, 0..30usize, vec(select(PIECES), 1..8))
            .prop_map(|(at, n, p)| Op::Paste(at, n, p)),
        1 => Just(Op::Undo),
        1 => Just(Op::Redo),
    ]
}

fn boundary(text: &str, at: usize) -> usize {
    let mut at = at % (text.len() + 1);
    while !text.is_char_boundary(at) {
        at -= 1;
    }
    at
}

fn apply(document: &mut Document, op: &Op) {
    let text = document.text();
    match op {
        Op::Insert(at, piece) => {
            let at = boundary(text, *at);
            document.edit(at..at, *piece).unwrap();
        }
        Op::Delete(at, count) => {
            let start = boundary(text, *at);
            let end = text[start..]
                .char_indices()
                .nth(*count)
                .map_or(text.len(), |(i, _)| start + i);
            document.edit(start..end, "").unwrap();
        }
        Op::Paste(at, length, pieces) => {
            let start = boundary(text, *at);
            let end = boundary(&text[start..], *length) + start;
            document.edit(start..end, pieces.concat()).unwrap();
        }
        Op::Undo => {
            document.undo();
        }
        Op::Redo => {
            document.redo();
        }
    }
}

#[derive(Clone, Debug)]
struct Trace {
    markdown: bool,
    start: Vec<&'static str>,
    /// Each edit, and how many blocks its pass may analyze before it is
    /// cancelled. `None` lets it finish.
    edits: Vec<(Op, Option<usize>)>,
    focus: usize,
}

fn trace() -> impl Strategy<Value = Trace> {
    let cut = prop_oneof![3 => Just(None), 1 => (0..3usize).prop_map(Some)];
    (
        any::<bool>(),
        vec(select(PIECES), 0..60),
        vec((op(), cut), 1..14),
        0..2_000usize,
    )
        .prop_map(|(markdown, start, edits, focus)| Trace {
            markdown,
            start,
            edits,
            focus,
        })
}

/// NATIVEFY_CASES raises the count.
fn cases(default: u32) -> TestRunner {
    let cases = std::env::var("NATIVEFY_CASES")
        .ok()
        .and_then(|n| n.parse().ok())
        .unwrap_or(default);
    TestRunner::new(Cases {
        cases,
        failure_persistence: None,
        ..Cases::default()
    })
}

/// The incremental findings equal a fresh full pass after random edits, some
/// of them analyzed only in part.
#[test]
fn incremental_findings_converge_to_a_full_pass() {
    let incremental = std::cell::RefCell::new(Incremental::new());
    let reference = std::cell::RefCell::new(Analyzer::new(Dialect::default()));
    let compared = std::cell::Cell::new(0);
    cases(32)
        .run(&trace(), |trace| {
            let project: Project = if trace.markdown { markdown } else { plain };
            let mut document = Document::new(trace.start.concat());
            let incremental = &mut *incremental.borrow_mut();
            let reference = &mut *reference.borrow_mut();
            run(incremental, &request(&document, project, trace.focus));
            let last = trace.edits.len() - 1;
            for (i, (op, cut)) in trace.edits.iter().enumerate() {
                apply(&mut document, op);
                let request = request(&document, project, trace.focus);
                let left = std::cell::Cell::new(cut.filter(|_| i < last));
                let found = incremental.run(
                    &request,
                    || match left.get() {
                        Some(0) => true,
                        Some(n) => {
                            left.set(Some(n - 1));
                            false
                        }
                        None => false,
                    },
                    |_| {},
                );
                if let Some(found) = found {
                    let full = full_pass(reference, &request.snapshot, project);
                    compared.set(compared.get() + full.len());
                    prop_assert_eq!(found, full, "text {:?}", document.text());
                }
            }
            Ok(())
        })
        .unwrap();
    assert!(compared.get() > 100, "the traces produced few findings");
}

const SENTENCES: &[&str] = &[
    "The results indicates a change.",
    "She go home every day",
    "we saw teh cell.",
    "It is a apple, and the the end.",
    "They was here.",
    "This is more better then that one.",
    "The colour did not changed.",
    "A heading",
    "Why it depend of dose?",
    "Me and him has went there.",
];

/// The block rule: cutting at blank lines gives what one call over the whole
/// text gives. Left out, because one call reads across blank lines there:
/// backticks, quotes, units after a number, and CR, which hides the paragraph
/// break from Harper.
#[test]
fn blocks_agree_with_one_call_over_the_text() {
    let analyzer = std::cell::RefCell::new(Analyzer::new(Dialect::default()));
    let paragraph = vec(select(SENTENCES), 1..5);
    let separator = select(vec![" ", "\n"]);
    let text = vec((paragraph, separator), 1..6);
    cases(32)
        .run(&text, |paragraphs| {
            let text: Vec<String> = paragraphs
                .iter()
                .map(|(sentences, separator)| sentences.join(separator))
                .collect();
            let text = text.join("\n\n");
            prop_assert_eq!(blocks(&text).len(), paragraphs.len());
            let snapshot = Document::new(text.clone()).snapshot();
            let analyzer = &mut *analyzer.borrow_mut();
            let whole = analyzer.analyze(&snapshot, &plain(&text));
            let by_block = full_pass(analyzer, &snapshot, plain);
            prop_assert_eq!(by_block, whole, "text {:?}", text);
            Ok(())
        })
        .unwrap();
}

/// A difference on purpose: the number of one paragraph does not make the
/// first word of the next one a unit.
#[test]
fn a_block_does_not_read_the_previous_one() {
    let text = "Levels was 12\n\nmg of it were given. The results indicates a change.";
    let snapshot = Document::new(text).snapshot();
    let mut analyzer = Analyzer::new(Dialect::default());
    assert!(analyzer.analyze(&snapshot, &plain(text)).is_empty());
    assert_eq!(words(&full_pass(&mut analyzer, &snapshot, plain)), ["mg"]);
}

#[test]
fn a_fence_edit_updates_the_blocks_it_covers() {
    let mut incremental = Incremental::new();
    let mut document = Document::new("Intro.\n\nSee teh cell.\n\nThen teh end.\n");
    let request_now = |d: &Document| request(d, markdown, 0);
    assert_eq!(
        words(&run(&mut incremental, &request_now(&document))),
        ["teh", "teh"]
    );
    document.edit(8..8, "```\n").unwrap();
    assert_eq!(
        words(&run(&mut incremental, &request_now(&document))),
        [""; 0]
    );
    document.undo();
    assert_eq!(
        words(&run(&mut incremental, &request_now(&document))),
        ["teh", "teh"]
    );
}

#[test]
fn dialect_and_terms_invalidate_the_cache() {
    let mut incremental = Incremental::new();
    let mut document = Document::new("The colour of the zorvex.");
    let mut now = request(&document, plain, 0);
    assert_eq!(words(&run(&mut incremental, &now)), ["colour", "zorvex"]);

    document.advance_generation();
    now = request(&document, plain, 0);
    now.config.terms = ["zorvex".to_owned()].into();
    let found = run(&mut incremental, &now);
    assert_eq!(words(&found), ["colour"]);
    assert_eq!(found[0].generation, document.generation());

    document.advance_generation();
    now = request(&document, plain, 0);
    now.config.dialect = Dialect::British;
    assert_eq!(words(&run(&mut incremental, &now)), ["zorvex"]);
}

#[test]
fn an_empty_document_does_not_load_the_rules() {
    let mut incremental = Incremental::new();
    for text in ["", " \n\n\t", "```\nteh\n```\n"] {
        let document = Document::new(text);
        assert!(run(&mut incremental, &request(&document, markdown, 0)).is_empty());
    }
    assert!(!incremental.is_loaded());
}

#[test]
fn the_block_at_the_focus_is_reported_first() {
    let text = "We saw teh.\n\nThey was here.\n\nIt is a apple.\n";
    let document = Document::new(text);
    let mut first = None;
    let found = Incremental::new()
        .run(
            &request(&document, plain, text.len()),
            || false,
            |partial| {
                first.get_or_insert(partial);
            },
        )
        .unwrap();
    let first = first.unwrap();
    assert!(!first.is_empty());
    assert!(
        first
            .iter()
            .all(|f| f.range.start > text.find("It").unwrap() - 1)
    );
    assert!(found.len() > first.len());
}

const WAIT: Duration = Duration::from_secs(120);

fn scheduler(debounce: Duration) -> (Scheduler, Receiver<Report>) {
    let (sender, receiver) = channel();
    let sender = Mutex::new(sender);
    let scheduler = Scheduler::new(debounce, move |report| {
        let _ = sender.lock().unwrap().send(report);
    });
    (scheduler, receiver)
}

/// The worker stops inside its first report until the test releases it.
fn held_scheduler() -> (Scheduler, Receiver<Report>, Sender<()>) {
    let (sender, receiver) = channel();
    let (release, held) = channel::<()>();
    let gate = Mutex::new((sender, held, true));
    let scheduler = Scheduler::new(Duration::ZERO, move |report| {
        let mut gate = gate.lock().unwrap();
        let _ = gate.0.send(report);
        if std::mem::take(&mut gate.2) {
            let _ = gate.1.recv_timeout(WAIT);
        }
    });
    (scheduler, receiver, release)
}

fn complete(report: Report) -> Vec<Finding> {
    match report.outcome {
        Outcome::Complete(found) => found,
        other => panic!("not complete: {other:?}"),
    }
}

fn quiet(reports: &Receiver<Report>) {
    let next = reports.recv_timeout(Duration::from_millis(500));
    assert!(next.is_err(), "unexpected {next:?}");
}

const BLOCKS: &str = "We saw teh.\n\nThey was here.\n\nIt is a apple.\n";

#[test]
fn a_new_request_cancels_the_running_pass() {
    let (scheduler, reports, release) = held_scheduler();
    let mut document = Document::new(BLOCKS);
    scheduler.submit(request(&document, plain, 0));
    let first = reports.recv_timeout(WAIT).unwrap();
    assert!(matches!(first.outcome, Outcome::Partial(_)));

    // The worker is busy. This returns at once.
    document.edit(0..0, "New teh. ").unwrap();
    scheduler.submit(request(&document, plain, 0));
    release.send(()).unwrap();
    loop {
        let report = reports.recv_timeout(WAIT).unwrap();
        assert_eq!(report.revision, document.revision(), "stale report");
        if let Outcome::Complete(found) = report.outcome {
            let mut analyzer = Analyzer::new(Dialect::default());
            assert_eq!(found, full_pass(&mut analyzer, &document.snapshot(), plain));
            break;
        }
    }
    quiet(&reports);
}

static COUNTED: AtomicUsize = AtomicUsize::new(0);

fn counted(text: &str) -> Vec<Range<usize>> {
    COUNTED.fetch_add(1, Ordering::SeqCst);
    plain(text)
}

#[test]
fn pause_stops_the_pass_and_resume_finishes_it() {
    let (scheduler, reports, release) = held_scheduler();
    let mut document = Document::new(BLOCKS);
    scheduler.submit(request(&document, counted, 0));
    reports.recv_timeout(WAIT).unwrap();
    scheduler.pause();
    release.send(()).unwrap();
    quiet(&reports);

    document.edit(0..0, "A teh. ").unwrap();
    let projected = COUNTED.load(Ordering::SeqCst);
    scheduler.submit(request(&document, counted, 0));
    quiet(&reports);
    assert_eq!(
        COUNTED.load(Ordering::SeqCst),
        projected,
        "work while paused"
    );

    scheduler.resume();
    // The paused pass checked one block only, so this one has parts too.
    let first = reports.recv_timeout(WAIT).unwrap();
    assert!(matches!(first.outcome, Outcome::Partial(_)), "{first:?}");
    let found = loop {
        let report = reports.recv_timeout(WAIT).unwrap();
        assert_eq!(report.revision, document.revision());
        if let Outcome::Complete(found) = report.outcome {
            break found;
        }
    };
    assert_eq!(found.len(), 4);
}

static PROJECTED: AtomicBool = AtomicBool::new(false);

fn observed(text: &str) -> Vec<Range<usize>> {
    PROJECTED.store(true, Ordering::SeqCst);
    plain(text)
}

/// A full scan drops the cache, so the analyzer runs again for each block.
#[test]
fn full_scan_checks_again_and_ends_a_pause() {
    let (scheduler, reports) = scheduler(Duration::ZERO);
    let document = Document::new(BLOCKS);
    scheduler.submit(request(&document, observed, 0));
    let first = loop {
        let report = reports.recv_timeout(WAIT).unwrap();
        if let Outcome::Complete(found) = report.outcome {
            break found;
        }
    };
    scheduler.pause();
    PROJECTED.store(false, Ordering::SeqCst);
    scheduler.full_scan();
    // A partial report proves that blocks were analyzed again.
    let report = reports.recv_timeout(WAIT).unwrap();
    assert!(matches!(report.outcome, Outcome::Partial(_)), "{report:?}");
    let again = loop {
        if let Outcome::Complete(found) = reports.recv_timeout(WAIT).unwrap().outcome {
            break found;
        }
    };
    assert!(PROJECTED.load(Ordering::SeqCst));
    assert_eq!(again, first);
}

#[test]
fn rapid_submissions_are_debounced_to_the_last() {
    let (scheduler, reports) = scheduler(Duration::from_secs(1));
    let mut document = Document::new("");
    scheduler.submit(request(&document, plain, 0));
    assert!(complete(reports.recv_timeout(WAIT).unwrap()).is_empty());
    let mut start = Instant::now();
    for c in ["t", "e", "h"] {
        start = Instant::now();
        let end = document.text().len();
        document.edit(end..end, c).unwrap();
        scheduler.submit(request(&document, plain, 0));
    }
    let report = reports.recv_timeout(WAIT).unwrap();
    assert!(start.elapsed() >= Duration::from_secs(1), "not debounced");
    assert_eq!(report.revision, document.revision());
    assert_eq!(words(&complete(report)), ["teh"]);
    quiet(&reports);
}

static GATE: Mutex<Option<(Sender<()>, Receiver<()>)>> = Mutex::new(None);

/// Holds the worker inside the projection while the gate is set.
fn gated(text: &str) -> Vec<Range<usize>> {
    let gate = GATE.lock().unwrap().take();
    if let Some((entered, release)) = gate {
        entered.send(()).unwrap();
        release.recv_timeout(WAIT).unwrap();
    }
    plain(text)
}

/// The held pass has nothing left to analyze, so it cannot be cancelled.
#[test]
fn a_finished_pass_is_not_reported_when_it_is_stale() {
    let (scheduler, reports) = scheduler(Duration::ZERO);
    let mut document = Document::new("We saw teh.");
    scheduler.submit(request(&document, gated, 0));
    complete(reports.recv_timeout(WAIT).unwrap());

    let (entered, inside) = channel();
    let (release, held) = channel();
    *GATE.lock().unwrap() = Some((entered, held));
    scheduler.submit(request(&document, gated, 0));
    inside.recv_timeout(WAIT).unwrap();
    document.edit(0..0, "Now ").unwrap();
    scheduler.submit(request(&document, gated, 0));
    release.send(()).unwrap();

    let report = reports.recv_timeout(WAIT).unwrap();
    assert_eq!(report.revision, document.revision(), "stale report");
}

fn without_teh(text: &str) -> Vec<Range<usize>> {
    let at = text.find("teh").unwrap();
    vec![0..at, at + 3..text.len()]
}

/// As after Save As changes plain text into Markdown.
#[test]
fn new_prose_ranges_of_the_same_text_are_checked() {
    let mut incremental = Incremental::new();
    let document = Document::new("We saw teh cell.");
    let found = run(&mut incremental, &request(&document, plain, 0));
    assert_eq!(words(&found), ["teh"]);
    let found = run(&mut incremental, &request(&document, without_teh, 0));
    assert_eq!(words(&found), [""; 0]);
}

/// Splits a character, so the analyzer panics.
fn broken(text: &str) -> Vec<Range<usize>> {
    std::iter::once(1..text.len()).collect()
}

#[test]
fn a_panic_is_reported_and_a_new_worker_takes_over() {
    let (scheduler, reports) = scheduler(Duration::ZERO);
    let document = Document::new("é teh.");
    scheduler.submit(request(&document, broken, 0));
    let report = reports.recv_timeout(WAIT).unwrap();
    assert!(matches!(report.outcome, Outcome::Failed));
    assert_eq!(report.revision, document.revision());
    // Not retried on its own.
    quiet(&reports);

    scheduler.submit(request(&document, plain, 0));
    let found = complete(reports.recv_timeout(WAIT).unwrap());
    assert!(words(&found).contains(&"teh"));
    assert_eq!(document.text(), "é teh.");
}

#[test]
fn submit_does_not_wait_for_analysis() {
    let (scheduler, reports, release) = held_scheduler();
    let document = Document::new(BLOCKS);
    scheduler.submit(request(&document, plain, 0));
    reports.recv_timeout(WAIT).unwrap();
    let start = Instant::now();
    for _ in 0..1_000 {
        scheduler.submit(request(&document, plain, 0));
    }
    scheduler.pause();
    drop(scheduler);
    assert!(start.elapsed() < Duration::from_secs(1));
    release.send(()).unwrap();
}
