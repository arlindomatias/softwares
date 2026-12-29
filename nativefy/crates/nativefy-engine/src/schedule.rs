//! Incremental analysis on a worker thread. See docs/ARCHITECTURE.md.
//!
//! The text is cut into blocks at blank lines. No context crosses a block.
//! Findings of a block depend only on its text and prose ranges, so the cache
//! is keyed by those. Edits need no dirty tracking.

use std::collections::HashMap;
use std::ops::Range;
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::sync::{Arc, Condvar, Mutex, MutexGuard, PoisonError};
use std::thread;
use std::time::{Duration, Instant};

use nativefy_core::{DocumentId, Finding, Generation, Proposal, Revision, Snapshot};

use crate::text::Normalized;
use crate::{Analyzer, Dialect, Rigor, Substitution};

/// Time between partial reports of a long pass.
const PROGRESS: Duration = Duration::from_millis(200);

/// Gives the sorted prose ranges of a text. It runs on the worker.
pub type Project = fn(&str) -> Vec<Range<usize>>;

/// A change needs a new generation of the document.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Config {
    pub dialect: Dialect,
    pub terms: Arc<[String]>,
    pub rigor: Rigor,
    /// Rule IDs that report nothing.
    pub disabled: Arc<[String]>,
    pub substitutions: Arc<[Substitution]>,
}

#[derive(Clone)]
pub struct Request {
    pub snapshot: Snapshot,
    pub project: Project,
    /// The byte offset the user looks at. Near blocks come first.
    pub focus: usize,
    pub config: Config,
}

/// What is known about one revision.
#[derive(Clone, Debug)]
pub struct Report {
    pub document: DocumentId,
    pub revision: Revision,
    pub generation: Generation,
    pub outcome: Outcome,
}

#[derive(Clone, Debug)]
pub enum Outcome {
    /// Blocks are still unchecked.
    Partial(Vec<Finding>),
    Complete(Vec<Finding>),
    /// The analyzer panicked. The next request gets a new worker.
    Failed,
}

/// Runs of lines that are not blank, with their line endings.
pub fn blocks(text: &str) -> Vec<Range<usize>> {
    let bytes = text.as_bytes();
    let mut blocks = Vec::new();
    let mut open = None;
    let mut start = 0;
    while start < text.len() {
        let end = bytes[start..]
            .iter()
            .position(|&b| b == b'\n' || b == b'\r')
            .map_or(text.len(), |at| start + at);
        let next = match bytes.get(end) {
            Some(b'\r') if bytes.get(end + 1) == Some(&b'\n') => end + 2,
            Some(_) => end + 1,
            None => end,
        };
        if !text[start..end].trim().is_empty() {
            open.get_or_insert(start);
        } else if let Some(first) = open.take() {
            blocks.push(first..start);
        }
        start = next;
    }
    if let Some(first) = open {
        blocks.push(first..text.len());
    }
    blocks
}

/// The prose of each block that has any.
fn units(text: &str, prose: &[Range<usize>]) -> Vec<Vec<Range<usize>>> {
    let mut first = 0;
    blocks(text)
        .into_iter()
        .filter_map(|block| {
            while prose.get(first).is_some_and(|p| p.end <= block.start) {
                first += 1;
            }
            let parts: Vec<Range<usize>> = prose[first..]
                .iter()
                .take_while(|p| p.start < block.end)
                .map(|p| p.start.max(block.start)..p.end.min(block.end))
                .filter(|p| !p.is_empty())
                .collect();
            (!parts.is_empty()).then_some(parts)
        })
        .collect()
}

/// Unit indices, the one at `focus` first and then by distance.
fn order(units: &[Vec<Range<usize>>], focus: usize) -> Vec<usize> {
    let mut order: Vec<usize> = (0..units.len()).collect();
    order.sort_by_key(|&i| {
        let (start, end) = (units[i][0].start, units[i][units[i].len() - 1].end);
        start.saturating_sub(focus).max(focus.saturating_sub(end))
    });
    order
}

