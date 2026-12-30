//! The review loop: findings, their cards, the popup and the actions on them.

use iced::widget::operation::{self, AbsoluteOffset};
use iced::widget::text_editor::{Action, Motion};
use iced::widget::{Space, button, column, container, opaque, row, scrollable, text};
use iced::{Element, Fill, Task};
use nativefy_core::Code;
use nativefy_core::{Category, Confidence, Finding, Proposal, Transaction};
use nativefy_documents::{Kind, MAX_BYTES, keeps_structure, project};
use nativefy_engine::{SUBSTITUTION, substitution_before};
use nativefy_settings::TermStore;

use super::annotate::{Label, Mark, POPUP_WIDTH};
use super::find::{grouped, preview};
use super::keys::Command;
use super::{EDITOR_ID, Editor, Message, Side, caret, position, too_large_notice};

const PANEL_ID: &str = "review";
pub const PANEL_WIDTH: f32 = 300.0;
/// Cards built at once. F8 reaches all of them.
pub const PAGE: usize = 40;
const HEADER: f32 = 30.0;
const SPACING: f32 = 4.0;
const SPELLING: &str = "SpellCheck";
/// What may stand between a finished word and the blank after it.
const CLOSING: &[char] = &[
    '.', ',', ';', ':', '!', '?', ')', ']', '}', '"', '\'', '\u{201d}', '\u{2019}',
];

pub fn label(finding: &Finding) -> Label {
    match finding.category {
        Category::Mechanics if finding.rule == SPELLING => Label::Spelling,
        Category::Mechanics | Category::Agreement | Category::VerbAndPhrase => Label::Grammar,
        Category::SentenceReview => Label::Clarity,
        Category::LexicalContext | Category::RegionalConsistency => Label::Consistency,
    }
}

/// Words and characters of the prose. Line breaks are not characters.
pub fn count(source: &str, kind: Kind) -> (usize, usize) {
    let prose = match kind {
        Kind::Text => std::iter::once(0..source.len()).collect(),
        Kind::Markdown => project(source, kind).prose,
    };
    let (mut words, mut characters, mut open, mut end) = (0, 0, false, 0);
    for range in prose {
        // Markup inside a word does not split it.
        if source[end..range.start].contains(char::is_whitespace) {
            open = false;
        }
        for c in source[range.clone()].chars() {
            characters += usize::from(c != '\r' && c != '\n');
            if c.is_whitespace() {
                open = false;
            } else if !open && c.is_alphanumeric() {
                open = true;
                words += 1;
            }
        }
        end = range.end;
    }
    (words, characters)
}

pub fn plural(n: usize, one: &str) -> String {
    format!("{n} {one}{}", if n == 1 { "" } else { "s" })
}

/// One short line that shows blanks.
fn visible(source: &str) -> String {
    let blank = source.trim() != source;
    let mut line: String = source
        .chars()
        .map(|c| match c {
            '\r' | '\n' => '¶',
            ' ' if blank => '·',
            c => c,
        })
        .collect();
    if line.chars().count() > 30 {
        line = line.chars().take(29).chain(['…']).collect();
    }
    line
}

pub fn change(expected: &str, replacement: &str) -> String {
    if replacement.is_empty() {
        format!("Remove “{}”", visible(expected))
    } else {
        format!("{} → {}", visible(expected), visible(replacement))
    }
}

impl Editor {
    pub(super) fn marks(&self) -> Vec<Mark> {
        self.session
            .analysis
            .findings
            .iter()
            .map(|finding| Mark {
                range: finding.range.clone(),
                label: label(finding),
            })
            .collect()
    }

    pub(super) fn counts_line(&self) -> String {
        let found = self.session.analysis.total();
        let issues = if self.session.analysis.done() {
            plural(found, "issue")
        } else {
            format!("{} so far", plural(found, "issue"))
        };
        format!(
            "{} · {} · {issues} · {} · Local analysis",
            plural(self.session.counts.words, "word"),
            plural(self.session.counts.characters, "character"),
            match self.settings.dialect {
                nativefy_settings::Dialect::EnUs => "English (US)",
                nativefy_settings::Dialect::EnGb => "English (UK)",
            },
        )
    }

