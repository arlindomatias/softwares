//! The single document editor. The core `Document` owns the text and its
//! history. The widget holds a copy that is rebuilt after undo and redo.

use std::hash::{DefaultHasher, Hash, Hasher};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::{Duration, Instant};

use iced::widget::text_editor;
use iced::widget::text_editor::{Action, Binding, Cursor, Edit, KeyPress, Motion, Position};
use iced::widget::{Space, button, column, container, operation, row, text};
use iced::{Element, Fill, Padding, Point, Subscription, Task, event, window};
use nativefy_core::{
    Code, Diagnostics, DocumentId, IDENTITY, NetworkPolicy, Revision, Snapshot, Transaction,
    Version,
};
use nativefy_documents::{
    DocumentFile, Import, ImportError, MAX_BYTES, OpenError, Opened, Regions, SaveError,
    SaveFailure, Saved, Word, is_separator,
};
use nativefy_platform::{AccessError, Origin, Platform, Selected, ShortcutState, Tray, TrayState};
use nativefy_settings::{Dialect, Dirs, Preferences, PreferencesStore, Release, Rigor, Theme};

mod actions;
mod analysis;
mod annotate;
mod desktop;
mod find;
mod keys;
mod look;
mod packs;
mod quick;
mod resident;
mod review;
mod settings;

use analysis::Worker;
use annotate::{Annotated, Buffer, PADDING, Place};
use find::Find;
use keys::{Command, Keymap, Listener, Press};
use look::Clip;
use nativefy_documents::Kind;
use nativefy_engine::{Outcome, Program, Report};
use nativefy_resources::{Catalog, Entry};
use packs::Packs;
use quick::{Quick, Session, Source};
use settings::List;

const EDITOR_ID: &str = "editor";

/// Typing after a longer pause starts a new undo step.
const PAUSE: Duration = Duration::from_secs(1);

pub struct Editor {
    /// The visible view: the editor or Quick Review.
    session: Session,
    /// The hidden one.
    parked: Session,
    quick: Quick,
    focused: bool,
    worker: Worker,
    file: Option<DocumentFile>,
    /// The Word file being edited, as it was opened.
    word: Option<Word>,
    /// Where imported text came from. It is never written there.
    source: Option<nativefy_documents::Origin>,
    bom: bool,
    /// The text last read or written. `None` after a failed save.
    saved: Option<Snapshot>,
    /// What may change in that text, for a Word file.
    saved_regions: Option<Regions>,
    prompt: Option<Prompt>,
    loading: bool,
    /// The text on its way to disk, and whether the location is new.
    saving: Option<(Snapshot, Option<Regions>, bool)>,
    picking: bool,
    /// The document a save dialog was opened for.
    save_target: Option<DocumentId>,
    /// What to do once the save succeeds.
    after_save: Option<Pending>,
    notice: Option<String>,
    preferences: Option<PreferencesStore>,
    dirs: Option<Dirs>,
    /// What this session uses, saved or not.
    settings: Preferences,
    side: Side,
    /// In focus mode, the side to come back to.
    focus: Option<Side>,
    find: Find,
    keys: Keymap,
    /// The command that gets the next key.
    capturing: Option<Command>,
    /// The action menu of the global shortcut is open.
    actions: bool,
    /// Where the edit menu is open.
    menu: Option<Place>,
    /// The list shown in the settings, and its selected entry.
    list: List,
    term: usize,
    /// A substitution being entered.
    draft: (String, String),
    /// Every online feature must ask it first.
    network: NetworkPolicy,
    packs: Packs,
    diagnostics: Diagnostics,
    /// When the running open or save began.
    started: Instant,
    platform: Option<Platform>,
    /// The last answer of the desktop. `None` while it is awaited.
    shortcut: Option<ShortcutState>,
    /// The keys are given back until the user resumes them.
    shortcut_paused: bool,
    tray: Option<Tray>,
    /// A panel shows the icon.
    tray_shown: bool,
    /// What the tray was told last.
    told: TrayState,
    /// A new launch finds this process.
    reachable: bool,
    window: Option<window::Id>,
    /// The desktop's permission to raise the window, for one use.
    token: Option<String>,
    /// The program runs without a window.
    hidden: bool,
    /// Closing minimized the window, and it had no focus since.
    minimized: bool,
    /// Keeps a logout from ending the program while text is unsaved.
    hold: Option<nativefy_platform::Hold>,
    /// What to do once the window is open.
    next: Option<Message>,
}

/// What the right side shows.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
enum Side {
    #[default]
    Review,
    Settings,
    Hidden,
}

/// Words and characters of the prose.
#[derive(Default)]
struct Counts {
    of: Option<(DocumentId, Revision, Kind)>,
    words: usize,
    characters: usize,
}

/// An action that would lose unsaved work.
#[derive(Clone, Debug, PartialEq)]
pub enum Pending {
    New,
    Load(PathBuf),
    /// Quick Import.
    Import(PathBuf),
    /// Closes the window, which can leave the program running.
    Close,
    Quit,
}

#[derive(Clone, Debug, PartialEq)]
enum Prompt {
    Unsaved(Pending),
    Conflict,
}

