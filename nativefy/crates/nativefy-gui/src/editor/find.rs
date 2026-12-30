//! Find and replace in the visible text, with regular expressions.

use std::collections::HashMap;
use std::ops::Range;
use std::time::{Duration, Instant};

use iced::widget::operation;
use iced::widget::text_editor::{Action, Cursor, Motion};
use iced::widget::{Space, button, column, row, scrollable, text, text_input};
use iced::{Element, Fill, Task};
use nativefy_core::{Document, DocumentId, Proposal, Protection, Revision, Snapshot};
use nativefy_documents::{MAX_BYTES, is_separator};
use regex::{NoExpand, Regex, RegexBuilder};

use super::keys::Command;
use super::review::{PANEL_WIDTH, change, plural};
use super::{Editor, Message, caret, position, too_large_notice};

const FIND_ID: &str = "find";
const WITH_ID: &str = "with";
/// The engine is linear in the text, and this bounds the other factor.
const PATTERN_LIMIT: usize = 1024 * 1024;
/// A search that takes longer stops and says so.
const SEARCH_TIME: Duration = Duration::from_millis(300);
/// Different changes listed in the preview.
const PREVIEW: usize = 200;

/// What a result belongs to.
#[derive(Clone, Debug, PartialEq)]
struct Query {
    document: DocumentId,
    revision: Revision,
    pattern: String,
    regex: bool,
    case: bool,
}

#[derive(Default)]
pub struct Find {
    pub open: bool,
    replace: bool,
    pattern: String,
    with: String,
    regex: bool,
    case: bool,
    searched: Option<Query>,
    compiled: Option<Regex>,
    pub matches: Vec<Range<usize>>,
    pub current: Option<usize>,
    /// Why there is no result, or what is missing in it.
    problem: Option<&'static str>,
    complete: bool,
    /// What Replace all would change, while its preview is open.
    preview: Option<Vec<(String, usize)>>,
}

fn compile(pattern: &str, regex: bool, case: bool) -> Result<Regex, &'static str> {
    let source = if regex {
        pattern.to_owned()
    } else {
        regex::escape(pattern)
    };
    RegexBuilder::new(&source)
        .case_insensitive(!case)
        .multi_line(true)
        .crlf(true)
        .size_limit(PATTERN_LIMIT)
        .dfa_size_limit(4 * PATTERN_LIMIT)
        .build()
        .map_err(|error| match error {
            regex::Error::CompiledTooBig(_) => "The pattern is too large.",
            _ => "The pattern is not valid.",
        })
}

/// Matches that cover whole characters, as the user sees them. Empty matches
/// are left out. The last value is false if the time ran out.
fn search(snapshot: &Snapshot, regex: &Regex) -> (Vec<Range<usize>>, bool, bool) {
    let start = Instant::now();
    let (mut found, mut empty) = (Vec::new(), false);
    for (i, hit) in regex.find_iter(snapshot.text()).enumerate() {
        if i % 64 == 63 && start.elapsed() > SEARCH_TIME {
            return (found, empty, false);
        }
        if hit.is_empty() {
            empty = true;
        } else if snapshot.propose(hit.range(), "").is_ok() {
            found.push(hit.range());
        }
    }
    (found, empty, true)
}

impl Find {
    /// Searches again if the text or the pattern changed.
    pub fn refresh(&mut self, document: &Document) {
        if !self.open {
            return;
        }
        let query = Query {
            document: document.id(),
            revision: document.revision(),
            pattern: self.pattern.clone(),
            regex: self.regex,
            case: self.case,
        };
        if self.searched.as_ref() == Some(&query) {
            return;
        }
        let same_pattern = self.searched.as_ref().is_some_and(|old| {
            (&old.pattern, old.regex, old.case) == (&query.pattern, query.regex, query.case)
        });
        if !same_pattern {
            self.compiled = None;
            self.problem = None;
            if !self.pattern.is_empty() {
                match compile(&self.pattern, self.regex, self.case) {
                    Ok(regex) => self.compiled = Some(regex),
                    Err(problem) => self.problem = Some(problem),
                }
            }
        }
        self.searched = Some(query);
        self.preview = None;
        self.current = None;
        self.matches.clear();
        self.complete = true;
        if let Some(regex) = &self.compiled {
            let (matches, empty, complete) = search(&document.snapshot(), regex);
            self.problem = if !complete {
                Some("The search took too long. Some matches are missing.")
            } else if empty {
                Some("Empty matches are skipped.")
            } else {
                None
            };
            self.matches = matches;
            self.complete = complete;
        }
    }