    pub(super) fn escape(&mut self) {
        if self.find.previewing() {
            self.find.close_preview();
        } else if self.session.previewing() {
            self.session.preview = None;
        } else if self.session.popup && self.session.analysis.active().is_some() {
            self.session.popup = false;
        } else if self.find.open {
            self.close_find();
        } else if self.side == Side::Settings {
            self.side = Side::Review;
        } else {
            self.session.popup = false;
            self.session.analysis.select(None);
        }
    }

    /// Scrolls the panel to the card of the selected finding.
    pub(super) fn reveal(&self) -> Task<Message> {
        match self.session.analysis.active() {
            Some(index) => operation::scroll_to(
                PANEL_ID,
                AbsoluteOffset {
                    x: 0.0,
                    y: (index % PAGE) as f32 * (HEADER + SPACING),
                },
            ),
            None => Task::none(),
        }
    }

    /// Selects a finding, opens its popup and brings both into view.
    pub(super) fn go_to(&mut self, index: usize) -> Task<Message> {
        self.session.analysis.select(Some(index));
        let Some(finding) = self.session.analysis.active_finding() else {
            return Task::none();
        };
        let start = finding.range.start;
        self.session.popup = true;
        self.session.document.break_undo_group();
        // `move_to` keeps a selection. Any motion drops it.
        self.session.content.perform(Action::Move(Motion::Home));
        self.session
            .content
            .move_to(iced::widget::text_editor::Cursor {
                position: position(&self.session.content, start),
                selection: None,
            });
        // At a wrap point the caret would sit on the line above, and only
        // that line would be scrolled into view. Left puts it on the word.
        if start < self.session.document.text().len() {
            self.session.content.perform(Action::Move(Motion::Right));
            self.session.content.perform(Action::Move(Motion::Left));
        }
        Task::batch([operation::focus(EDITOR_ID), self.reveal()])
    }

    /// The next or previous finding, from the selected one or the caret.
    pub(super) fn step(&mut self, forward: bool) -> Task<Message> {
        let findings = &self.session.analysis.findings;
        let count = findings.len();
        if count == 0 {
            return Task::none();
        }
        let index = match self.session.analysis.active() {
            Some(i) if forward => (i + 1) % count,
            Some(i) => (i + count - 1) % count,
            None => {
                let at = caret(&self.session.content);
                let next = findings.partition_point(|f| f.range.start < at);
                if forward {
                    next % count
                } else {
                    (next + count - 1) % count
                }
            }
        };
        self.go_to(index)
    }

    /// Applies one replacement as one undo step, or says why not.
    pub(super) fn accept(&mut self, rank: usize) -> Task<Message> {
        if !self.editable() {
            return Task::none();
        }
        let Some(finding) = self.session.analysis.active_finding() else {
            self.notice = Some(format!(
                "Select an issue first. {} selects the next one.",
                self.keys.of(Command::NextIssue)
            ));
            return Task::none();
        };
        // An edit elsewhere can change what is right here.
        if !self.session.analysis.current() {
            self.notice = Some(if self.session.analysis.paused() {
                format!("Not applied. {}", self.resume_first())
            } else {
                "Not applied. The text is still being checked.".into()
            });
            return Task::none();
        }
        let Some(proposal) = finding.proposal(rank) else {
            return Task::none();
        };
        match self.replace_texts(&[proposal]) {
            Ok(()) => {
                self.session.analysis.select(None);
                self.notice = None;
            }
            Err(problem) => self.notice = Some(problem),
        }
        operation::focus(EDITOR_ID)
    }

    fn resume_first(&self) -> String {
        format!("Resume checking first ({}).", self.keys.of(Command::Pause))
    }