#[derive(Clone, Debug)]
pub enum Message {
    Edit(Action),
    New,
    Open,
    /// Ctrl+U. Quick Import, the text of a file as a new document.
    Import,
    Save,
    SaveAs,
    Undo,
    Redo,
    /// Ctrl+D in the unsaved work prompt.
    Discard,
    /// Ctrl+R in the conflict prompt.
    Reload,
    Cancel,
    /// The window's close button or Ctrl+W.
    CloseRequested,
    /// Ctrl+Q.
    Quit,
    WindowOpened,
    WindowClosed,
    OpenPicked(Option<PathBuf>),
    ImportPicked(Option<PathBuf>),
    SavePicked(Option<PathBuf>),
    Loaded(Result<(DocumentFile, String), OpenError>),
    /// A Word or OpenDocument file.
    Opened(Result<Opened, ImportError>),
    Imported(Result<Import, ImportError>),
    Saved(Result<Saved, SaveError>),
    /// F7.
    CheckAll,
    /// Shift+F7.
    TogglePause,
    Analyzed(Report),
    /// An underline was clicked.
    Show(usize),
    /// A card of the panel was clicked.
    Card(usize),
    /// F8, or Shift+F8 when false.
    Step(bool),
    Dismiss,
    /// Ctrl+1 to Ctrl+5, as a rank from zero.
    Accept(usize),
    /// Ctrl+I.
    Ignore,
    /// Ctrl+Shift+I. Every issue like it in this document.
    IgnoreAll,
    /// Ctrl+Shift+T.
    TurnOffRule,
    /// Ctrl+Shift+A. Opens the preview, then applies it.
    FixAll,
    /// Ctrl+Shift+F ends a review of one kind of issue.
    ShowAll,
    /// Ctrl+K.
    AddWord,
    /// F9.
    TogglePanel,
    /// Ctrl+comma.
    ToggleSettings,
    Theme(Theme),
    /// Ctrl+T.
    NextTheme,
    Dialect(Dialect),
    /// Ctrl+E.
    NextDialect,
    Rigor(Rigor),
    /// Ctrl+G.
    NextRigor,
    /// Ctrl+Shift+Y.
    ToggleAutocorrect,
    List(List),
    /// F4.
    NextList,
    /// Ctrl+Shift+L.
    NewSubstitution,
    DraftFrom(String),
    DraftTo(String),
    /// Enter in the first field.
    DraftNext,
    AddSubstitution,
    Delay(u32),
    /// Ctrl+L.
    NextDelay,
    /// Ctrl+Shift+O.
    ToggleReopen,
    /// F2, or Shift+F2 when false.
    StepTerm(bool),
    /// Ctrl+Shift+K removes the selected one.
    RemoveTerm(Option<usize>),
    /// Ctrl+Shift+N. Strict Offline Mode.
    ToggleOffline,
    CatalogArrived(Result<Catalog, nativefy_resources::Error>),
    PackArrived(Box<Entry>, Result<Vec<u8>, nativefy_resources::Error>),
    /// Ctrl+Shift+G.
    ToggleShortcut,
    Desktop(nativefy_platform::Event),
    /// Ctrl+Shift+W.
    ToggleKeepRunning,
    /// Ctrl+Shift+P.
    TogglePowerSaving,
    Release(Release),
    /// Ctrl+Shift+M.
    NextRelease,
    /// Ctrl+Shift+D.
    ToggleDiagnostics,
    /// Ctrl+Shift+R.
    SaveDiagnostics,
    DiagnosticsPicked(Option<PathBuf>),
    /// Ctrl+B switches between the editor and Quick Review.
    ToggleQuick,
    /// Ctrl+Shift+B, and the entry point of a global shortcut.
    QuickSelection,
    /// Entry point: a file given from outside, handled as Open.
    OpenFile(PathBuf),
    /// An entry of the action menu, from zero.
    Choose(usize),
    /// The program that had the focus when the shortcut was pressed.
    Located(Origin),
    /// The answer to that request.
    Read(u64, Source, Result<Selected, AccessError>),
    /// Ctrl+Shift+E writes the text back to where it was selected.
    ReplaceOriginal,
    Replaced(String, Result<(), AccessError>),
    /// Ctrl+Shift+V.
    AnalyzeClipboard,
    /// Ctrl+Shift+C.
    CopyQuick,
    /// Ctrl+Shift+X.
    DiscardQuick,
    WindowFocus(bool),
    /// The window got no focus in time.
    FocusTimeout(u64),
    /// The focus had time to reach the clipboard.
    ReadSelection(u64),
    Received(Source, Option<String>),
    /// Ctrl+F, or Ctrl+H when true.
    OpenFind(bool),
    FindPattern(String),
    FindWith(String),
    /// Ctrl+J.
    ToggleCase,
    /// Ctrl+M.
    ToggleRegex,
    /// F3, or Shift+F3 when false.
    FindStep(bool),
    ReplaceOne,
    /// Ctrl+Shift+H. Opens the preview, then applies it.
    ReplaceAll,
    /// In or out, or back to normal when zero.
    Zoom(i8),
    /// F10.
    ToggleFocus,
    /// F11.
    ToggleFullscreen,
    /// A right click in the editor.
    OpenMenu(Point),
    /// The Menu key.
    MenuAtCaret,
    Clip(Clip),
    Pasted(Option<String>),
    /// The key for the command that waits for one.
    Captured(Press),
}

impl Editor {
    #[cfg(test)]
    pub fn boot(dirs: Result<Dirs, nativefy_settings::Error>) -> (Self, Task<Message>) {
        Self::launch(dirs, None)
    }

    /// `open` is a file named at the start. It replaces the last saved one.
    pub fn launch(
        dirs: Result<Dirs, nativefy_settings::Error>,
        open: Option<PathBuf>,
    ) -> (Self, Task<Message>) {
        let session = Session::default();
        let parked = Session::default();
        let mut editor = Self {
            saved: Some(session.document.snapshot()),
            quick: Quick::new(parked.document.snapshot()),
            session,
            parked,
            focused: false,
            // As without any settings file.
            worker: Worker::new(&Preferences::default(), Default::default()),
            file: None,
            word: None,
            source: None,
            saved_regions: None,
            bom: false,
            prompt: None,
            loading: false,
            saving: None,
            picking: false,
            save_target: None,
            after_save: None,
            notice: None,
            preferences: None,
            dirs: None,
            settings: Preferences::default(),
            side: Side::default(),
            focus: None,
            find: Find::default(),
            keys: Keymap::default(),
            capturing: None,
            actions: false,
            menu: None,
            list: List::default(),
            term: 0,
            draft: Default::default(),
            network: NetworkPolicy::default(),
            packs: Packs::default(),
            diagnostics: diagnostics(true),
            started: Instant::now(),
            platform: None,
            shortcut: None,
            shortcut_paused: false,
            tray: None,
            tray_shown: false,
            told: TrayState::default(),
            reachable: false,
            window: None,
            token: None,
            hidden: false,
            minimized: false,
            hold: None,
            next: None,
        };
        let mut reopen = None;
        match dirs {
            Ok(dirs) => {
                let mut store = PreferencesStore::open(&dirs.config);
                let (mut config, problem) = analysis::config(&dirs, &store);
                editor.packs = Packs::open(&dirs.data);
                let bad_packs = editor.packs.load(&mut config);
                editor.worker = Worker::new(store.preferences(), config);
                editor.settings = store.preferences().clone();
                editor.network.set_strict(editor.settings.strict_offline);
                editor.diagnostics = diagnostics(editor.settings.diagnostics);
                if store.problem().is_some() {
                    editor.diagnostics.count(Code::PreferencesFailed);
                }
                if problem.is_some() {
                    editor.diagnostics.count(Code::DictionaryFailed);
                }
                let mut problems = Vec::from_iter(store.problem().map(|p| p.to_string()));
                problems.extend(problem);
                problems.extend(bad_packs);
                let (keys, bad) = Keymap::load(&store.preferences().keys);
                editor.keys = keys;
                if bad {
                    problems.push("Some of your shortcuts cannot be used. Check Settings.".into());
                }
                if store.preferences().reopen_last_file {
                    match store.file_to_reopen() {
                        Ok(path) => reopen = path,
                        Err(error) => problems.push(error.to_string()),
                    }
                }
                editor.notice = (!problems.is_empty()).then(|| problems.join("\n"));
                editor.preferences = Some(store);
                editor.dirs = Some(dirs);
            }
            Err(error) => editor.notice = Some(error.to_string()),
        }
        editor.diagnostics.count(Code::Startup);
        let load = open
            .or(reopen)
            .map_or_else(Task::none, |path| editor.load(path));
        (editor, Task::batch([operation::focus(EDITOR_ID), load]))
    }