/// The reference for `Incremental`: every block, nothing reused.
pub fn full_pass(analyzer: &mut Analyzer, snapshot: &Snapshot, project: Project) -> Vec<Finding> {
    units(snapshot.text(), &project(snapshot.text()))
        .iter()
        .flat_map(|prose| analyzer.analyze(snapshot, prose))
        .collect()
}

/// Source from the first to the last prose byte, and the prose within it.
type Key = (String, Vec<Range<usize>>);

fn key(text: &str, prose: &[Range<usize>]) -> Key {
    let base = prose[0].start;
    (
        text[base..prose[prose.len() - 1].end].to_owned(),
        prose.iter().map(|p| p.start - base..p.end - base).collect(),
    )
}

/// The substitution whose text ends at `end`, the longest if there are several.
/// It loads nothing, so it may run while the user types.
pub fn substitution_before(
    snapshot: &Snapshot,
    prose: &[Range<usize>],
    end: usize,
    substitutions: &[Substitution],
) -> Option<Proposal> {
    let text = snapshot.text();
    let unit = units(text, prose)
        .into_iter()
        .find(|unit| unit[0].start < end && end <= unit[unit.len() - 1].end)?;
    let base = unit[0].start;
    let source = &text[base..unit[unit.len() - 1].end];
    let (_, masked) = crate::mask(source, &unit);
    let normalized = Normalized::new(&masked.text);
    let (range, lint) =
        crate::substitute(source, &masked, &normalized, &crate::usable(substitutions))
            .into_iter()
            .filter(|(range, _)| base + range.end == end)
            .min_by_key(|(range, _)| range.start)?;
    snapshot
        .propose(base + range.start..end, lint.replacements[0].as_str())
        .ok()
}

/// An analyzer with its block cache. The worker of a `Scheduler` runs one.
pub struct Incremental {
    analyzer: Analyzer,
    applied: Option<(Generation, Config)>,
    /// Ranges are relative to the first prose byte.
    cache: HashMap<Key, Vec<Finding>>,
}

impl Default for Incremental {
    fn default() -> Self {
        Self::new()
    }
}

impl Incremental {
    /// Loads nothing.
    pub fn new() -> Self {
        Self {
            analyzer: Analyzer::new(Dialect::default()),
            applied: None,
            cache: HashMap::new(),
        }
    }

    pub fn is_loaded(&self) -> bool {
        self.analyzer.is_loaded()
    }

    /// The next pass is a full scan.
    pub fn clear(&mut self) {
        self.cache.clear();
    }

    /// Findings of the whole snapshot. `None` if `cancelled` returned true,
    /// which is asked before each block that needs analysis.
    pub fn run(
        &mut self,
        request: &Request,
        cancelled: impl Fn() -> bool,
        mut partial: impl FnMut(Vec<Finding>),
    ) -> Option<Vec<Finding>> {
        let snapshot = &request.snapshot;
        self.configure(snapshot.generation(), &request.config);
        let text = snapshot.text();
        let units = units(text, &(request.project)(text));
        let keys: Vec<Key> = units.iter().map(|prose| key(text, prose)).collect();
        let misses: Vec<usize> = order(&units, request.focus)
            .into_iter()
            .filter(|&i| !self.cache.contains_key(&keys[i]))
            .collect();
        let mut reported: Option<Instant> = None;
        for (done, &i) in misses.iter().enumerate() {
            if cancelled() {
                return None;
            }
            let base = units[i][0].start;
            let mut found = self.analyzer.analyze(snapshot, &units[i]);
            for finding in &mut found {
                finding.range = finding.range.start - base..finding.range.end - base;
            }
            self.cache.insert(keys[i].clone(), found);
            if done + 1 < misses.len() && reported.is_none_or(|at| at.elapsed() >= PROGRESS) {
                partial(self.collect(snapshot, &units, &keys));
                reported = Some(Instant::now());
            }
        }
        let found = self.collect(snapshot, &units, &keys);
        // Only blocks of this text are kept. Equal blocks share one entry.
        let mut used = HashMap::with_capacity(keys.len());
        for key in keys {
            if let Some(found) = self.cache.remove(&key) {
                used.insert(key, found);
            }
        }
        self.cache = used;
        Some(found)
    }

