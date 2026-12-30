//! Quick Review: a temporary buffer for text from another program. It lives in
//! memory only. No code here writes to disk.

use std::time::{Duration, Instant};

use iced::widget::operation;
use iced::widget::text_editor::Cursor;
use iced::widget::{button, column, row, text};
use iced::{Element, Task, clipboard, window};
use nativefy_core::{Document, DocumentId, Generation, Revision, Snapshot, Transaction};
use nativefy_documents::{LineEnding, MAX_BYTES, Regions, is_separator};
use nativefy_engine::{Outcome, Report};

use super::actions::{Target, Trip};
use super::analysis::Analysis;
use super::annotate::{Buffer, Label};
use super::keys::Command;
use super::{Counts, EDITOR_ID, Editor, Message, Pending, Side, caret, position, too_large_notice};

/// How long a window brought forward may take to get the focus.
const FOCUS_WAIT: Duration = Duration::from_secs(2);
/// The clipboard connection learns of the focus on its own thread.
const SETTLE: Duration = Duration::from_millis(100);

/// A text and the settings it was checked with.
pub type Version = (Revision, Generation);

/// One text with its history, caret and findings.
pub struct Session {
    pub document: Document,
    pub content: Buffer,
    /// What may change in the text of a Word file. `None` for other texts.
    pub regions: Option<Regions>,
    /// Used by Enter and paste.
    pub line_ending: LineEnding,
    pub last_typed: Option<Instant>,
    /// The popup of the selected finding is open.
    pub popup: bool,
    /// The text whose Fix all preview is open.
    pub preview: Option<Version>,
    pub counts: Counts,
    pub analysis: Analysis,
    /// Where the caret was when the window closed.
    packed: Option<usize>,
}

impl Default for Session {
    fn default() -> Self {
        Self {
            document: Document::new(""),
            content: Buffer::with_text(""),
            regions: None,
            line_ending: LineEnding::default(),
            last_typed: None,
            popup: false,
            preview: None,
            counts: Counts::default(),
            analysis: Analysis::default(),
            packed: None,
        }
    }
}

impl Session {
    /// Starts over with `text`. The analysis sees a new document.
    pub fn load(&mut self, text: &str) {
        self.document = Document::new(text);
        self.content = Buffer::with_text(text);
        self.regions = None;
        self.line_ending = LineEnding::dominant(text);
        self.last_typed = None;
        self.popup = false;
        self.preview = None;
    }

    /// Call after every change of the document. `before` is the text it had.
    pub fn track(&mut self, before: &Snapshot, done: &Transaction) {
        if let Some(regions) = &mut self.regions
            && !regions.follow(before.text(), done.changes())
        {
            // Without regions a Word file is never written.
            self.regions = None;
        }
    }

    /// Nothing is said about text that cannot be changed here.
    pub fn report(&mut self, mut report: Report) {
        if let (Some(regions), Outcome::Partial(found) | Outcome::Complete(found)) =
            (&self.regions, &mut report.outcome)
        {
            found.retain(|finding| regions.hold(&finding.range));
        }
        self.analysis.report(report);
    }

    pub fn move_caret(&mut self, offset: usize) {
        let position = position(&self.content, offset);
        self.content.move_to(Cursor {
            position,
            selection: None,
        });
    }

    /// Drops the laid out text, which is large. The document stays.
    pub fn pack(&mut self) {
        self.packed = Some(caret(&self.content));
        self.content = Buffer::with_text("");
        self.popup = false;
    }

    /// Lays the text out again, with the caret where it was.
    pub fn unpack(&mut self) {
        if let Some(at) = self.packed.take() {
            self.content = Buffer::with_text(self.document.text());
            self.move_caret(at);
        }
    }

    pub fn version(&self) -> Version {
        (self.document.revision(), self.document.generation())
    }

    /// The preview shows exactly what Fix all would apply now.
    pub fn previewing(&self) -> bool {
        self.preview == Some(self.version()) && self.analysis.done() && self.analysis.current()
    }
}

/// Where the text came from. The program that held it is unknown.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Source {
    /// Reviews one kind of issue, or all.
    Selection(Option<Label>),
    Clipboard,
}

impl Source {
    fn unreadable(self) -> &'static str {
        match self {
            Self::Selection(_) => {
                "No selection could be read. Copy the text, then press Analyze clipboard."
            }
            Self::Clipboard => "The clipboard holds no text that can be read.",
        }
    }
}