    /// Starts checking. Without this call nothing is analyzed.
    /// `program` runs the analyzer in a process of its own.
    pub fn start_analysis(&mut self, program: Option<Program>) -> Task<Message> {
        let task = self.worker.start(program);
        self.session.analysis.resume_view();
        self.follow();
        task
    }

    fn kind(&self) -> Kind {
        if self.quick.shown {
            return Kind::Text;
        }
        self.file.as_ref().map_or(Kind::Text, DocumentFile::kind)
    }

    /// Hands a changed text to the analysis and counts it.
    fn follow(&mut self) {
        if self.hidden {
            return;
        }
        let kind = self.kind();
        let live = kind == Kind::Text && !self.settings.power_saving;
        let session = &mut self.session;
        let id = session.document.id();
        let content = &session.content;
        session
            .analysis
            .follow(&self.worker, &session.document, kind, || caret(content));
        // Markdown is parsed to count it, so typing waits for the report.
        let of = Some((id, session.document.revision(), kind));
        let replaced = session
            .counts
            .of
            .is_none_or(|(old, _, was)| (old, was) != (id, kind));
        if session.counts.of != of && (live || replaced || !session.analysis.checking()) {
            let (words, characters) = review::count(session.document.text(), kind);
            session.counts = Counts {
                of,
                words,
                characters,
            };
        }
    }

    fn dirty(&self) -> bool {
        self.saved
            .as_ref()
            .is_none_or(|saved| saved.text() != self.main().document.text())
    }

    fn name(&self) -> String {
        let name = self
            .path()
            .and_then(Path::file_name)
            .map_or_else(|| "Untitled".into(), |n| n.to_string_lossy().into_owned());
        if self.detached() {
            format!("Text of {name}")
        } else {
            name
        }
    }

    /// Imported and not saved anywhere yet.
    fn detached(&self) -> bool {
        self.file.is_none() && self.source.is_some()
    }

    pub fn title(&self) -> String {
        let mark = if self.dirty() { "• " } else { "" };
        let name = if self.quick.shown {
            "Quick Review".into()
        } else {
            self.name()
        };
        format!("{mark}{name} - {}", IDENTITY.name)
    }

    pub fn update(&mut self, message: Message) -> Task<Message> {
        let picked = matches!(
            message,
            Message::OpenPicked(_)
                | Message::ImportPicked(_)
                | Message::SavePicked(_)
                | Message::DiagnosticsPicked(_)
        );
        let mut task = self.apply(message);
        // Nobody can answer a question or read an answer without a window.
        if self.hidden && (picked || self.asks()) {
            task = Task::batch([self.show_window(), task]);
        } else if self.minimized && picked {
            task = Task::batch([self.raise(self.title()), task]);
        }
        self.follow();
        self.find.refresh(&self.session.document);
        self.tell_tray();
        self.guard_logout();
        task
    }