    pub fn previewing(&self) -> bool {
        self.open && self.preview.is_some()
    }

    pub fn close_preview(&mut self) {
        self.preview = None;
    }

    pub fn status(&self) -> String {
        if !self.open || self.pattern.is_empty() {
            return String::new();
        }
        let count = match (self.current, self.matches.len()) {
            (Some(at), all) => format!("{} of {all}.", at + 1),
            (None, 0) => "No matches.".into(),
            (None, 1) => "1 match.".into(),
            (None, all) => format!("{all} matches."),
        };
        match self.problem {
            Some(problem) if self.compiled.is_none() => problem.into(),
            Some(problem) => format!("{count} {problem}"),
            None => count,
        }
    }

    fn proposal(&self, snapshot: &Snapshot, index: usize) -> Option<Proposal> {
        let regex = self.compiled.as_ref()?;
        let range = self.matches.get(index)?.clone();
        let source = snapshot.text();
        let mut new = String::new();
        let captures = regex.captures_at(source, range.start)?;
        if self.regex {
            captures.expand(&self.with, &mut new);
        } else {
            regex::Replacer::replace_append(&mut NoExpand(&self.with), &captures, &mut new);
        }
        snapshot.propose(range, new).ok()
    }
}

impl Editor {
    pub(super) fn change_find(&mut self, message: Message) -> Task<Message> {
        match message {
            Message::OpenFind(replace) => return self.open_find(replace),
            Message::FindPattern(pattern) => self.find.pattern = pattern,
            Message::FindWith(with) => {
                self.find.with = with;
                self.find.preview = None;
            }
            Message::ToggleCase if self.find.open => self.find.case = !self.find.case,
            Message::ToggleRegex if self.find.open => self.find.regex = !self.find.regex,
            Message::FindStep(forward) => {
                if !self.find.open {
                    return self.open_find(false);
                }
                self.step_match(forward);
            }
            Message::ReplaceOne => self.replace_one(),
            Message::ReplaceAll => {
                if !(self.find.open && self.find.replace) {
                    return self.open_find(true);
                }
                self.replace_all();
            }
            _ => {}
        }
        // The focus stays where it was.
        Task::none()
    }

    fn open_find(&mut self, replace: bool) -> Task<Message> {
        self.session.popup = false;
        self.session.preview = None;
        // A selected word is what the user looks for.
        if let Some(selected) = self.session.content.selection()
            && !self.find.open
            && !selected.trim().is_empty()
            && selected.len() <= 200
            && !selected.contains(char::is_control)
        {
            self.find.pattern = selected;
            self.find.regex = false;
        }
        let known = !self.find.pattern.is_empty();
        if !self.find.open {
            self.find.open = true;
            self.find.searched = None;
        }
        self.find.replace = replace;
        let id = if replace && known { WITH_ID } else { FIND_ID };
        Task::batch([operation::focus(id), operation::select_all(id)])
    }

    pub(super) fn close_find(&mut self) {
        self.find.open = false;
        self.find.preview = None;
        self.find.matches = Vec::new();
        self.find.current = None;
    }

    /// The next or previous match, from the current one or the caret.
    fn step_match(&mut self, forward: bool) {
        let count = self.find.matches.len();
        if count == 0 {
            return;
        }
        let index = match self.find.current {
            Some(at) if forward => (at + 1) % count,
            Some(at) => (at + count - 1) % count,
            None => {
                let at = caret(&self.session.content);
                let next = self.find.matches.partition_point(|m| m.start < at);
                if forward {
                    next % count
                } else {
                    (next + count - 1) % count
                }
            }
        };
        self.find.current = Some(index);
        self.select_range(self.find.matches[index].clone());
    }