    /// Applies all of them as one undo step, or none and says why not.
    pub(super) fn replace_texts(&mut self, proposals: &[Proposal]) -> Result<(), String> {
        let kind = self.kind();
        let source = self.session.document.text();
        let mut after = String::with_capacity(source.len());
        let mut copied = 0;
        for proposal in proposals {
            // The document refuses anything stale or out of order.
            if source.get(proposal.range.clone()) == Some(proposal.expected.as_str())
                && copied <= proposal.range.start
            {
                after.push_str(&source[copied..proposal.range.start]);
                after.push_str(&proposal.replacement);
                copied = proposal.range.end;
            }
        }
        after.push_str(&source[copied..]);
        if after.len() > MAX_BYTES - 3 && after.len() > source.len() {
            return Err(too_large_notice());
        }
        if !keeps_structure(kind, source, &after) {
            return Err(if proposals.len() == 1 {
                "Not applied. The replacement would change the Markdown structure."
            } else {
                "Not applied. A replacement would change the Markdown structure. Accept them one at a time."
            }
            .into());
        }
        if !proposals.iter().all(|proposal| self.may_change(proposal)) {
            return Err(super::fixed_notice());
        }
        let before = self.session.document.snapshot();
        let done = project(source, kind)
            .protection(&self.session.document.snapshot())
            .and_then(|protection| self.session.document.apply_all(proposals, &protection))
            .map_err(|error| format!("Not applied: {error}."))?;
        self.session.track(&before, &done);
        self.show(Some(done));
        Ok(())
    }

    /// Opens the preview of Fix all. Applies it if it is already open.
    pub(super) fn fix_all(&mut self) -> Task<Message> {
        if !self.editable() {
            return Task::none();
        }
        let analysis = &self.session.analysis;
        let safe = analysis.safe();
        if !(analysis.done() && analysis.current()) {
            self.notice = Some(if analysis.paused() {
                format!("Nothing fixed. {}", self.resume_first())
            } else {
                "Nothing fixed. The text is still being checked.".into()
            });
        } else if safe.is_empty() {
            self.notice = Some("Nothing to fix at once. Accept issues one at a time.".into());
        } else if self.session.previewing() {
            let proposals: Vec<Proposal> = safe.iter().filter_map(|f| f.proposal(0)).collect();
            self.session.preview = None;
            self.notice = Some(match self.replace_texts(&proposals) {
                Ok(()) => {
                    self.session.analysis.select(None);
                    let fixed = plural(proposals.len(), "issue");
                    format!(
                        "Fixed {fixed}. One undo ({}) restores the text.",
                        self.keys.of(Command::Undo)
                    )
                }
                Err(problem) => problem,
            });
        } else {
            self.session.preview = Some(self.session.version());
            self.find.close_preview();
            self.session.popup = false;
            self.side = Side::Review;
            self.notice = None;
        }
        operation::focus(EDITOR_ID)
    }

    /// Applies a substitution to the word that a typed blank just completed.
    pub(super) fn autocorrect(&mut self) {
        let substitutions = std::sync::Arc::clone(&self.worker.config().substitutions);
        if !self.settings.autocorrect || substitutions.is_empty() {
            return;
        }
        let at = caret(&self.session.content);
        let source = self.session.document.text();
        let Some(typed) = source.get(..at) else {
            return;
        };
        let Some(before) = typed
            .strip_suffix("\r\n")
            .or_else(|| typed.strip_suffix(char::is_whitespace))
        else {
            return;
        };
        let end = before.trim_end_matches(CLOSING).len();
        // Parsing the text can wait until a word matches.
        let whole = [before.len(), end];
        if !substitutions
            .iter()
            .any(|s| whole.iter().any(|&end| source[..end].ends_with(&s.from)))
        {
            return;
        }
        let prose = project(source, self.kind()).prose;
        let snapshot = self.session.document.snapshot();
        let proposal = whole
            .iter()
            .find_map(|&end| substitution_before(&snapshot, &prose, end, &substitutions));
        let Some(proposal) = proposal.filter(|p| !self.session.analysis.is_kept(&p.range)) else {
            return;
        };
        // A refusal leaves the text as typed. The finding still explains it.
        if self.replace_texts(std::slice::from_ref(&proposal)).is_ok() {
            self.session
                .move_caret(at - proposal.expected.len() + proposal.replacement.len());
        }
    }

    /// Undoing an autocorrection is a decision for the text as typed.
    pub(super) fn keep_undone(&mut self, done: Option<&Transaction>) {
        let Some([change]) = done.map(Transaction::changes) else {
            return;
        };
        let known = self
            .worker
            .config()
            .substitutions
            .iter()
            .any(|s| s.from == change.inserted && s.to == change.removed);
        if self.settings.autocorrect && known {
            let start = change.range.start;
            self.session.analysis.keep(
                start..start + change.inserted.len(),
                change.inserted.clone(),
            );
        }
    }