    fn apply(&mut self, message: Message) -> Task<Message> {
        let background = matches!(
            message,
            Message::Analyzed(_)
                | Message::Desktop(_)
                | Message::WindowFocus(_)
                | Message::WindowOpened
                | Message::WindowClosed
        );
        // What finishes by itself leaves the action menu open.
        let finished = matches!(
            message,
            Message::Loaded(_)
                | Message::Opened(_)
                | Message::Imported(_)
                | Message::Saved(_)
                | Message::OpenPicked(_)
                | Message::ImportPicked(_)
                | Message::SavePicked(_)
                | Message::DiagnosticsPicked(_)
                | Message::Pasted(_)
                | Message::FocusTimeout(_)
                | Message::ReadSelection(_)
                | Message::Received(..)
                | Message::Located(_)
                | Message::Read(..)
                | Message::Replaced(..)
                | Message::CatalogArrived(_)
                | Message::PackArrived(..)
        );
        if !background && !finished && std::mem::take(&mut self.actions) {
            match message {
                Message::Choose(index) => return self.choose(index),
                // The keys were meant for the menu, not for the text.
                // Nor for a prompt that the menu covers.
                Message::Cancel => return self.go_back(),
                Message::Edit(Action::Edit(_)) | Message::Discard | Message::Reload => {
                    return operation::focus(EDITOR_ID);
                }
                _ => {}
            }
        }
        if !background {
            // Any action ends these two, and Escape does nothing else then.
            let menu = self.menu.take().is_some();
            let capturing = self.capturing.take();
            match (&message, capturing) {
                (Message::Captured(press), Some(command)) => {
                    self.capture(command, press);
                    return Task::none();
                }
                (Message::Cancel, _) if menu || capturing.is_some() => {
                    self.notice = None;
                    return operation::focus(EDITOR_ID);
                }
                _ => {}
            }
        }
        match message {
            Message::New
            | Message::Open
            | Message::Import
            | Message::Save
            | Message::SaveAs
            | Message::Reload
                if self.quick.shown =>
            {
                self.notice = Some(format!(
                    "Quick Review is never saved. {} opens the editor.",
                    self.keys.of(Command::Quick)
                ));
            }
            Message::Discard if self.quick.shown => return self.discard_asked(),
            Message::Cancel if self.quick.shown => {
                if self.quick.ask.take().is_none() {
                    self.escape();
                }
                return operation::focus(EDITOR_ID);
            }
            Message::ToggleQuick => {
                self.show_view(!self.quick.shown);
                self.quick.trip = None;
                self.notice = None;
                return operation::focus(EDITOR_ID);
            }
            Message::Desktop(event) => return self.desktop(event),
            Message::CatalogArrived(result) => self.catalog_arrived(result),
            Message::PackArrived(entry, result) => self.pack_arrived(&entry, result),
            Message::QuickSelection => {
                self.quick.trip = None;
                return self.check(Source::Selection(None));
            }
            Message::Located(origin) => return self.located(origin),
            Message::Read(request, source, found) => return self.read(request, source, found),
            Message::ReplaceOriginal => return self.replace_original(),
            Message::Replaced(app, result) => return self.replaced(&app, result),
            Message::AnalyzeClipboard => return self.analyze_clipboard(),
            Message::CopyQuick if self.quick.shown => return self.copy_quick(),
            Message::DiscardQuick if self.quick.shown => return self.discard_quick(),
            Message::CopyQuick | Message::DiscardQuick => {}
            Message::WindowFocus(focused) => return self.window_focus(focused),
            Message::FocusTimeout(request) => self.focus_timeout(request),
            Message::ReadSelection(request) => return self.read_selection(request),
            Message::Received(source, text) => return self.received(source, text, None),
            Message::OpenFile(path) => {
                self.show_view(false);
                if self.prompt.is_none() && self.ready() {
                    return self.guard(Pending::Load(path));
                }
                self.notice = Some("Finish the current step, then open the file again.".into());
            }
            Message::Edit(action) => self.edit(action),
            Message::New if self.ready() => return self.guard(Pending::New),
            Message::Open if self.ready() => {
                self.picking = true;
                return pick_open(self.folder()).map(Message::OpenPicked);
            }
            Message::Import if self.ready() => {
                self.picking = true;
                return pick_import(self.folder()).map(Message::ImportPicked);
            }
            Message::OpenPicked(path) => return self.picked(path.map(Pending::Load)),
            Message::ImportPicked(path) => return self.picked(path.map(Pending::Import)),
            Message::Save => match &self.prompt {
                Some(Prompt::Unsaved(pending)) => {
                    self.after_save = Some(pending.clone());
                    self.prompt = None;
                    return self.save();
                }
                Some(Prompt::Conflict) => {}
                None => return self.save(),
            },
            Message::SaveAs if !matches!(self.prompt, Some(Prompt::Unsaved(_))) => {
                self.prompt = None;
                return self.save_as();
            }
            Message::SavePicked(path) => {
                self.picking = false;
                // The prompt may have discarded that document meanwhile.
                let current = self.save_target.take() == Some(self.main().document.id());
                match path {
                    Some(path) if current && self.saving.is_none() && !self.loading => {
                        return self.write(Some(path));
                    }
                    Some(_) => self.notice = Some("Not saved. Try Save As again.".into()),
                    None => {
                        self.after_save = None;
                        self.notice = Some(no_dialog_notice());
                    }
                }
            }
            Message::Saved(result) => return self.saved(result),
            Message::Loaded(result) => self.loaded(result),
            Message::Opened(result) => self.opened(result),
            Message::Imported(result) => self.imported(result),
            Message::Undo if self.editable() => {
                let before = self.session.document.snapshot();
                let done = self.session.document.undo();
                if let Some(done) = &done {
                    self.session.track(&before, done);
                }
                self.show(done.clone());
                self.keep_undone(done.as_ref());
            }
            Message::Redo if self.editable() => {
                let before = self.session.document.snapshot();
                let done = self.session.document.redo();
                if let Some(done) = &done {
                    self.session.track(&before, done);
                }
                self.show(done);
            }
            Message::Discard => {
                if let Some(Prompt::Unsaved(pending)) = self.prompt.clone() {
                    self.prompt = None;
                    // After quitting there is nothing left to revert.
                    if pending == Pending::Close {
                        self.revert();
                    }
                    return self.perform(pending);
                }
            }
            Message::Reload if self.prompt == Some(Prompt::Conflict) => {
                self.prompt = None;
                if let Some(file) = &self.file {
                    return self.load(file.path().to_owned());
                }
            }
            Message::Cancel => {
                if self.prompt.is_some() {
                    self.prompt = None;
                    self.after_save = None;
                } else {
                    self.escape();
                }
                return operation::focus(EDITOR_ID);
            }
            Message::CloseRequested => return self.leave(Pending::Close),
            Message::Quit => return self.leave(Pending::Quit),
            Message::WindowOpened => return self.window_opened(),
            // The window and its fonts are gone by now.
            Message::WindowClosed => nativefy_engine::trim_heap(),
            Message::CheckAll => {
                self.parked.analysis.set_paused(false);
                self.session.analysis.check_all();
                // The visible text must be the last one submitted.
                self.follow();
                self.worker.full_scan();
            }
            Message::TogglePause => {
                let paused = !self.session.analysis.paused();
                self.session.analysis.set_paused(paused);
                self.parked.analysis.set_paused(paused);
                self.worker.set_paused(paused);
            }
            Message::Analyzed(report) => {
                match report.outcome {
                    Outcome::Partial(_) => {}
                    Outcome::Complete(_) => self.diagnostics.count(Code::AnalysisComplete),
                    Outcome::Failed => self.diagnostics.count(Code::AnalysisFailed),
                }
                // Each view takes only reports of its own document.
                self.parked.report(report.clone());
                self.session.report(report);
                return self.start_review();
            }
            Message::Show(index) => {
                self.session.analysis.select(Some(index));
                self.session.popup = true;
                return self.reveal();
            }
            Message::Card(index) => {
                if self.session.analysis.active() == Some(index) {
                    self.session.analysis.select(None);
                    self.session.popup = false;
                } else {
                    return self.go_to(index);
                }
                return operation::focus(EDITOR_ID);
            }
            Message::Step(forward) => return self.step(forward),
            Message::Dismiss => {
                self.session.popup = false;
                return operation::focus(EDITOR_ID);
            }
            Message::Accept(rank) => return self.accept(rank),
            Message::Ignore => return self.ignore(),
            Message::IgnoreAll => return self.ignore_all(),
            Message::TurnOffRule => return self.turn_off_rule(),
            Message::FixAll => return self.fix_all(),
            Message::ShowAll => {
                self.session.analysis.show_all();
                return operation::focus(EDITOR_ID);
            }
            Message::AddWord => return self.add_word(),
            Message::OpenFind(_)
            | Message::FindPattern(_)
            | Message::FindWith(_)
            | Message::ToggleCase
            | Message::ToggleRegex
            | Message::FindStep(_)
            | Message::ReplaceOne
            | Message::ReplaceAll => return self.change_find(message),
            Message::Zoom(step) => self.zoom(step),
            Message::ToggleFocus => {
                self.session.popup = false;
                self.side = match self.focus.take() {
                    Some(side) => side,
                    None => {
                        self.focus = Some(self.side);
                        Side::Hidden
                    }
                };
                return operation::focus(EDITOR_ID);
            }
            Message::ToggleFullscreen => return self.toggle_fullscreen(),
            Message::OpenMenu(at) => self.open_menu(at),
            Message::MenuAtCaret => {
                self.session.popup = false;
                self.menu = Some(Place::Caret);
            }
            Message::Clip(clip) => return self.clip(clip),
            Message::Pasted(found) => self.pasted(found),
            Message::TogglePanel
            | Message::ToggleSettings
            | Message::Theme(_)
            | Message::NextTheme
            | Message::Dialect(_)
            | Message::NextDialect
            | Message::Rigor(_)
            | Message::NextRigor
            | Message::ToggleAutocorrect
            | Message::List(_)
            | Message::NextList
            | Message::NewSubstitution
            | Message::DraftFrom(_)
            | Message::DraftTo(_)
            | Message::DraftNext
            | Message::AddSubstitution
            | Message::Delay(_)
            | Message::NextDelay
            | Message::ToggleReopen
            | Message::StepTerm(_)
            | Message::RemoveTerm(_)
            | Message::ToggleOffline
            | Message::ToggleShortcut
            | Message::ToggleKeepRunning
            | Message::TogglePowerSaving
            | Message::Release(_)
            | Message::NextRelease
            | Message::ToggleDiagnostics
            | Message::SaveDiagnostics => return self.change_settings(message),
            Message::DiagnosticsPicked(path) => {
                self.picking = false;
                match path {
                    Some(path) => self.write_diagnostics(&path),
                    None => self.notice = Some(no_dialog_notice()),
                }
            }
            Message::New
            | Message::Open
            | Message::Import
            | Message::SaveAs
            | Message::Undo
            | Message::Redo
            | Message::Reload
            | Message::Choose(_)
            | Message::Captured(_) => {}
        }
        Task::none()
    }