    /// Selects a range and scrolls to it.
    fn select_range(&mut self, range: Range<usize>) {
        self.session.popup = false;
        self.session.document.break_undo_group();
        let content = &mut self.session.content;
        // As in `go_to`: only a motion scrolls and drops a selection.
        content.perform(Action::Move(Motion::Home));
        content.move_to(Cursor {
            position: position(content, range.start),
            selection: None,
        });
        content.perform(Action::Move(Motion::Right));
        content.perform(Action::Move(Motion::Left));
        content.move_to(Cursor {
            position: position(content, range.end),
            selection: Some(position(content, range.start)),
        });
    }

    /// Replaces the current match and goes to the next one.
    fn replace_one(&mut self) {
        if !self.editable() {
            return;
        }
        let Some(current) = self.find.current else {
            self.step_match(true);
            return;
        };
        let snapshot = self.session.document.snapshot();
        let Some(proposal) = self.find.proposal(&snapshot, current) else {
            return;
        };
        let end = proposal.range.start + proposal.replacement.len();
        match self.replace_found(&[proposal]) {
            Ok(()) => {
                self.notice = None;
                self.session.move_caret(end);
                self.find.refresh(&self.session.document);
                self.step_match(true);
            }
            Err(problem) => self.notice = Some(problem),
        }
    }

    /// Opens the preview of Replace all. Applies it if it is already open.
    fn replace_all(&mut self) {
        if !self.editable() {
            return;
        }
        if !self.find.complete {
            self.notice = Some("Nothing replaced. The search did not finish.".into());
            return;
        }
        if self.find.matches.is_empty() {
            self.notice = Some("Nothing to replace.".into());
            return;
        }
        let snapshot = self.session.document.snapshot();
        let proposals: Vec<Proposal> = (0..self.find.matches.len())
            .filter_map(|index| self.find.proposal(&snapshot, index))
            .filter(|p| p.expected != p.replacement)
            .collect();
        let all = proposals.len();
        let proposals: Vec<Proposal> = proposals
            .into_iter()
            .filter(|proposal| self.may_change(proposal))
            .collect();
        let fixed = all - proposals.len();
        if proposals.is_empty() && fixed > 0 {
            self.notice = Some(super::fixed_notice());
            return;
        }
        if proposals.is_empty() {
            self.notice = Some("The matches already have this text.".into());
            return;
        }
        if self.find.preview.take().is_some() {
            self.notice = Some(match self.replace_found(&proposals) {
                Ok(()) => {
                    let mut done = format!(
                        "Replaced {}. One undo ({}) restores the text.",
                        plural_matches(proposals.len()),
                        self.keys.of(Command::Undo)
                    );
                    if fixed > 0 {
                        done.push_str(&format!(
                            " Not replaced: {} in citations and other fixed parts.",
                            plural_matches(fixed)
                        ));
                    }
                    done
                }
                Err(problem) => problem,
            });
        } else {
            self.find.preview = Some(grouped(proposals.iter().map(|p| {
                let line = change(&p.expected, &p.replacement);
                (line, 1)
            })));
            self.session.preview = None;
            self.session.popup = false;
            self.notice = None;
        }
    }

    pub(super) fn may_change(&self, proposal: &Proposal) -> bool {
        let text = self.session.document.text();
        self.session
            .regions
            .as_ref()
            .is_none_or(|regions| regions.allow(text, &proposal.range, &proposal.replacement))
    }

    /// Unlike a correction, this is an edit of the user. So it may also change
    /// code and markup.
    fn replace_found(&mut self, proposals: &[Proposal]) -> Result<(), String> {
        let grown: usize = proposals.iter().map(|p| p.replacement.len()).sum();
        let removed: usize = proposals.iter().map(|p| p.expected.len()).sum();
        let after = self.session.document.text().len() - removed + grown;
        if after > MAX_BYTES - 3 && grown > removed {
            return Err(too_large_notice());
        }
        if self.find.with.contains(|c| c == '\0' || is_separator(c)) {
            return Err("Not replaced. The new text holds a paragraph separator.".into());
        }
        if !proposals.iter().all(|proposal| self.may_change(proposal)) {
            return Err(super::fixed_notice());
        }
        let before = self.session.document.snapshot();
        let done = Protection::new(&self.session.document.snapshot(), Vec::new())
            .and_then(|nothing| self.session.document.apply_all(proposals, &nothing))
            .map_err(|error| format!("Not replaced: {error}."))?;
        self.session.track(&before, &done);
        self.show(Some(done));
        Ok(())
    }

