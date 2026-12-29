//! What the window knows about the findings of its document.

use std::time::Duration;

use iced::Task;
use iced::futures::channel::mpsc;
use nativefy_core::{Document, DocumentId, Finding, Generation, Revision, Transaction};
use nativefy_documents::Kind;
use nativefy_engine::{Config, Dialect, Outcome, Project, Report, Request, Scheduler};
use nativefy_settings::{Dirs, Preferences, PreferencesStore, TermStore};

use super::Message;

#[derive(Clone, Copy, Debug, Default, PartialEq)]
enum State {
    #[default]
    Checking,
    Done,
    Failed,
}

/// The one analysis thread, shared by both views.
#[derive(Default)]
pub struct Worker {
    scheduler: Option<Scheduler>,
    /// Quiet time after an edit before it is checked.
    delay: Duration,
    config: Config,
}

/// What is known about one document.
#[derive(Default)]
pub struct Analysis {
    submitted: Option<(DocumentId, Revision, Generation, Kind)>,
    /// Of the current revision, in text order. While checking they are what
    /// is left of the last result, or the blocks done so far.
    pub findings: Vec<Finding>,
    state: State,
    paused: bool,
    /// The findings come from a report for this revision.
    current: bool,
    /// The selected finding.
    active: Option<usize>,
    /// Ignored for this session, moved along with every edit.
    ignored: Vec<Finding>,
    /// Submit again: the worker may have moved on to the other view.
    resend: bool,
}

/// The same alert at the same place.
fn same(a: &Finding, b: &Finding) -> bool {
    a.range == b.range
        && a.rule == b.rule
        && a.expected == b.expected
        && a.replacements == b.replacements
}

/// Whether an ignored range still holds the same whole word.
fn intact(text: &str, finding: &Finding) -> bool {
    let word = |c: Option<char>| c.is_some_and(char::is_alphanumeric);
    let Some(found) = text.get(finding.range.clone()) else {
        return false;
    };
    found == finding.expected
        && !(word(found.chars().next()) && word(text[..finding.range.start].chars().next_back()))
        && !(word(found.chars().next_back()) && word(text[finding.range.end..].chars().next()))
}

/// The dialect and personal terms of the user, and what went wrong.
pub fn config(dirs: &Dirs, preferences: &PreferencesStore) -> (Config, Option<String>) {
    let dialect = match preferences.preferences().dialect {
        nativefy_settings::Dialect::EnUs => Dialect::American,
        nativefy_settings::Dialect::EnGb => Dialect::British,
    };
    // Starting with defaults writes nothing.
    let (mut listed, mut problem) = (Vec::new(), None);
    if TermStore::exists(&dirs.data) {
        let store = TermStore::open(&dirs.data);
        problem = store.problem();
        match store.list() {
            Ok(terms) => listed = terms,
            Err(error) => problem = Some(error),
        }
    }
    let config = Config {
        dialect,
        terms: listed.into(),
    };
    (config, problem.map(|p| p.to_string()))
}

fn plain(text: &str) -> Vec<std::ops::Range<usize>> {
    nativefy_documents::project(text, Kind::Text).prose
}

fn markdown(text: &str) -> Vec<std::ops::Range<usize>> {
    nativefy_documents::project(text, Kind::Markdown).prose
}

impl Worker {
    pub fn new(preferences: &Preferences, config: Config) -> Self {
        Self {
            scheduler: None,
            delay: Duration::from_millis(preferences.analysis_delay_ms.into()),
            config,
        }
    }

    /// Starts the worker. The task delivers its reports and waits otherwise.
    pub fn start(&mut self) -> Task<Message> {
        let (sender, receiver) = mpsc::unbounded();
        self.scheduler = Some(Scheduler::new(self.delay, move |report| {
            // Nothing to do if the window is gone.
            let _ = sender.unbounded_send(report);
        }));
        Task::run(receiver, Message::Analyzed)
    }

    pub fn config(&self) -> &Config {
        &self.config
    }

    /// The caller must advance the generation of every document.
    pub fn set_config(&mut self, config: Config) {
        self.config = config;
    }

    pub fn set_delay(&mut self, milliseconds: u32) {
        self.delay = Duration::from_millis(milliseconds.into());
        if let Some(scheduler) = &self.scheduler {
            scheduler.set_debounce(self.delay);
        }
    }

    pub fn set_paused(&self, paused: bool) {
        if let Some(scheduler) = &self.scheduler {
            if paused {
                scheduler.pause();
            } else {
                scheduler.resume();
            }
        }
    }

    /// Checks the last submitted text again, without cache. Ends a pause.
    pub fn full_scan(&self) {
        if let Some(scheduler) = &self.scheduler {
            scheduler.full_scan();
        }
    }
}

impl Analysis {
    /// Submit on the next call of `follow`, unless the result is complete.
    pub fn resume_view(&mut self) {
        self.resend = self.state != State::Done;
    }