/// What would lose the edits of Quick Review.
#[derive(Clone, Debug, PartialEq)]
pub enum Ask {
    Replace(Source, String, Option<Box<Target>>),
    Close,
    Quit,
}

pub struct Quick {
    /// Quick Review is the visible view.
    pub shown: bool,
    /// The text as it arrived or was last copied. Other text is unsaved.
    pub clean: Snapshot,
    pub ask: Option<Ask>,
    source: Option<Source>,
    /// The request that waits for the focus, and what it reads.
    pub awaiting: Option<(u64, Source)>,
    pub requests: u64,
    /// Where the text can be written back to.
    pub target: Option<Box<Target>>,
    /// The text on its way back.
    pub writing: Option<Snapshot>,
    /// The last use of the global shortcut.
    pub trip: Option<Trip>,
    /// Text whose first issue opens once it is checked, unless edited.
    opens: Option<(DocumentId, Revision)>,
}

impl Quick {
    pub fn new(clean: Snapshot) -> Self {
        Self {
            shown: false,
            clean,
            ask: None,
            source: None,
            awaiting: None,
            requests: 0,
            target: None,
            writing: None,
            trip: None,
            opens: None,
        }
    }
}

/// Sends `message` once after `wait`.
fn after(wait: Duration, message: Message) -> Task<Message> {
    let (sender, receiver) = iced::futures::channel::oneshot::channel();
    std::thread::spawn(move || {
        std::thread::sleep(wait);
        let _ = sender.send(());
    });
    Task::perform(receiver, move |_| message.clone())
}

impl Editor {
    /// The editor document, visible or not.
    pub(super) fn main(&self) -> &Session {
        if self.quick.shown {
            &self.parked
        } else {
            &self.session
        }
    }

    pub(super) fn main_mut(&mut self) -> &mut Session {
        if self.quick.shown {
            &mut self.parked
        } else {
            &mut self.session
        }
    }

    pub(super) fn quick_dirty(&self) -> bool {
        let session = if self.quick.shown {
            &self.session
        } else {
            &self.parked
        };
        session.document.text() != self.quick.clean.text()
    }

    /// Switches views. Each keeps its own text, caret and history.
    pub(super) fn show_view(&mut self, quick: bool) {
        if self.quick.shown == quick {
            return;
        }
        std::mem::swap(&mut self.session, &mut self.parked);
        self.quick.shown = quick;
        self.quick.awaiting = None;
        self.session.document.break_undo_group();
        self.session.analysis.resume_view();
    }

    /// Brings the window forward, as far as the desktop allows. The desktop
    /// may know the current title or `other`.
    pub(super) fn raise(&mut self, other: String) -> Task<Message> {
        if self.minimized {
            // Wayland restores no window, but it shows a new one.
            let old = self.close_window();
            return Task::batch([old, self.show_window()]);
        }
        if self.hidden {
            return self.show_window();
        }
        self.raise_same(other)
    }

    /// Never replaces the window.
    pub(super) fn raise_same(&mut self, other: String) -> Task<Message> {
        let focused = self.focused;
        if !focused && let Some(platform) = &self.platform {
            platform.raise(vec![self.title(), other]);
        }
        let permitted = self.use_token();
        // Asking for attention too would show a notice on GNOME.
        let attention =
            (!focused && permitted.is_none()).then_some(window::UserAttention::Informational);
        let permitted = permitted.unwrap_or_else(Task::none);
        // Wayland ignores the first two. The last one asks the compositor.
        let raise = window::oldest().and_then(move |id| {
            Task::batch([
                window::minimize(id, false),
                window::gain_focus(id),
                window::request_user_attention(id, attention),
            ])
        });
        Task::batch([permitted, raise])
    }

    /// Raises the window with the permission of the desktop, if it gave one.
    pub(super) fn use_token(&mut self) -> Option<Task<Message>> {
        let token = self.token.take()?;
        let id = self.window?;
        let activate = window::run(id, move |window| {
            nativefy_platform::activate(window, window, &token);
        });
        Some(activate.discard())
    }

