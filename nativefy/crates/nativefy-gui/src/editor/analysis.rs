//! What the window knows about the findings of its document.

use std::ops::Range;
use std::sync::Arc;
use std::time::Duration;

use iced::Task;
use iced::futures::channel::mpsc;
use nativefy_core::{Document, DocumentId, Finding, Generation, Revision, Transaction};
use nativefy_documents::Kind;
use nativefy_engine::{
    Config, Dialect, Options, Outcome, Program, Project, Report, Request, Rigor, Scheduler,
    Substitution,
};
use nativefy_settings::{Dirs, Preferences, PreferencesStore, Release, TermStore};

use super::Message;
use super::annotate::Label;
use super::review::label;

#[derive(Clone, Copy, Debug, Default, PartialEq)]
enum State {
    #[default]
    Checking,
    Done,
    Failed,
}

/// The shortest wait after an edit while saving power.
const SAVING_DELAY: Duration = Duration::from_millis(1500);

/// The one analysis thread, shared by both views.
pub struct Worker {
    scheduler: Option<Scheduler>,
    options: Options,
    config: Config,
}

/// What is known about one document.
#[derive(Default)]
pub struct Analysis {
    submitted: Option<(DocumentId, Revision, Generation, Kind)>,
    /// Of the current revision, in text order. While checking they are what
    /// is left of the last result, or the blocks done so far.
    pub findings: Vec<Finding>,
    /// The only kind shown in that document.
    only: Option<(DocumentId, Label)>,
    /// Findings of the other kinds, kept in step.
    others: Vec<Finding>,
    state: State,
    paused: bool,
    /// The findings come from a report for this revision.
    current: bool,
    /// The selected finding.
    active: Option<usize>,
    /// Ignored for this session, moved along with every edit.
    ignored: Vec<Finding>,
    /// Rules and texts ignored in the whole document.
    ignored_all: Vec<(String, String)>,
    /// How many findings those hid.
    hidden: usize,
    /// Texts whose autocorrection was undone, moved along with every edit.
    kept: Vec<(Range<usize>, String)>,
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

/// The same alert anywhere in the document.
fn alike((rule, expected): &(String, String), finding: &Finding) -> bool {
    *rule == finding.rule && *expected == finding.expected
}

/// Whether a range still holds the same whole word.
fn intact(text: &str, range: &Range<usize>, expected: &str) -> bool {
    let word = |c: Option<char>| c.is_some_and(char::is_alphanumeric);
    let Some(found) = text.get(range.clone()) else {
        return false;
    };
    found == expected
        && !(word(found.chars().next()) && word(text[..range.start].chars().next_back()))
        && !(word(found.chars().next_back()) && word(text[range.end..].chars().next()))
}

/// Moves a range across an edit. False if the edit changed it.
/// Unlike a finding, it survives typing right next to it.
fn follows(range: &mut Range<usize>, expected: &str, done: &Transaction, text: &str) -> bool {
    let (mut added, mut removed) = (0, 0);
    for change in done.changes() {
        if change.range.end <= range.start {
            added += change.inserted.len();
            removed += change.removed.len();
        } else if change.range.start < range.end {
            return false;
        }
    }
    *range = range.start + added - removed..range.end + added - removed;
    intact(text, range, expected)
}

/// How the user wants the text checked.
pub fn checks(preferences: &Preferences, terms: Arc<[String]>) -> Config {
    Config {
        dialect: match preferences.dialect {
            nativefy_settings::Dialect::EnUs => Dialect::American,
            nativefy_settings::Dialect::EnGb => Dialect::British,
        },
        terms,
        rigor: match preferences.rigor {
            nativefy_settings::Rigor::Conservative => Rigor::Conservative,
            nativefy_settings::Rigor::Balanced => Rigor::Balanced,
            nativefy_settings::Rigor::Strict => Rigor::Strict,
        },
        disabled: preferences.disabled_rules.clone().into(),
        substitutions: preferences
            .substitutions
            .iter()
            .cloned()
            .map(|(from, to)| Substitution { from, to })
            .collect(),
        packs: Arc::default(),
    }
}

/// How the user wants time and memory spent. Saving power means fewer passes
/// and reports. It keeps the analyzer as long, since loading costs more.
fn options(preferences: &Preferences) -> Options {
    let delay = Duration::from_millis(preferences.analysis_delay_ms.into());
    Options {
        debounce: if preferences.power_saving {
            delay.max(SAVING_DELAY)
        } else {
            delay
        },
        idle: match preferences.release {
            Release::AtOnce => Some(Duration::ZERO),
            Release::OneMinute => Some(Duration::from_secs(60)),
            Release::FiveMinutes => Some(Duration::from_secs(300)),
            Release::Never => None,
        },
        partial: !preferences.power_saving,
    }
}

/// The checks and personal terms of the user, and what went wrong.
pub fn config(dirs: &Dirs, preferences: &PreferencesStore) -> (Config, Option<String>) {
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
    let config = checks(preferences.preferences(), listed.into());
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
            options: options(preferences),
            config,
        }
    }

    /// Starts the worker. The task delivers its reports and waits otherwise.
    /// `program` runs the analyzer in a child process.
    pub fn start(&mut self, program: Option<Program>) -> Task<Message> {
        let (sender, receiver) = mpsc::unbounded();
        self.scheduler = Some(Scheduler::with(program, self.options, move |report| {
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

    pub fn set_options(&mut self, preferences: &Preferences) {
        self.options = options(preferences);
        if let Some(scheduler) = &self.scheduler {
            scheduler.set_options(self.options);
        }
    }

    /// Gives the analyzer back now, unless the user wants it kept.
    pub fn release(&self) {
        if let (Some(scheduler), Some(_)) = (&self.scheduler, self.options.idle) {
            scheduler.release();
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
            self.others.clear();
            self.active = None;
        }
        if self.submitted.is_none_or(|old| old.0 != key.0) {
            self.ignored.clear();
            self.ignored_all.clear();
            self.hidden = 0;
            self.kept.clear();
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
        let follows_edit = |finding: &mut Finding| {
            let Some(range) = done.rebase(finding) else {
                return false;
            };
            finding.range = range;
            finding.revision = done.after();
            true
        };
        self.findings.retain_mut(follows_edit);
        self.others.retain_mut(follows_edit);
        self.active = active.and_then(|(range, rule)| {
            self.findings
                .iter()
                .position(|f| f.range == range && f.rule == rule)
        });
        self.ignored
            .retain_mut(|finding| follows(&mut finding.range, &finding.expected, done, text));
        self.kept
            .retain_mut(|(range, expected)| follows(range, expected, done, text));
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
        let before = found.len();
        found.retain(|new| !self.ignored_all.iter().any(|old| alike(old, new)));
        self.hidden = before - found.len();
        self.others.clear();
        if let Some(only) = self.only() {
            (found, self.others) = found.into_iter().partition(|new| label(new) == only);
        }
        let active = self.active_finding().map(|old| {
            found
                .iter()
                .position(|new| new.range == old.range && new.rule == old.rule)
        });
        self.findings = found;
        self.active = active.flatten();
    }

    /// Shows one kind of issue in this document.
    pub fn show_only(&mut self, document: DocumentId, kind: Label) {
        self.only = Some((document, kind));
    }

    pub fn only(&self) -> Option<Label> {
        let (document, kind) = self.only?;
        (self.submitted?.0 == document).then_some(kind)
    }

    pub fn show_all(&mut self) {
        let active = self.active_finding().cloned();
        self.only = None;
        self.findings.append(&mut self.others);
        self.findings
            .sort_by_key(|finding| (finding.range.start, finding.range.end));
        self.active = active.and_then(|old| self.findings.iter().position(|new| same(&old, new)));
    }

    /// Findings of every kind.
    pub fn total(&self) -> usize {
        self.findings.len() + self.others.len()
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

    /// Hides every finding like the active one until the document is replaced.
    pub fn ignore_all(&mut self) {
        let Some(active) = self.active_finding() else {
            return;
        };
        let pattern = (active.rule.clone(), active.expected.clone());
        let before = self.findings.len();
        self.findings.retain(|finding| !alike(&pattern, finding));
        self.hidden += before - self.findings.len();
        self.ignored_all.push(pattern);
        self.active = None;
    }

    /// Autocorrect leaves this text alone until it is edited.
    pub fn keep(&mut self, range: Range<usize>, expected: String) {
        self.kept.push((range, expected));
    }

    pub fn is_kept(&self, range: &Range<usize>) -> bool {
        self.kept.iter().any(|(kept, _)| kept == range)
    }

    /// The findings Fix all may apply, in text order. Those that overlap each
    /// other need a decision, so they are left out.
    pub fn safe(&self) -> Vec<&Finding> {
        let safe: Vec<&Finding> = self
            .findings
            .iter()
            .filter(|finding| !finding.manual_only)
            .collect();
        let mut end = 0;
        let mut alone = Vec::new();
        for (i, finding) in safe.iter().enumerate() {
            let next = safe.get(i + 1).map_or(usize::MAX, |next| next.range.start);
            if end <= finding.range.start && finding.range.end <= next {
                alone.push(*finding);
            }
            end = end.max(finding.range.end);
        }
        alone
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
            (_, State::Failed, _) => "Checking failed. Check all tries again.".into(),
            (_, State::Done, 0) => "No issues found.".into(),
            (_, State::Done, 1) => "1 possible issue found.".into(),
            (_, State::Done, n) => format!("{n} possible issues found."),
        };
        let status = match self.only() {
            Some(kind) if self.done() => format!(
                "{}: {status} {} of other kinds.",
                kind.name(),
                self.others.len()
            ),
            _ => status,
        };
        match self.ignored.len() + self.hidden {
            0 => status,
            n => format!("{status} {n} ignored."),
        }
    }
}