    fn configure(&mut self, generation: Generation, config: &Config) {
        if self
            .applied
            .as_ref()
            .is_some_and(|(g, c)| *g == generation && c == config)
        {
            return;
        }
        self.cache.clear();
        self.analyzer.set_dialect(config.dialect);
        self.analyzer.set_personal_terms(config.terms.iter());
        self.analyzer.set_rigor(config.rigor);
        self.analyzer
            .set_disabled_rules(config.disabled.iter().cloned());
        self.analyzer.set_substitutions(&config.substitutions);
        self.applied = Some((generation, config.clone()));
    }

    /// Cached findings in text order, moved to this snapshot.
    fn collect(
        &self,
        snapshot: &Snapshot,
        units: &[Vec<Range<usize>>],
        keys: &[Key],
    ) -> Vec<Finding> {
        let mut all = Vec::new();
        for (prose, key) in units.iter().zip(keys) {
            let base = prose[0].start;
            for finding in self.cache.get(key).into_iter().flatten() {
                let mut finding = finding.clone();
                finding.document = snapshot.document();
                finding.revision = snapshot.revision();
                finding.generation = snapshot.generation();
                finding.range = finding.range.start + base..finding.range.end + base;
                all.push(finding);
            }
        }
        all
    }
}

struct State {
    /// Only the newest request is kept.
    latest: Option<Request>,
    /// Grows with every call for work. A pass for an older one is stale.
    wanted: u64,
    /// The last one a worker took.
    taken: u64,
    due: Instant,
    paused: bool,
    full: bool,
    stopped: bool,
    debounce: Duration,
}

struct Shared {
    state: Mutex<State>,
    wake: Condvar,
    report: Box<dyn Fn(Report) + Send + Sync>,
}

impl Shared {
    /// Never held during analysis or a report.
    fn lock(&self) -> MutexGuard<'_, State> {
        self.state.lock().unwrap_or_else(PoisonError::into_inner)
    }

    fn stale(&self, job: u64) -> bool {
        let state = self.lock();
        state.wanted != job || state.paused || state.stopped
    }
}

/// Owns the worker. Every call returns at once.
pub struct Scheduler {
    shared: Arc<Shared>,
}

impl Scheduler {
    /// `report` runs on the worker thread and must not block for long.
    pub fn new(debounce: Duration, report: impl Fn(Report) + Send + Sync + 'static) -> Self {
        let shared = Arc::new(Shared {
            state: Mutex::new(State {
                latest: None,
                wanted: 0,
                taken: 0,
                due: Instant::now(),
                paused: false,
                full: false,
                stopped: false,
                debounce,
            }),
            wake: Condvar::new(),
            report: Box::new(report),
        });
        spawn(Arc::clone(&shared));
        Self { shared }
    }

    /// Replaces any waiting or running request. A new revision of the same
    /// document waits for the debounce time. A new document does not.
    pub fn submit(&self, request: Request) {
        let mut state = self.shared.lock();
        let same = state
            .latest
            .as_ref()
            .is_some_and(|last| last.snapshot.document() == request.snapshot.document());
        let wait = if same { state.debounce } else { Duration::ZERO };
        state.due = Instant::now() + wait;
        state.latest = Some(request);
        self.want(state);
    }

    /// Used from the next submission on.
    pub fn set_debounce(&self, debounce: Duration) {
        self.shared.lock().debounce = debounce;
    }

    /// Stops after the current block. Requests are still recorded.
    pub fn pause(&self) {
        self.shared.lock().paused = true;
        self.shared.wake.notify_all();
    }

    pub fn resume(&self) {
        let mut state = self.shared.lock();
        if state.paused {
            state.paused = false;
            state.due = Instant::now();
            self.want(state);
        }
    }