    /// Brings the window forward and reads the text once, when it has focus.
    pub(super) fn check(&mut self, source: Source) -> Task<Message> {
        if let Source::Selection(_) = source
            && let Some(reason) = self.barred()
        {
            self.notice = Some(format!(
                "{reason} Copy the text, then press Analyze clipboard."
            ));
            return operation::focus(EDITOR_ID);
        }
        let before = self.title();
        self.show_view(true);
        let raise = self.raise(before);
        self.quick.requests += 1;
        self.quick.awaiting = Some((self.quick.requests, source));
        let next = if self.focused {
            self.read_selection(self.quick.requests)
        } else {
            self.notice = Some("Waiting for the window to get the focus…".into());
            after(FOCUS_WAIT, Message::FocusTimeout(self.quick.requests))
        };
        Task::batch([raise, operation::focus(EDITOR_ID), next])
    }

    pub(super) fn window_focus(&mut self, focused: bool) -> Task<Message> {
        self.focused = focused;
        self.minimized &= !focused;
        match self.quick.awaiting {
            Some((request, _)) if focused => after(SETTLE, Message::ReadSelection(request)),
            _ => Task::none(),
        }
    }

    pub(super) fn focus_timeout(&mut self, request: u64) {
        if let Some((waiting, source)) = self.quick.awaiting
            && waiting == request
            && !self.focused
        {
            self.quick.awaiting = None;
            self.quick.source = None;
            self.notice = Some(source.unreadable().into());
        }
    }

    pub(super) fn read_selection(&mut self, request: u64) -> Task<Message> {
        let Some((_, source)) = self
            .quick
            .awaiting
            .filter(|(waiting, _)| *waiting == request)
        else {
            return Task::none();
        };
        self.quick.awaiting = None;
        match source {
            Source::Selection(_) => clipboard::read_primary(),
            Source::Clipboard => clipboard::read(),
        }
        .map(move |found| Message::Received(source, found))
    }

    pub(super) fn analyze_clipboard(&mut self) -> Task<Message> {
        self.show_view(true);
        self.quick.awaiting = None;
        self.quick.requests += 1;
        Task::batch([
            operation::focus(EDITOR_ID),
            clipboard::read().map(|found| Message::Received(Source::Clipboard, found)),
        ])
    }

    /// New text for Quick Review, with the limits of paste.
    pub(super) fn received(
        &mut self,
        source: Source,
        found: Option<String>,
        target: Option<Box<Target>>,
    ) -> Task<Message> {
        self.show_view(true);
        let Some(new) = found.filter(|new| !new.trim().is_empty()) else {
            self.quick.source = None;
            self.notice = Some(source.unreadable().into());
            return operation::focus(EDITOR_ID);
        };
        if new.contains(|c| c == '\0' || is_separator(c)) {
            self.notice = Some("Not added. The text contains NUL or a paragraph separator.".into());
        } else if new.len() > MAX_BYTES - 3 {
            self.notice = Some(too_large_notice());
        } else if self.quick_dirty() {
            self.session.popup = false;
            self.notice = None;
            self.quick.ask = Some(Ask::Replace(source, new, target));
        } else {
            self.fill(Some(source), &new);
            self.quick.target = target;
        }
        operation::focus(EDITOR_ID)
    }

    /// Replaces the visible Quick Review text.
    fn fill(&mut self, source: Option<Source>, new: &str) {
        self.session.load(new);
        self.quick.clean = self.session.document.snapshot();
        self.quick.source = source;
        self.quick.target = None;
        self.quick.ask = None;
        self.notice = None;
        self.quick.opens = None;
        if let Some(Source::Selection(Some(only))) = source {
            let document = &self.session.document;
            self.quick.opens = Some((document.id(), document.revision()));
            self.session.analysis.show_only(document.id(), only);
            if self.side == Side::Settings {
                self.side = Side::Review;
            }
        }
    }

    /// Opens the first issue of the kind that the user asked for.
    pub(super) fn start_review(&mut self) -> Task<Message> {
        let document = &self.session.document;
        let analysis = &self.session.analysis;
        if self.hidden
            || !(analysis.done() && analysis.current())
            || self.quick.opens != Some((document.id(), document.revision()))
        {
            return Task::none();
        }
        self.quick.opens = None;
        // The user may have started already.
        if analysis.active().is_some() || self.actions || !self.editable() {
            return Task::none();
        }
        self.go_to(0)
    }

    /// `leaving` is closing the window or quitting.
    pub(super) fn ask_to_close(&mut self, leaving: &Pending) {
        self.show_view(true);
        self.session.popup = false;
        self.notice = None;
        self.quick.ask = Some(if *leaving == Pending::Quit {
            Ask::Quit
        } else {
            Ask::Close
        });
    }