    /// No prompt, dialog or file operation is in the way.
    fn ready(&self) -> bool {
        self.editable() && !self.picking && self.saving.is_none()
    }

    fn editable(&self) -> bool {
        if self.quick.shown {
            self.quick.ask.is_none()
        } else {
            self.prompt.is_none() && !self.loading
        }
    }

    fn folder(&self) -> Option<PathBuf> {
        self.path().and_then(Path::parent).map(Path::to_owned)
    }

    /// The file of the document, or the one its text came from.
    fn path(&self) -> Option<&Path> {
        let source = self.source.as_ref().map(|source| source.path());
        self.file.as_ref().map(DocumentFile::path).or(source)
    }

    /// The answer of a dialog that chooses the next document.
    fn picked(&mut self, pending: Option<Pending>) -> Task<Message> {
        self.picking = false;
        match pending {
            // A prompt that appeared meanwhile comes first.
            Some(pending) if self.prompt.is_none() => return self.guard(pending),
            Some(_) => {}
            None => self.notice = Some(no_dialog_notice()),
        }
        Task::none()
    }

    fn guard(&mut self, pending: Pending) -> Task<Message> {
        self.show_view(false);
        if self.saving.is_some() {
            if matches!(pending, Pending::Close | Pending::Quit) {
                self.after_save = Some(pending);
                self.notice = Some("Finishing the save before closing.".into());
            } else {
                self.notice = Some("Still saving. Try again.".into());
            }
            Task::none()
        } else if self.dirty() {
            self.prompt = Some(Prompt::Unsaved(pending));
            Task::none()
        } else {
            self.perform(pending)
        }
    }

    fn perform(&mut self, pending: Pending) -> Task<Message> {
        match pending {
            Pending::New => {
                self.replace("");
                self.file = None;
                self.source = None;
                self.bom = false;
                self.notice = None;
                Task::none()
            }
            Pending::Load(path) => self.load(path),
            Pending::Import(path) => self.import(path),
            Pending::Close | Pending::Quit if self.quick_dirty() => {
                self.ask_to_close(&pending);
                Task::none()
            }
            Pending::Close => self.close(),
            Pending::Quit => iced::exit(),
        }
    }

    fn replace(&mut self, new: &str) {
        let main = self.main_mut();
        main.load(new);
        self.saved = Some(main.document.snapshot());
        self.saved_regions = None;
        self.word = None;
    }

    fn load(&mut self, path: PathBuf) -> Task<Message> {
        self.loading = true;
        self.started = Instant::now();
        self.notice = Some("Opening…".into());
        if nativefy_documents::is_package(&path) {
            return Task::perform(
                async move { nativefy_documents::open_word(&path) },
                Message::Opened,
            );
        }
        Task::perform(
            async move { nativefy_documents::open(&path) },
            Message::Loaded,
        )
    }

    fn loaded(&mut self, result: Result<(DocumentFile, String), OpenError>) {
        self.loading = false;
        match result {
            Ok((file, new)) => {
                self.diagnostics
                    .time(Code::DocumentOpened, self.started.elapsed());
                self.replace(&new);
                self.bom = file.has_bom();
                self.file = Some(file);
                self.source = None;
                self.notice = None;
            }
            // The current document stays.
            Err(error) => {
                self.diagnostics.count(Code::DocumentOpenFailed);
                self.notice = Some(error.to_string());
            }
        }
    }

    fn import(&mut self, path: PathBuf) -> Task<Message> {
        self.loading = true;
        self.started = Instant::now();
        self.notice = Some("Importing…".into());
        Task::perform(
            async move { nativefy_documents::import(&path) },
            Message::Imported,
        )
    }

    fn opened(&mut self, result: Result<Opened, ImportError>) {
        match result {
            Ok(Opened::Word(file, word)) => {
                self.loading = false;
                self.diagnostics
                    .time(Code::DocumentOpened, self.started.elapsed());
                self.replace(word.text());
                let regions = Some(word.regions());
                self.main_mut().regions.clone_from(&regions);
                self.saved_regions = regions;
                self.notice = Some(word.summary());
                self.word = Some(word);
                self.bom = false;
                self.file = Some(file);
                self.source = None;
            }
            Ok(Opened::Text(import, why)) => {
                self.imported(Ok(import));
                self.notice = self.notice.take().map(|notice| format!("{why}\n{notice}"));
            }
            Err(error) => self.imported(Err(error)),
        }
    }

    fn imported(&mut self, result: Result<Import, ImportError>) {
        self.loading = false;
        match result {
            Ok(import) => {
                self.diagnostics
                    .time(Code::DocumentOpened, self.started.elapsed());
                self.notice = Some(import.summary());
                self.replace(&import.text);
                self.bom = false;
                self.file = None;
                self.source = Some(import.origin);
            }
            // The current document stays.
            Err(error) => {
                self.diagnostics.count(Code::DocumentOpenFailed);
                self.notice = Some(error.to_string());
            }
        }
    }

    fn save(&mut self) -> Task<Message> {
        if self.file.is_some() {
            self.write(None)
        } else {
            self.save_as()
        }
    }