    /// Checks the latest request again, without cache or delay. Ends a pause.
    pub fn full_scan(&self) {
        let mut state = self.shared.lock();
        state.paused = false;
        state.full = true;
        state.due = Instant::now();
        self.want(state);
    }

    fn want(&self, mut state: MutexGuard<'_, State>) {
        state.wanted += 1;
        drop(state);
        self.shared.wake.notify_all();
    }
}

impl Drop for Scheduler {
    /// Does not wait for a block in progress.
    fn drop(&mut self) {
        self.shared.lock().stopped = true;
        self.shared.wake.notify_all();
    }
}

fn spawn(shared: Arc<Shared>) {
    thread::spawn(move || {
        let mut running = None;
        if catch_unwind(AssertUnwindSafe(|| work(&shared, &mut running))).is_err() {
            // Harper may be left half updated, so the whole worker goes.
            spawn(Arc::clone(&shared));
            if let Some((document, revision, generation)) = running {
                (shared.report)(Report {
                    document,
                    revision,
                    generation,
                    outcome: Outcome::Failed,
                });
            }
        }
    });
}

fn work(shared: &Shared, running: &mut Option<(DocumentId, Revision, Generation)>) {
    let mut incremental = Incremental::new();
    loop {
        let (request, job, full) = {
            let mut state = shared.lock();
            loop {
                if state.stopped {
                    return;
                }
                let waiting = !state.paused && state.taken < state.wanted;
                let left = state.due.saturating_duration_since(Instant::now());
                state = match &state.latest {
                    Some(request) if waiting && left.is_zero() => {
                        let request = request.clone();
                        state.taken = state.wanted;
                        break (request, state.wanted, std::mem::take(&mut state.full));
                    }
                    Some(_) if waiting => {
                        shared
                            .wake
                            .wait_timeout(state, left)
                            .unwrap_or_else(PoisonError::into_inner)
                            .0
                    }
                    _ => shared
                        .wake
                        .wait(state)
                        .unwrap_or_else(PoisonError::into_inner),
                };
            }
        };
        let snapshot = &request.snapshot;
        let (document, revision, generation) = (
            snapshot.document(),
            snapshot.revision(),
            snapshot.generation(),
        );
        *running = Some((document, revision, generation));
        let send = |outcome| {
            if !shared.stale(job) {
                (shared.report)(Report {
                    document,
                    revision,
                    generation,
                    outcome,
                });
            }
        };
        if full {
            incremental.clear();
        }
        let done = incremental.run(
            &request,
            || shared.stale(job),
            |found| send(Outcome::Partial(found)),
        );
        if let Some(found) = done {
            send(Outcome::Complete(found));
        }
    }
}

#[cfg(test)]
#[allow(clippy::single_range_in_vec_init)]
mod tests {
    use super::{blocks, order, units};

    #[test]
    fn blank_lines_of_any_kind_separate_blocks() {
        let text = "a\nb\n\nc\r\n \t\r\nd\r\re";
        let found: Vec<&str> = blocks(text).into_iter().map(|b| &text[b]).collect();
        assert_eq!(found, ["a\nb\n", "c\r\n", "d\r", "e"]);
        assert!(blocks("").is_empty());
        assert!(blocks(" \n\r\n\t").is_empty());
    }

    #[test]
    fn prose_is_clipped_to_blocks() {
        let text = "ab\n\ncd\n\nef";
        assert_eq!(
            units(text, &[0..5, 6..10]),
            [vec![0..3], vec![4..5, 6..7], vec![8..10]]
        );
        assert_eq!(units(text, &[8..10]), [vec![8..10]]);
    }

    #[test]
    fn blocks_near_the_focus_come_first() {
        let units = [vec![0..10], vec![20..30], vec![40..50], vec![60..70]];
        assert_eq!(order(&units, 45), [2, 1, 3, 0]);
        assert_eq!(order(&units, 0), [0, 1, 2, 3]);
        assert_eq!(order(&units, 70), [3, 2, 1, 0]);
    }
}