    pub(super) fn ignore_all(&mut self) -> Task<Message> {
        if !self.editable() || self.session.analysis.active().is_none() {
            return Task::none();
        }
        self.session.analysis.ignore_all();
        self.session.popup = false;
        operation::focus(EDITOR_ID)
    }

    /// Turns off the rule of the selected finding, in every document.
    pub(super) fn turn_off_rule(&mut self) -> Task<Message> {
        if !self.editable() {
            return Task::none();
        }
        let Some(rule) = self
            .session
            .analysis
            .active_finding()
            .map(|finding| finding.rule.clone())
        else {
            return Task::none();
        };
        if rule == SUBSTITUTION {
            self.notice = Some("This is your own substitution. Settings can remove it.".into());
        } else {
            self.switch_rule(&rule);
            self.session.popup = false;
        }
        operation::focus(EDITOR_ID)
    }

    pub(super) fn ignore(&mut self) -> Task<Message> {
        if !self.editable() || self.session.analysis.active().is_none() {
            return Task::none();
        }
        self.session.analysis.ignore();
        self.session.popup = false;
        operation::focus(EDITOR_ID)
    }

    pub(super) fn add_word(&mut self) -> Task<Message> {
        if !self.editable() {
            return Task::none();
        }
        let Some(word) = self
            .session
            .analysis
            .active_finding()
            .filter(|f| f.rule == SPELLING)
            .map(|f| f.expected.clone())
        else {
            self.notice = Some("Only a spelling issue can add a word.".into());
            return Task::none();
        };
        if self.change_terms(|store| store.add(&word)) {
            self.notice = Some(format!("Added “{word}” to your dictionary."));
            self.session.popup = false;
        }
        operation::focus(EDITOR_ID)
    }

    /// Changes the dictionary and checks the text again with it.
    pub(super) fn change_terms(
        &mut self,
        change: impl FnOnce(&mut TermStore) -> Result<bool, nativefy_settings::Error>,
    ) -> bool {
        let Some(dirs) = &self.dirs else {
            self.notice = Some(nativefy_settings::Error::NoHome.to_string());
            return false;
        };
        let mut store = TermStore::open(&dirs.data);
        match change(&mut store).and_then(|_| store.list()) {
            Ok(terms) => {
                let mut config = self.worker.config().clone();
                config.terms = terms.into();
                self.reconfigure(config);
                true
            }
            Err(error) => {
                self.diagnostics.count(Code::DictionaryFailed);
                self.notice = Some(error.to_string());
                false
            }
        }
    }

    /// Old findings vanish and the text is checked again.
    pub(super) fn reconfigure(&mut self, config: nativefy_engine::Config) {
        self.worker.set_config(config);
        self.session.document.advance_generation();
        self.parked.document.advance_generation();
    }

