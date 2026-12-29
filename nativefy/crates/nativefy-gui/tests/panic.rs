//! The panic hook in real child processes. No test harness, so that one
//! child panics on its true main thread.

#[path = "../src/panic.rs"]
mod panic;

use std::process::{Command, Output};
use std::sync::mpsc;
use std::time::Duration;

use nativefy_core::Document;
use nativefy_engine::{Config, Outcome, Request, Scheduler};

const MARKER: &str = "Zqxpanicmarkerzq";
const CHILD: &str = "NATIVEFY_PANIC_CHILD";

/// Fails with the text in the panic message, as a dependency might.
fn fail(text: &str) -> Vec<std::ops::Range<usize>> {
    panic!("synthetic failure in {text}")
}

fn manuscript() -> String {
    format!("A sentence with {MARKER}.")
}

fn on_the_worker() {
    let (sender, receiver) = mpsc::channel();
    let scheduler = Scheduler::new(Duration::ZERO, move |report| {
        let _ = sender.send(report.outcome);
    });
    scheduler.submit(Request {
        snapshot: Document::new(manuscript()).snapshot(),
        project: fail,
        focus: 0,
        config: Config::default(),
    });
    let outcome = receiver.recv_timeout(Duration::from_secs(60)).unwrap();
    assert!(matches!(outcome, Outcome::Failed));
}

fn run(program: &str, envs: &[(&str, &str)]) -> Output {
    Command::new(program)
        .env_clear()
        .envs(envs.iter().copied())
        .output()
        .unwrap()
}

fn output(mode: &str) -> (Output, String) {
    let program = std::env::current_exe().unwrap();
    let found = run(
        program.to_str().unwrap(),
        &[(CHILD, mode), ("RUST_BACKTRACE", "1")],
    );
    let all = [found.stdout.as_slice(), &found.stderr].concat();
    let all = String::from_utf8_lossy(&all).into_owned();
    (found, all)
}

fn main() {
    if let Ok(mode) = std::env::var(CHILD) {
        if mode != "unprotected" {
            panic::install();
        }
        match mode.as_str() {
            "worker" => on_the_worker(),
            _ => drop(fail(&manuscript())),
        }
        return;
    }

    // Without the hook the text leaks, so the checks below can fail.
    let (_, all) = output("unprotected");
    assert!(all.contains(MARKER), "{all}");

    for mode in ["main", "worker"] {
        let (found, all) = output(mode);
        assert_eq!(found.status.success(), mode == "worker", "{all}");
        assert!(!all.contains(MARKER), "{all}");
        let line = all
            .strip_prefix("nativefy: panic at panic.rs:")
            .expect(&all);
        assert!(line.trim_end().parse::<u32>().is_ok(), "{all}");
        println!("test panic on the {mode} thread ... ok");
    }

    // The application itself installs the hook. With no display it panics.
    let home = std::env::temp_dir().join("nativefy-no-display");
    let found = run(
        env!("CARGO_BIN_EXE_nativefy"),
        &[
            ("HOME", home.to_str().unwrap()),
            // Never the real session, which may hold a running instance.
            ("DBUS_SESSION_BUS_ADDRESS", "unix:path=/nonexistent/bus"),
        ],
    );
    let error = String::from_utf8_lossy(&found.stderr);
    assert!(!found.status.success());
    assert!(
        error.lines().all(|line| line.starts_with("nativefy: ")) && !error.is_empty(),
        "{error}"
    );
    println!("test application without a display ... ok");
}