    fn save_as(&mut self) -> Task<Message> {
        if self.saving.is_some() || self.loading {
            return Task::none();
        }
        if self.picking {
            self.after_save = None;
            self.notice = Some("A file dialog is already open.".into());
            return Task::none();
        }
        self.picking = true;
        self.save_target = Some(self.main().document.id());
        let name = match &self.source {
            _ if self.file.is_some() => self.name(),
            Some(source) => {
                let stem = source.path().file_stem().unwrap_or_default();
                format!("{}-text.txt", stem.to_string_lossy())
            }
            None => "Untitled.txt".into(),
        };
        pick_save(self.folder(), name).map(Message::SavePicked)
    }

    /// Saves to the file of the document, or to `target`.
    fn write(&mut self, target: Option<PathBuf>) -> Task<Message> {
        if self.saving.is_some() || self.loading {
            return Task::none();
        }
        // A save that starts under a prompt answers it.
        if let Some(Prompt::Unsaved(pending)) = self.prompt.take() {
            self.after_save = Some(pending);
        }
        // Undo can then return to the saved text.
        self.main_mut().document.break_undo_group();
        let snapshot = self.main().document.snapshot();
        let regions = self.main().regions.clone();
        self.saving = Some((snapshot.clone(), regions.clone(), target.is_some()));
        self.started = Instant::now();
        self.notice = Some("Saving…".into());
        let (file, bom, source) = (self.file.clone(), self.bom, self.source.clone());
        let word = self.word.clone();
        Task::perform(
            async move {
                if let (Some(word), Some(file)) = (word, &file) {
                    let regions = regions.ok_or(SaveFailure::Unsafe)?;
                    let text = snapshot.text();
                    return match target {
                        Some(target) => {
                            nativefy_documents::save_word_as(&target, &word, text, &regions, file)
                        }
                        None => file.save_word(&word, text, &regions),
                    };
                }
                match (target, file) {
                    (Some(target), file) => {
                        if let Some(source) = source {
                            source.protect(&target)?;
                        }
                        nativefy_documents::save_as(&target, snapshot.text(), bom, file.as_ref())
                    }
                    (None, Some(file)) => file.save(snapshot.text()),
                    (None, None) => Err(SaveFailure::Missing.into()),
                }
            },
            Message::Saved,
        )
    }

    fn saved(&mut self, result: Result<Saved, SaveError>) -> Task<Message> {
        let Some((snapshot, regions, new_location)) = self.saving.take() else {
            return Task::none();
        };
        match result {
            Ok(saved) => {
                self.diagnostics
                    .time(Code::DocumentSaved, self.started.elapsed());
                let mut notice = if saved.written {
                    "Saved.".to_owned()
                } else {
                    "Already up to date.".to_owned()
                };
                if let Some(backup) = &saved.backup {
                    notice.push_str(&format!(" Previous version: {}", backup.display()));
                }
                if let Some(store) = &mut self.preferences
                    && let Err(error) = store.record_saved_path(saved.file.path())
                {
                    self.diagnostics.count(Code::PreferencesFailed);
                    notice.push_str(&format!(" {error}"));
                }
                self.notice = Some(notice);
                self.file = Some(saved.file);
                self.saved = Some(snapshot);
                self.saved_regions = regions;
                if let Some(pending) = self.after_save.take() {
                    return self.guard(pending);
                }
            }
            Err(error) => {
                self.diagnostics.count(Code::DocumentSaveFailed);
                self.saved = None;
                self.after_save = None;
                self.notice = Some(error.to_string());
                if error.is_conflict() && !new_location {
                    self.show_view(false);
                    self.prompt = Some(Prompt::Conflict);
                }
            }
        }
        Task::none()
    }

    /// Writes the report where the user chose, but never over the document.
    fn write_diagnostics(&mut self, target: &Path) {
        let resolved = target.canonicalize().unwrap_or_else(|_| target.to_owned());
        let source = self.source.as_ref();
        if self.file.as_ref().is_some_and(|f| f.path() == resolved)
            || source.is_some_and(|source| source.protect(target).is_err())
        {
            self.notice = Some("Report not saved. Choose another file.".into());
            return;
        }
        let report = self.diagnostics.report(self.network.strict());
        self.notice = Some(
            match nativefy_documents::save_as(target, &report, false, None) {
                Ok(saved) => match saved.backup {
                    Some(backup) => {
                        format!("Report saved. Previous version: {}", backup.display())
                    }
                    None => "Report saved.".into(),
                },
                Err(error) => format!("Report: {error}"),
            },
        );
    }

    fn edit(&mut self, action: Action) {
        let Action::Edit(edit) = action else {
            // Moving the caret ends a group of typing. Scrolling does not.
            if !matches!(action, Action::Scroll { .. }) {
                self.find.current = None;
                self.session.document.break_undo_group();
            }
            self.session.content.perform(action);
            return;
        };
        if !self.editable() {
            return;
        }
        let typed = matches!(edit, Edit::Insert(_));
        let completes = match &edit {
            Edit::Insert(c) => c.is_whitespace(),
            edit => matches!(edit, Edit::Enter),
        };
        self.session.popup = false;
        let unsupported = match &edit {
            Edit::Insert(c) => is_separator(*c),
            Edit::Paste(pasted) => pasted.contains(|c| c == '\0' || is_separator(c)),
            _ => false,
        };
        if unsupported {
            self.notice = Some("Not added. The text contains NUL or a paragraph separator.".into());
            return;
        }
        let edit = match edit {
            // The widget would always insert LF.
            Edit::Enter => Edit::Paste(Arc::new(self.session.line_ending.as_str().to_owned())),
            Edit::Paste(pasted) if pasted.len() > MAX_BYTES => {
                self.notice = Some(too_large_notice());
                return;
            }
            Edit::Paste(pasted) => Edit::Paste(Arc::new(self.session.line_ending.convert(&pasted))),
            other => other,
        };
        let at = caret(&self.session.content);
        self.session.content.perform(Action::Edit(edit));
        let new = self.session.content.text();
        let before = self.session.document.snapshot();
        if let Some(regions) = &self.session.regions
            && !regions.allow_text(before.text(), &new)
        {
            self.session.content = Buffer::with_text(before.text());
            self.session.move_caret(at);
            self.notice = Some(fixed_notice());
            return;
        }
        // Room is left for a byte order mark.
        if new.len() > MAX_BYTES - 3 && new.len() > self.session.document.text().len() {
            // The caret returns to the start. Its old position may not exist
            // in the rebuilt lines.
            self.session.content = Buffer::with_text(self.session.document.text());
            self.notice = Some(too_large_notice());
        } else if typed {
            let now = Instant::now();
            if self
                .session
                .last_typed
                .is_some_and(|last| now - last > PAUSE)
            {
                self.session.document.break_undo_group();
            }
            self.session.last_typed = Some(now);
            let done = self.session.document.type_text(&new);
            self.session.track(&before, &done);
            self.session
                .analysis
                .rebase(&done, self.session.document.text());
        } else {
            let done = self.session.document.replace_text(&new);
            self.session.track(&before, &done);
            self.session
                .analysis
                .rebase(&done, self.session.document.text());
        }
        if completes {
            self.autocorrect();
        }
    }