    /// What the popup and the card of a finding both show.
    fn details(&self, finding: &Finding) -> iced::widget::Column<'_, Message> {
        let label = label(finding);
        let dialect = self.worker.config().dialect;
        let group = nativefy_engine::capabilities(dialect)
            .into_iter()
            .find(|c| c.rules.iter().any(|rule| *rule == finding.rule))
            .map(|c| c.name)
            .filter(|name| *name != label.name());
        let category = match group {
            Some(group) => format!("{}: {group}", label.name()),
            None => label.name().to_owned(),
        };
        let confidence = match finding.confidence {
            Confidence::High => "High confidence",
            Confidence::Probable => "Probable",
            Confidence::Tentative => "Tentative",
        };
        let mut details = column![
            text(category),
            text(format!("{confidence} · {}", label.pattern())).size(13),
            text(finding.explanation.clone()).size(14),
        ]
        .spacing(6);
        let ready = self.editable() && self.session.analysis.current();
        for (rank, replacement) in finding.replacements.iter().enumerate() {
            let name = change(&finding.expected, replacement);
            details = details.push(
                button(text(format!("{name}  (Ctrl+{})", rank + 1)).size(14))
                    .width(Fill)
                    .on_press_maybe(ready.then_some(Message::Accept(rank))),
            );
        }
        if finding.replacements.is_empty() {
            details = details.push(text("No replacement is offered.").size(14));
        }
        let small = |name, command, message| {
            button(text(self.keys.hint(name, command)).size(14))
                .style(button::secondary)
                .on_press(message)
        };
        let mut actions = row![
            small("Ignore", Command::Ignore, Message::Ignore),
            small("Ignore all here", Command::IgnoreAll, Message::IgnoreAll),
        ]
        .spacing(6);
        if finding.rule == SPELLING {
            actions = actions.push(small("Add word", Command::AddWord, Message::AddWord));
        }
        if finding.rule != SUBSTITUTION {
            actions = actions.push(small(
                "Turn off rule",
                Command::TurnOffRule,
                Message::TurnOffRule,
            ));
        }
        details.push(actions.wrap())
    }

    pub(super) fn popup_view(&self) -> Option<Element<'_, Message>> {
        let finding = self.session.analysis.active_finding()?;
        let close = button(text("Close (Esc)").size(14))
            .style(button::secondary)
            .on_press(Message::Dismiss);
        let body = self.details(finding).push(close);
        Some(opaque(
            container(body)
                .width(POPUP_WIDTH)
                .padding(10)
                .style(container::bordered_box),
        ))
    }

    /// What Fix all would change, equal changes together.
    fn preview_view(&self) -> Element<'_, Message> {
        let safe = self.session.analysis.safe();
        let changes = grouped(
            safe.iter()
                .map(|finding| (change(&finding.expected, &finding.replacements[0]), 1)),
        );
        let apply = self.keys.hint(
            &format!("Fix {}", plural(safe.len(), "issue")),
            Command::FixAll,
        );
        preview("Fix all", apply, Message::FixAll, &changes)
    }

    pub(super) fn review_view(&self) -> Element<'_, Message> {
        if self.session.previewing() {
            return self.preview_view();
        }
        let findings = &self.session.analysis.findings;
        let active = self.session.analysis.active();
        let title = row![
            text("Review").size(18),
            Space::new().width(Fill),
            button(text(self.keys.hint("Hide", Command::Review)).size(14))
                .style(button::secondary)
                .on_press(Message::TogglePanel),
        ]
        .align_y(iced::Center);
        let summary = if findings.is_empty() {
            self.session.analysis.status()
        } else {
            format!(
                "{}. {} and {} move.",
                plural(findings.len(), "issue"),
                self.keys.of(Command::NextIssue),
                self.keys.of(Command::PreviousIssue)
            )
        };

        let page = active.unwrap_or(0) / PAGE;
        let first = page * PAGE;
        let last = (first + PAGE).min(findings.len());
        let turn = |name: String, index| {
            button(text(name).size(14))
                .style(button::secondary)
                .on_press(Message::Card(index))
        };
        let mut cards = column![].spacing(SPACING);
        for (index, finding) in findings.iter().enumerate().take(last).skip(first) {
            let open = active == Some(index);
            let title = format!(
                "{} {}: {}",
                if open { "▾" } else { "▸" },
                label(finding).name(),
                visible(&finding.expected)
            );
            let header = button(text(title).size(14).wrapping(text::Wrapping::None))
                .width(Fill)
                .height(HEADER)
                .clip(true)
                .style(if open { button::primary } else { button::text })
                .on_press(Message::Card(index));
            let mut card = column![header];
            if open {
                card = card.push(
                    container(self.details(finding))
                        .padding(8)
                        .width(Fill)
                        .style(container::bordered_box),
                );
            }
            cards = cards.push(card);
        }
        if last < findings.len() {
            cards = cards.push(turn(format!("{} more", findings.len() - last), last));
        }
        let earlier: Element<_> = if first > 0 {
            turn(format!("{first} earlier"), first - 1).into()
        } else {
            Space::new().into()
        };

        let safe = self.session.analysis.safe().len();
        let fix: Element<_> = if safe > 0 {
            button(text(self.keys.hint(&format!("Fix all: {safe}"), Command::FixAll)).size(14))
                .on_press(Message::FixAll)
                .into()
        } else {
            Space::new().into()
        };

        let only: Element<_> = if self.session.analysis.only().is_some() {
            button(text(self.keys.hint("Show all kinds", Command::ShowAll)).size(14))
                .style(button::secondary)
                .on_press(Message::ShowAll)
                .into()
        } else {
            Space::new().into()
        };

        column![
            title,
            text(summary).size(14),
            only,
            fix,
            earlier,
            scrollable(cards).id(PANEL_ID).height(Fill).spacing(2),
        ]
        .spacing(6)
        .width(PANEL_WIDTH)
        .into()
    }
}