    /// Call after every update. Submits only when something changed.
    /// `focus` is asked only then.
    pub fn follow(
        &mut self,
        worker: &Worker,
        document: &Document,
        kind: Kind,
        focus: impl FnOnce() -> usize,
    ) {
        let key = (
            document.id(),
            document.revision(),
            document.generation(),
            kind,
        );
        if !std::mem::take(&mut self.resend) && self.submitted == Some(key) {
            return;
        }
        if self
            .submitted
            .is_none_or(|old| old.0 != key.0 || old.2 != key.2 || old.3 != kind)
        {
            self.findings.clear();
            self.active = None;
        }
        if self.submitted.is_none_or(|old| old.0 != key.0) {
            self.ignored.clear();
        }
        self.submitted = Some(key);
        self.state = State::Checking;
        self.current = false;
        if let Some(scheduler) = &worker.scheduler {
            let project: Project = match kind {
                Kind::Text => plain,
                Kind::Markdown => markdown,
            };
            scheduler.submit(Request {
                snapshot: document.snapshot(),
                project,
                focus: focus(),
                config: worker.config.clone(),
            });
        }
    }

    /// Moves the findings across an edit and drops those it touched.
    /// `text` is the text after it.
    pub fn rebase(&mut self, done: &Transaction, text: &str) {
        if done.changes().is_empty() {
            return;
        }
        let active = self.active_finding().and_then(|finding| {
            let range = done.rebase(finding)?;
            Some((range, finding.rule.clone()))
        });
        self.current = false;
        self.findings.retain_mut(|finding| {
            let Some(range) = done.rebase(finding) else {
                return false;
            };
            finding.range = range;
            finding.revision = done.after();
            true
        });
        self.active = active.and_then(|(range, rule)| {
            self.findings
                .iter()
                .position(|f| f.range == range && f.rule == rule)
        });
        // Unlike a finding, an ignore survives typing right next to it.
        self.ignored.retain_mut(|finding| {
            let mut range = finding.range.clone();
            let (mut added, mut removed) = (0, 0);
            for change in done.changes() {
                if change.range.end <= range.start {
                    added += change.inserted.len();
                    removed += change.removed.len();
                } else if change.range.start < range.end {
                    return false;
                }
            }
            range = range.start + added - removed..range.end + added - removed;
            finding.range = range;
            intact(text, finding)
        });
    }

    /// Reports for another revision are dropped.
    pub fn report(&mut self, report: Report) {
        let current = self
            .submitted
            .is_some_and(|(document, revision, generation, _)| {
                (document, revision, generation)
                    == (report.document, report.revision, report.generation)
            });
        if !current {
            return;
        }
        let (state, mut found) = match report.outcome {
            // Findings of blocks not checked yet are missing.
            Outcome::Partial(found) => (State::Checking, found),
            Outcome::Complete(found) => (State::Done, found),
            Outcome::Failed => {
                self.state = State::Failed;
                return;
            }
        };
        self.state = state;
        self.current = true;
        found.retain(|new| !self.ignored.iter().any(|old| same(old, new)));
        let active = self.active_finding().map(|old| {
            found
                .iter()
                .position(|new| new.range == old.range && new.rule == old.rule)
        });
        self.findings = found;
        self.active = active.flatten();
    }

    pub fn current(&self) -> bool {
        self.current
    }

    pub fn active(&self) -> Option<usize> {
        self.active
    }

    pub fn active_finding(&self) -> Option<&Finding> {
        self.findings.get(self.active?)
    }

    pub fn select(&mut self, index: Option<usize>) {
        self.active = index.filter(|&i| i < self.findings.len());
    }

    /// Hides the active finding until the document is replaced.
    pub fn ignore(&mut self) {
        if let Some(index) = self.active.take() {
            self.ignored.push(self.findings.remove(index));
        }
    }

    pub fn done(&self) -> bool {
        !self.paused && self.state == State::Done
    }

    /// A report is still to come.
    pub fn checking(&self) -> bool {
        !self.paused && self.state == State::Checking
    }

    pub fn paused(&self) -> bool {
        self.paused
    }

    pub fn set_paused(&mut self, paused: bool) {
        self.paused = paused;
    }

    /// The whole text is about to be checked again.
    pub fn check_all(&mut self) {
        self.paused = false;
        self.state = State::Checking;
        self.resend = true;
    }

    pub fn status(&self) -> String {
        let status = match (self.paused, self.state, self.findings.len()) {
            (true, ..) => "Checking paused.".into(),
            (_, State::Checking, _) => "Checking…".into(),
            (_, State::Failed, _) => "Checking failed. Press F7 to try again.".into(),
            (_, State::Done, 0) => "No issues found.".into(),
            (_, State::Done, 1) => "1 possible issue found.".into(),
            (_, State::Done, n) => format!("{n} possible issues found."),
        };
        match self.ignored.len() {
            0 => status,
            n => format!("{status} {n} ignored."),
        }
    }
}