    pub(super) fn find_bar(&self) -> Option<Element<'_, Message>> {
        let find = &self.find;
        if !find.open {
            return None;
        }
        let small = |name: String, message| button(text(name).size(14)).on_press(message);
        let switch = |name: &str, on: bool, command, message| {
            let state = if on { "on" } else { "off" };
            let name = format!("{name}: {state} ({})", self.keys.of(command));
            small(name, message).style(if on {
                button::primary
            } else {
                button::secondary
            })
        };
        let field = |id, hint, value: &str| text_input(hint, value).id(id).size(14).width(260);
        let search = row![
            field(FIND_ID, "Find", &find.pattern)
                .on_input(Message::FindPattern)
                .on_submit(Message::FindStep(true)),
            small(
                self.keys.hint("Next", Command::FindNext),
                Message::FindStep(true)
            ),
            small(
                self.keys.hint("Previous", Command::FindPrevious),
                Message::FindStep(false)
            ),
            switch(
                "Match case",
                find.case,
                Command::MatchCase,
                Message::ToggleCase
            ),
            switch("Regex", find.regex, Command::Regex, Message::ToggleRegex),
            small("Close (Esc)".into(), Message::Cancel).style(button::secondary),
            text(find.status()).size(14),
        ]
        .spacing(6)
        .align_y(iced::Center)
        .wrap();
        let replace: Element<_> = if find.replace {
            row![
                field(WITH_ID, "Replace with", &find.with)
                    .on_input(Message::FindWith)
                    .on_submit(Message::ReplaceOne),
                small("Replace (Enter)".into(), Message::ReplaceOne),
                small(
                    self.keys.hint("Replace all", Command::ReplaceAll),
                    Message::ReplaceAll
                ),
                text(if find.regex { "${1} is group 1." } else { "" }).size(13),
            ]
            .spacing(6)
            .align_y(iced::Center)
            .wrap()
            .into()
        } else {
            Space::new().into()
        };
        Some(column![search, replace].spacing(6).into())
    }

    pub(super) fn replace_view(&self) -> Element<'_, Message> {
        let changes = self.find.preview.as_deref().unwrap_or_default();
        let count = changes.iter().map(|(_, times)| times).sum();
        let apply = format!(
            "Replace {} ({})",
            plural_matches(count),
            self.keys.of(Command::ReplaceAll)
        );
        preview("Replace all", apply, Message::ReplaceAll, changes)
    }
}

fn plural_matches(n: usize) -> String {
    if n == 1 {
        "1 match".into()
    } else {
        format!("{n} matches")
    }
}

/// Equal lines together, in the order of their first one.
pub fn grouped(lines: impl Iterator<Item = (String, usize)>) -> Vec<(String, usize)> {
    let mut changes: Vec<(String, usize)> = Vec::new();
    let mut index = HashMap::new();
    for (line, times) in lines {
        let at = *index.entry(line.clone()).or_insert(changes.len());
        if at == changes.len() {
            changes.push((line, 0));
        }
        changes[at].1 += times;
    }
    changes
}

/// The panel that shows a batch of changes before it is applied.
pub fn preview<'a>(
    title: &'a str,
    apply: String,
    message: Message,
    changes: &[(String, usize)],
) -> Element<'a, Message> {
    let mut lines = column![].spacing(4).width(Fill);
    for (line, times) in changes.iter().take(PREVIEW) {
        let line = if *times > 1 {
            format!("{line}  ×{times}")
        } else {
            line.clone()
        };
        lines = lines.push(text(line).size(14));
    }
    if changes.len() > PREVIEW {
        let more = plural(changes.len() - PREVIEW, "other change");
        lines = lines.push(text(format!("And {more}.")).size(14));
    }
    column![
        text(title).size(18),
        text("One undo restores the text.").size(14),
        row![
            button(text(apply).size(14)).on_press(message),
            button(text("Cancel (Esc)").size(14))
                .style(button::secondary)
                .on_press(Message::Cancel),
        ]
        .spacing(6)
        .wrap(),
        scrollable(lines).height(Fill).spacing(2),
    ]
    .spacing(6)
    .width(PANEL_WIDTH)
    .into()
}