    /// Brings the widget in step after undo or redo, with the caret at the
    /// change. Rebuilding reshapes the whole text, so it is the fallback.
    fn show(&mut self, done: Option<Transaction>) {
        let Some(done) = done else { return };
        let new = self.session.document.text();
        self.session.analysis.rebase(&done, new);
        self.session.popup = false;
        let [change] = done.changes() else {
            // The caret stays with its text.
            let mut at = caret(&self.session.content);
            for change in done.changes().iter().rev() {
                if change.range.end <= at {
                    at = at - change.removed.len() + change.inserted.len();
                } else if change.range.start < at {
                    at = change.range.start + change.inserted.len();
                }
            }
            if !done.changes().is_empty() {
                self.session.content = Buffer::with_text(new);
                self.session.move_caret(at);
            }
            return;
        };
        let start = change.range.start;
        let end = start + change.inserted.len();
        // `move_to` keeps a selection. Any motion drops it.
        self.session.content.perform(Action::Move(Motion::Home));
        let cursor = Cursor {
            position: position(&self.session.content, change.range.end),
            selection: (!change.removed.is_empty()).then(|| position(&self.session.content, start)),
        };
        self.session.content.move_to(cursor);
        if !change.inserted.is_empty() {
            let pasted = Arc::new(change.inserted.clone());
            self.session
                .content
                .perform(Action::Edit(Edit::Paste(pasted)));
        } else {
            self.session.content.perform(Action::Edit(Edit::Delete));
        }
        // Positions inside a two byte line ending cannot be expressed.
        if self.session.content.text() != new {
            self.session.content = Buffer::with_text(new);
            self.session.move_caret(end);
        }
    }

    pub fn subscription(&self) -> Subscription<Message> {
        Subscription::batch([
            window::close_requests().map(|_| Message::CloseRequested),
            window::close_events().map(|_| Message::WindowClosed),
            event::listen_with(|event, _status, _window| match event {
                iced::Event::Window(window::Event::Focused) => Some(Message::WindowFocus(true)),
                iced::Event::Window(window::Event::Unfocused) => Some(Message::WindowFocus(false)),
                _ => None,
            }),
        ])
    }

    pub fn view(&self) -> Element<'_, Message> {
        let keys = &self.keys;
        let toolbar = if self.quick.shown {
            self.quick_toolbar()
        } else {
            row![
                button("New").on_press_maybe(self.ready().then_some(Message::New)),
                button("Open").on_press_maybe(self.ready().then_some(Message::Open)),
                button(text(keys.hint("Import", Command::Import)))
                    .on_press_maybe(self.ready().then_some(Message::Import)),
                button("Save").on_press_maybe(self.ready().then_some(Message::Save)),
                button("Save As").on_press_maybe(self.ready().then_some(Message::SaveAs)),
                button("Undo").on_press_maybe(self.editable().then_some(Message::Undo)),
                button("Redo").on_press_maybe(self.editable().then_some(Message::Redo)),
                button(text(keys.hint("Review", Command::Review))).on_press(Message::TogglePanel),
                button(text(keys.hint("Settings", Command::Settings)))
                    .on_press(Message::ToggleSettings),
                button(text(keys.hint("Find", Command::Find))).on_press(Message::OpenFind(false)),
                button(text(keys.hint("Quick Review", Command::Quick)))
                    .on_press(Message::ToggleQuick),
            ]
        }
        .spacing(6)
        .align_y(iced::Center)
        .wrap();
        let toolbar = if self.focus.is_some() {
            let leave = keys.hint("Leave focus mode", Command::Focus);
            row![
                button(text(leave).size(14))
                    .style(button::text)
                    .on_press(Message::ToggleFocus),
            ]
        } else {
            row![crate::logo::view(), toolbar]
                .spacing(8)
                .align_y(iced::Center)
        };

        let look = self.look();

        let editor = text_editor(&self.session.content)
            .id(EDITOR_ID)
            .on_action(Message::Edit)
            .key_binding(binding)
            .padding(Padding::new(PADDING).left(PADDING + look.gutter))
            .font(look.font)
            .size(look.size)
            .line_height(look.spacing)
            .wrapping(look.wrapping)
            .height(Fill);
        let popup = match self.menu {
            Some(_) => Some(self.menu_view()),
            None if self.session.popup => self.popup_view(),
            None => None,
        };
        let editor = Annotated::new(
            editor,
            &self.session.content,
            self.marks(),
            self.session.analysis.active(),
            popup,
            Message::Show,
            Message::Dismiss,
        )
        .look(look)
        .matches(&self.find.matches, self.find.current)
        .menu(self.menu, Message::OpenMenu);

        let location = match &self.file {
            _ if self.quick.shown => self.quick_location(),
            Some(file) => file.path().display().to_string(),
            None => match &self.source {
                Some(source) => format!(
                    "Imported text of {}. Not saved, and never written there.",
                    source.path().display()
                ),
                None => "Untitled".to_owned(),
            },
        };

        let pause = if self.session.analysis.paused() {
            "Resume"
        } else {
            "Pause"
        };
        let checking = row![
            text(self.session.analysis.status()),
            button(text(keys.hint(pause, Command::Pause))).on_press(Message::TogglePause),
            button(text(keys.hint("Check all", Command::CheckAll))).on_press(Message::CheckAll),
            button(text(keys.hint("Next issue", Command::NextIssue))).on_press(Message::Step(true)),
        ]
        .spacing(6)
        .align_y(iced::Center)
        .wrap();