    pub(super) fn copy_quick(&mut self) -> Task<Message> {
        let all = self.session.document.text().to_owned();
        if all.is_empty() {
            self.notice = Some("Nothing to copy.".into());
            return Task::none();
        }
        self.quick.clean = self.session.document.snapshot();
        match self.quick.ask.take() {
            Some(Ask::Replace(source, new, target)) => {
                self.fill(Some(source), &new);
                self.quick.target = target;
            }
            // On Wayland the clipboard can empty when its owner exits.
            _ => self.notice = Some("Copied. Paste it before closing Nativefy.".into()),
        }
        Task::batch([clipboard::write(all), operation::focus(EDITOR_ID)])
    }

    /// The user chose to lose the edits that a prompt asked about.
    pub(super) fn discard_asked(&mut self) -> Task<Message> {
        match self.quick.ask.take() {
            Some(Ask::Replace(source, new, target)) => {
                self.fill(Some(source), &new);
                self.quick.target = target;
                operation::focus(EDITOR_ID)
            }
            // The editor may have unsaved work of its own.
            Some(leaving) => {
                self.fill(None, "");
                self.show_view(false);
                self.apply(if leaving == Ask::Quit {
                    Message::Quit
                } else {
                    Message::CloseRequested
                })
            }
            None => Task::none(),
        }
    }

    pub(super) fn discard_quick(&mut self) -> Task<Message> {
        if self.quick.ask.is_some() {
            return self.discard_asked();
        }
        self.quick.awaiting = None;
        self.fill(None, "");
        operation::focus(EDITOR_ID)
    }

    pub(super) fn quick_toolbar(&self) -> iced::widget::Row<'_, Message> {
        let free = self.editable();
        let filled = !self.session.document.text().is_empty();
        row![
            text("Quick Review").size(18),
            button(text(self.keys.hint("Editor", Command::Quick))).on_press(Message::ToggleQuick),
            button(text(
                self.keys.hint("Copy corrected text", Command::QuickCopy)
            ))
            .on_press_maybe(filled.then_some(Message::CopyQuick)),
            button(text(
                self.keys.hint("Replace original", Command::QuickReplace)
            ))
            .on_press_maybe(
                (filled && free && self.quick.target.is_some()).then_some(Message::ReplaceOriginal)
            ),
            button(text(
                self.keys.hint("Analyze clipboard", Command::QuickClipboard)
            ))
            .on_press(Message::AnalyzeClipboard),
            button(text(
                self.keys.hint("Check selection", Command::QuickSelection)
            ))
            .on_press(Message::QuickSelection),
            button(text(self.keys.hint("Discard", Command::QuickDiscard)))
                .on_press_maybe(filled.then_some(Message::DiscardQuick)),
            button(text(self.keys.hint("Find", Command::Find))).on_press(Message::OpenFind(false)),
            button("Undo").on_press_maybe(free.then_some(Message::Undo)),
            button("Redo").on_press_maybe(free.then_some(Message::Redo)),
            button(text(self.keys.hint("Review", Command::Review))).on_press(Message::TogglePanel),
            button(text(self.keys.hint("Settings", Command::Settings)))
                .on_press(Message::ToggleSettings),
        ]
    }

    pub(super) fn quick_prompt(&self) -> Option<Element<'_, Message>> {
        let question = match self.quick.ask.as_ref()? {
            Ask::Replace(..) => "Replace the edited Quick Review text with the new text?",
            Ask::Close => "Close and lose the edited Quick Review text?",
            Ask::Quit => "Quit and lose the edited Quick Review text?",
        };
        let keep = self.keep_button(self.quick.ask == Some(Ask::Close));
        Some(
            column![
                text(question),
                row![
                    button(text(self.keys.hint("Copy", Command::QuickCopy)))
                        .on_press(Message::CopyQuick),
                    button(text(self.keys.hint("Discard", Command::Discard)))
                        .on_press(Message::Discard),
                    keep,
                    button("Cancel (Esc)").on_press(Message::Cancel),
                ]
                .spacing(6),
            ]
            .spacing(8)
            .into(),
        )
    }

    pub(super) fn quick_location(&self) -> String {
        if let Some(target) = &self.quick.target {
            return format!(
                "Selected in {} · Temporary text, never saved here.",
                target.app
            );
        }
        let source = match self.quick.source {
            Some(Source::Selection(_)) => "Current selection · ",
            Some(Source::Clipboard) => "Clipboard · ",
            None => "",
        };
        format!("{source}Temporary text, never saved. It stays on this computer.")
    }
}
