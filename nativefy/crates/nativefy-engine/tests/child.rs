//! The analyzer in a child process gives the same findings and goes away.

use std::ops::Range;
use std::process::Command;
use std::sync::Mutex;
use std::sync::mpsc::{Receiver, channel};
use std::time::{Duration, Instant};

use nativefy_core::{Document, Finding};
use nativefy_documents::{Kind, project};
use nativefy_engine::{
    Config, Dialect, ENGINE_ARGUMENT, Incremental, Options, Outcome, Report, Request, Rigor,
    Scheduler, Stop, Substitution, serve,
};

const WAIT: Duration = Duration::from_secs(120);
const TEXT: &str = "We saw teh `teh` cell in colour. \u{1F600} Cafe\u{301} teh.\r\n\r\n\
    They was here wt.\n\nIt is a apple and a [teh](teh) link.\n\n\u{301}teh\n";

fn markdown(text: &str) -> Vec<Range<usize>> {
    project(text, Kind::Markdown).prose
}

fn program() -> Command {
    let mut command = Command::new("/proc/self/exe");
    command.arg(ENGINE_ARGUMENT).env_clear();
    command
}

fn missing() -> Command {
    Command::new("/nonexistent/nativefy")
}

fn exits() -> Command {
    Command::new("/bin/true")
}

fn request(document: &Document, config: &Config) -> Request {
    Request {
        snapshot: document.snapshot(),
        project: markdown,
        focus: 0,
        config: config.clone(),
    }
}

fn run(incremental: &mut Incremental, request: &Request) -> Result<Vec<Finding>, Stop> {
    incremental.run(request, || false, |_| {})
}

/// Children of this process, by any of its threads.
fn children() -> Vec<String> {
    std::fs::read_dir("/proc/self/task")
        .unwrap()
        .filter_map(|task| std::fs::read_to_string(task.ok()?.path().join("children")).ok())
        .flat_map(|list| {
            list.split_whitespace()
                .map(str::to_owned)
                .collect::<Vec<_>>()
        })
        .collect()
}

fn gone_within(wait: Duration) -> bool {
    let start = Instant::now();
    while start.elapsed() < wait {
        if children().is_empty() {
            return true;
        }
        std::thread::sleep(Duration::from_millis(20));
    }
    false
}

fn the_findings_are_the_same() {
    let mut document = Document::new(TEXT);
    let (mut child, mut local) = (Incremental::in_child(program), Incremental::new());
    assert!(!child.is_loaded() && children().is_empty());
    let mut configs = vec![Config::default()];
    configs.push(Config {
        dialect: Dialect::British,
        terms: ["teh".to_owned()].into(),
        rigor: Rigor::Strict,
        disabled: ["AnA".to_owned()].into(),
        substitutions: [Substitution {
            from: "wt".into(),
            to: "wild type".into(),
        }]
        .into(),
        packs: ["They\ncolour\n".into()].into(),
    });
    let mut counts = Vec::new();
    for config in &configs {
        document.advance_generation();
        let request = request(&document, config);
        let found = run(&mut child, &request).unwrap();
        assert_eq!(found, run(&mut local, &request).unwrap());
        counts.push(found.len());
    }
    assert!(counts[0] > 3 && counts[0] != counts[1], "{counts:?}");

    // The cache outlives the child, and new text starts another.
    child.release();
    assert!(!child.is_loaded() && children().is_empty());
    let same = request(&document, &configs[1]);
    assert_eq!(run(&mut child, &same), run(&mut local, &same));
    assert!(!child.is_loaded());
    document.edit(0..0, "Newly wt. ").unwrap();
    let edited = request(&document, &configs[1]);
    assert_eq!(run(&mut child, &edited), run(&mut local, &edited));
    assert!(child.is_loaded());
}

fn a_dead_child_is_a_failure_and_the_next_one_works() {
    let document = Document::new(TEXT);
    let request = request(&document, &Config::default());
    for broken in [missing, exits] {
        let mut incremental = Incremental::in_child(broken);
        assert_eq!(run(&mut incremental, &request), Err(Stop::Failed));
        assert!(!incremental.is_loaded());
    }

    let mut incremental = Incremental::in_child(program);
    run(&mut incremental, &request).unwrap();
    let killed = Command::new("kill")
        .args(["-9", &children()[0]])
        .status()
        .unwrap();
    assert!(killed.success());
    incremental.clear();
    assert_eq!(run(&mut incremental, &request), Err(Stop::Failed));
    assert!(!run(&mut incremental, &request).unwrap().is_empty());
}

fn scheduler(idle: Option<Duration>, partial: bool) -> (Scheduler, Receiver<Report>) {
    let (sender, receiver) = channel();
    let sender = Mutex::new(sender);
    let options = Options {
        debounce: Duration::ZERO,
        idle,
        partial,
    };
    let scheduler = Scheduler::with(Some(program), options, move |report| {
        let _ = sender.lock().unwrap().send(report);
    });
    (scheduler, receiver)
}

fn complete(reports: &Receiver<Report>) -> usize {
    match reports.recv_timeout(WAIT).unwrap().outcome {
        Outcome::Complete(found) => found.len(),
        other => panic!("not complete: {other:?}"),
    }
}

fn an_idle_child_is_released_and_comes_back() {
    let (scheduler, reports) = scheduler(Some(Duration::from_millis(1500)), false);
    let mut document = Document::new(TEXT);
    scheduler.submit(request(&document, &Config::default()));
    let first = complete(&reports);
    assert_eq!(children().len(), 1);
    std::thread::sleep(Duration::from_millis(500));
    assert_eq!(children().len(), 1, "released too early");
    assert!(gone_within(Duration::from_secs(5)));

    document.edit(0..0, "And teh. ").unwrap();
    scheduler.submit(request(&document, &Config::default()));
    assert_eq!(complete(&reports), first + 1);

    // Released at once, with work or without.
    scheduler.set_options(Options::new(Duration::ZERO));
    std::thread::sleep(Duration::from_secs(2));
    assert_eq!(children().len(), 1, "kept warm");
    scheduler.release();
    assert!(gone_within(Duration::from_secs(5)));
    scheduler.submit(request(&document, &Config::default()));
    scheduler.release();
    assert!(gone_within(Duration::from_secs(5)));
    while reports.try_recv().is_ok() {}
    scheduler.full_scan();
    let next = reports.recv_timeout(Duration::from_millis(500));
    assert!(next.is_err(), "nothing is left to check");
    scheduler.submit(request(&document, &Config::default()));
    while !matches!(
        reports.recv_timeout(WAIT).unwrap().outcome,
        Outcome::Complete(_)
    ) {}
    drop(scheduler);
    assert!(gone_within(Duration::from_secs(5)));
}

fn main() {
    if std::env::args().nth(1).as_deref() == Some(ENGINE_ARGUMENT) {
        serve(std::io::stdin().lock(), std::io::stdout().lock()).unwrap();
        return;
    }
    the_findings_are_the_same();
    println!("test the_findings_are_the_same ... ok");
    a_dead_child_is_a_failure_and_the_next_one_works();
    println!("test a_dead_child_is_a_failure_and_the_next_one_works ... ok");
    an_idle_child_is_released_and_comes_back();
    println!("test an_idle_child_is_released_and_comes_back ... ok");
}