        // Each row keeps its place, so the editor keeps its focus and caret.
        let none = || Element::from(Space::new());
        let prompt = match &self.prompt {
            _ if self.actions => self.actions_view(),
            _ if self.quick.shown => self.quick_prompt().unwrap_or_else(none),
            Some(Prompt::Unsaved(pending)) => column![
                text(format!("Save changes to {}?", self.name())),
                row![
                    button(text(keys.hint("Save", Command::Save))).on_press(Message::Save),
                    button(text(keys.hint("Discard", Command::Discard))).on_press(Message::Discard),
                    self.keep_button(*pending == Pending::Close),
                    button("Cancel (Esc)").on_press(Message::Cancel),
                ]
                .spacing(6),
            ]
            .spacing(8)
            .into(),
            Some(Prompt::Conflict) => row![
                button(text(
                    keys.hint("Discard my changes and reload", Command::Reload)
                ))
                .on_press(Message::Reload),
                button(text(keys.hint("Save As", Command::SaveAs))).on_press(Message::SaveAs),
                button("Cancel (Esc)").on_press(Message::Cancel),
            ]
            .spacing(6)
            .into(),
            None => none(),
        };
        let notice = self.notice.as_ref().map_or_else(none, |n| text(n).into());
        let find = self.find_bar().unwrap_or_else(none);
        let side = match self.side {
            _ if self.find.previewing() => self.replace_view(),
            Side::Review => self.review_view(),
            Side::Settings => self.settings_view(),
            Side::Hidden => none(),
        };

        let status = if self.focus.is_some() {
            none()
        } else {
            column![
                checking,
                text(self.counts_line()).size(13),
                text(location).size(13),
            ]
            .spacing(8)
            .into()
        };
        let page = column![
            toolbar,
            prompt,
            notice,
            find,
            row![Element::from(editor), side].spacing(8).height(Fill),
            status,
        ]
        .spacing(8);

        // The software renderer swaps two buffers. After a theme change it
        // repaints only one of them unless a widget covers the window.
        // It also forgets the soft edge of a text that goes away. So a changed
        // text gives the page another border, which has no width.
        let mut texts = DefaultHasher::new();
        let status = self.session.analysis.status();
        (&self.notice, status, self.counts_line()).hash(&mut texts);
        self.session.analysis.active().hash(&mut texts);
        (self.find.status(), self.find.previewing()).hash(&mut texts);
        (self.actions, self.menu.is_some(), self.focus.is_some()).hash(&mut texts);
        format!("{look:?}").hash(&mut texts);
        let [r, g, b, ..] = texts.finish().to_le_bytes();
        let page = container(page).padding(12).width(Fill).height(Fill).style(
            move |theme: &iced::Theme| {
                container::Style::from(theme.palette().background)
                    .border(iced::border::color(iced::Color::from_rgb8(r, g, b)))
            },
        );
        Listener {
            content: page.into(),
            keys: &self.keys,
            capturing: self.capturing.is_some(),
            actions: self.actions,
        }
        .into()
    }

    pub fn theme(&self) -> Option<iced::Theme> {
        match self.settings.theme {
            Theme::System => None,
            Theme::Light => Some(iced::Theme::Light),
            Theme::Dark => Some(iced::Theme::Dark),
        }
    }
}

fn diagnostics(enabled: bool) -> Diagnostics {
    Diagnostics::new(enabled, Version::parse(nativefy_engine::analyzer_version()))
}

fn too_large_notice() -> String {
    format!(
        "Not added. A document can hold {} MiB at most.",
        MAX_BYTES / (1024 * 1024)
    )
}

fn fixed_notice() -> String {
    "Not changed. In a Word file only the words inside a paragraph can change here. \
     Citations, fields, formulas, tracked changes and breaks stay as they are."
        .into()
}

/// The dialog library reports a missing portal as a cancel.
fn no_dialog_notice() -> String {
    "No file chosen. If no dialog appeared, check that a desktop portal or zenity is installed."
        .into()
}

/// The commands took their keys before. A key with Ctrl must not type.
fn binding(press: KeyPress) -> Option<Binding<Message>> {
    let ctrl = press.modifiers.command() && !press.modifiers.alt();
    Binding::from_key_press(press).filter(|found| !(ctrl && matches!(found, Binding::Insert(_))))
}

/// The widget position of a byte offset of its text. A column is a byte index
/// in its line. The lines are the widget's own, which after edits can differ
/// from a fresh parse of the same text.
fn position(content: &text_editor::Content, offset: usize) -> Position {
    let mut start = 0;
    let mut last = Position { line: 0, column: 0 };
    for (line, found) in content.lines().enumerate() {
        let end = start + found.text.len();
        last = Position {
            line,
            column: offset.clamp(start, end) - start,
        };
        // An unterminated line is joined with LF.
        start = end + found.ending.as_str().len().max(1);
        if offset < start {
            break;
        }
    }
    last
}

/// The byte offset of the caret, near enough to order the analysis.
fn caret(content: &text_editor::Content) -> usize {
    let caret = content.cursor().position;
    let before: usize = content
        .lines()
        .take(caret.line)
        .map(|line| line.text.len() + line.ending.as_str().len().max(1))
        .sum();
    before + caret.column
}

fn pick_open(folder: Option<PathBuf>) -> Task<Option<PathBuf>> {
    pick(move |window| {
        let mut dialog = rfd::AsyncFileDialog::new()
            .set_parent(window)
            .set_title("Open")
            .add_filter(
                "Text, Markdown, Word and OpenDocument",
                &["txt", "md", "markdown", "docx", "odt"],
            )
            .add_filter("All files", &["*"]);
        if let Some(folder) = folder {
            dialog = dialog.set_directory(folder);
        }
        dialog.pick_file()
    })
}

fn pick_import(folder: Option<PathBuf>) -> Task<Option<PathBuf>> {
    pick(move |window| {
        let mut dialog = rfd::AsyncFileDialog::new()
            .set_parent(window)
            .set_title("Import text")
            .add_filter(
                "Documents",
                &["docx", "odt", "tex", "md", "markdown", "txt"],
            )
            .add_filter("All files", &["*"]);
        if let Some(folder) = folder {
            dialog = dialog.set_directory(folder);
        }
        dialog.pick_file()
    })
}

fn pick_save(folder: Option<PathBuf>, name: String) -> Task<Option<PathBuf>> {
    pick(move |window| {
        let mut dialog = rfd::AsyncFileDialog::new()
            .set_parent(window)
            .set_title("Save As")
            .set_file_name(name);
        if let Some(folder) = folder {
            dialog = dialog.set_directory(folder);
        }
        dialog.save_file()
    })
}

/// Runs a dialog attached to the window, off the event loop.
fn pick<F>(open: impl FnOnce(&dyn window::Window) -> F + Send + 'static) -> Task<Option<PathBuf>>
where
    F: Future<Output = Option<rfd::FileHandle>> + Send + 'static,
{
    let mut open = Some(open);
    window::oldest()
        .then(move |id| match (id, open.take()) {
            (Some(id), Some(open)) => window::run(id, open),
            _ => Task::none(),
        })
        .then(|dialog| Task::future(async { dialog.await.map(|file| file.path().to_owned()) }))
}

#[cfg(test)]
mod tests;
