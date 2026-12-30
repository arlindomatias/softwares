//! T03 to T05 at the update level. File work runs for real in temporary
//! folders. Dialog answers are sent as messages.

use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::PathBuf;

use iced::advanced::clipboard::Kind as Target;
use iced::futures::StreamExt;
use iced::futures::executor::block_on;
use iced::keyboard::key::{Code, Named, Physical};
use iced::keyboard::{self, Key, Modifiers};
use iced_test::runtime::{Action as Runtime, clipboard, task};
use iced_test::simulator;
use nativefy_settings::Preferences;
use tempfile::TempDir;

use proptest::collection::vec;
use proptest::prelude::*;
use proptest::sample::select;

use super::*;

struct App {
    editor: Editor,
    closed: bool,
    folder: TempDir,
    /// Widget operations waiting for the next frame.
    operations: Vec<Box<dyn iced::advanced::widget::Operation>>,
    /// Synthetic stand-ins for the system selections.
    clipboard: Option<String>,
    primary: Option<String>,
    /// Reads of either of them.
    reads: usize,
}

impl App {
    fn new() -> Self {
        let folder = tempfile::tempdir().unwrap();
        let (editor, task) = Editor::boot(Ok(dirs(&folder)));
        let mut app = Self {
            editor,
            closed: false,
            folder,
            operations: Vec::new(),
            clipboard: None,
            primary: None,
            reads: 0,
        };
        app.run(task);
        app
    }

    /// Runs the update and the file work it starts. Dialogs are not run.
    fn send(&mut self, message: Message) {
        let task = self.editor.update(message);
        self.run(task);
    }

    fn run(&mut self, task: Task<Message>) {
        let Some(mut actions) = task::into_stream(task) else {
            return;
        };
        while let Some(action) = block_on(actions.next()) {
            match action {
                Runtime::Output(message) => self.send(message),
                Runtime::Exit => self.closed = true,
                Runtime::Widget(operation) => self.operations.push(operation),
                Runtime::Clipboard(clipboard::Action::Read { target, channel }) => {
                    self.reads += 1;
                    let _ = channel.send(match target {
                        Target::Standard => self.clipboard.clone(),
                        Target::Primary => self.primary.clone(),
                    });
                }
                Runtime::Clipboard(clipboard::Action::Write { target, contents }) => {
                    assert_eq!(target, Target::Standard, "PRIMARY is never written");
                    self.clipboard = Some(contents);
                }
                // Dropping a window request ends the dialog task.
                _ => {}
            }
        }
    }

    fn act(&mut self, action: Action) {
        self.send(Message::Edit(action));
    }

    fn type_in(&mut self, typed: &str) {
        for c in typed.chars() {
            self.act(Action::Edit(Edit::Insert(c)));
        }
    }

    fn paste(&mut self, pasted: &str) {
        self.act(Action::Edit(Edit::Paste(Arc::new(pasted.to_owned()))));
    }

    fn path(&self, name: &str) -> PathBuf {
        self.folder.path().canonicalize().unwrap().join(name)
    }

    fn file(&self, name: &str, content: &str) -> PathBuf {
        let path = self.path(name);
        fs::write(&path, content).unwrap();
        path
    }

    fn open(&mut self, path: &Path) {
        self.send(Message::Open);
        self.send(Message::OpenPicked(Some(path.to_owned())));
    }

    fn text(&self) -> &str {
        let text = self.editor.session.document.text();
        assert_eq!(
            self.editor.session.content.text(),
            text,
            "widget and core differ"
        );
        text
    }
}

fn dirs(folder: &TempDir) -> Dirs {
    Dirs {
        config: folder.path().join("config"),
        data: folder.path().join("data"),
    }
}

fn read(path: &Path) -> String {
    fs::read_to_string(path).unwrap()
}

fn notice(app: &App) -> &str {
    app.editor.notice.as_deref().unwrap_or("")
}

#[test]
fn starts_with_an_empty_clean_editor() {
    let app = App::new();
    assert_eq!(app.text(), "");
    assert_eq!(app.editor.title(), "Untitled - Nativefy");
    assert_eq!(app.editor.notice, None);
    // Nothing is written by starting.
    assert!(fs::read_dir(app.folder.path()).unwrap().next().is_none());
}

#[test]
fn new_text_is_saved_through_the_dialog() {
    let mut app = App::new();
    app.type_in("Hello");
    assert_eq!(app.editor.title(), "• Untitled - Nativefy");
    app.send(Message::Save);
    assert!(app.editor.picking);
    let path = app.path("a.txt");
    app.send(Message::SavePicked(Some(path.clone())));
    assert_eq!(read(&path), "Hello");
    assert_eq!(app.editor.title(), "a.txt - Nativefy");
    // Typing marks it dirty, undo clears the mark.
    app.type_in("!");
    assert!(app.editor.dirty());
    app.send(Message::Undo);
    assert!(!app.editor.dirty());
}

#[test]
fn unsaved_work_is_kept_until_the_user_decides() {
    for pending in [Message::New, Message::Open, Message::CloseRequested] {
        let mut app = App::new();
        let other = app.file("other.txt", "other");
        app.type_in("draft");
        let ask = |app: &mut App| {
            app.send(pending.clone());
            if matches!(pending, Message::Open) {
                app.send(Message::OpenPicked(Some(other.clone())));
            }
            assert!(matches!(app.editor.prompt, Some(Prompt::Unsaved(_))));
            assert_eq!(app.text(), "draft");
            assert!(!app.closed);
        };

        ask(&mut app);
        // Nothing changes while the prompt waits.
        app.type_in("x");
        app.send(Message::New);
        app.send(Message::Undo);
        app.send(Message::SaveAs);
        app.send(Message::Cancel);
        assert_eq!(app.text(), "draft");
        assert!(app.editor.dirty() && !app.closed);

        // A cancelled save dialog cancels the action.
        ask(&mut app);
        app.send(Message::Save);
        app.send(Message::SavePicked(None));
        assert_eq!(app.text(), "draft");
        assert!(app.editor.after_save.is_none() && !app.closed);

        // A failed save cancels it too.
        ask(&mut app);
        app.send(Message::Save);
        app.send(Message::SavePicked(Some(app.path("missing/a.txt"))));
        assert_eq!(app.text(), "draft");
        assert!(app.editor.dirty() && !app.closed, "{}", notice(&app));
        // A later save must not run the forgotten action.
        app.send(Message::Save);
        app.send(Message::SavePicked(Some(app.path("later.txt"))));
        assert_eq!(app.text(), "draft");
        assert!(!app.closed);

        app.type_in("!");
        app.send(pending.clone());
        if matches!(pending, Message::Open) {
            app.send(Message::OpenPicked(Some(other.clone())));
        }
        app.send(Message::Save);
        assert_eq!(read(&app.path("later.txt")), "draft!");
        match pending {
            Message::New => assert_eq!(app.text(), ""),
            Message::Open => assert_eq!(app.text(), "other"),
            _ => assert!(app.closed),
        }
    }
}

#[test]
fn discard_loses_only_the_buffer() {
    let mut app = App::new();
    let path = app.file("a.txt", "on disk");
    app.open(&path);
    app.type_in("x");
    app.send(Message::CloseRequested);
    assert!(!app.closed);
    app.send(Message::Discard);
    assert!(app.closed);
    assert_eq!(read(&path), "on disk");
}

#[test]
fn a_clean_window_closes_at_once() {
    let mut app = App::new();
    app.send(Message::CloseRequested);
    assert!(app.closed);
}

#[test]
fn untouched_sources_are_not_rewritten() {
    let mut app = App::new();
    let source = "\u{FEFF}# T\r\n\nmixed\rend";
    let path = app.file("a.md", source);
    app.open(&path);
    assert_eq!(app.text(), &source[3..]);
    app.act(Action::Move(Motion::DocumentEnd));
    app.send(Message::Save);
    assert_eq!(read(&path), source);
    assert!(!app.editor.dirty());
    assert!(notice(&app).starts_with("Already"), "{}", notice(&app));
}

#[test]
fn enter_and_paste_use_the_ending_of_the_document() {
    for ending in ["\n", "\r\n", "\r"] {
        let mut app = App::new();
        let path = app.file("a.txt", &format!("\u{FEFF}ab{ending}cd{ending}"));
        app.open(&path);
        app.act(Action::Move(Motion::End));
        app.act(Action::Edit(Edit::Enter));
        app.paste("1\n2\r\n3\r4");
        app.send(Message::Save);
        let expected = ["ab", "1", "2", "3", "4", "cd", ""].join(ending);
        assert_eq!(read(&path), format!("\u{FEFF}{expected}"), "{ending:?}");
    }
}

#[test]
fn the_byte_order_mark_cannot_be_deleted() {
    let mut app = App::new();
    let path = app.file("a.txt", "\u{FEFF}text");
    app.open(&path);
    app.act(Action::Move(Motion::DocumentStart));
    app.act(Action::Edit(Edit::Backspace));
    app.act(Action::SelectAll);
    app.act(Action::Edit(Edit::Delete));
    assert_eq!(app.text(), "");
    app.send(Message::Save);
    assert_eq!(read(&path), "\u{FEFF}");
}

#[test]
fn unusable_files_leave_the_document_alone() {
    let mut app = App::new();
    app.type_in("mine");
    let bad = app.path("bad.txt");
    fs::write(&bad, b"caf\xE9").unwrap();
    app.open(&bad);
    app.send(Message::Discard);
    assert_eq!(app.text(), "mine");
    assert!(notice(&app).contains("not valid UTF-8"));
    assert!(app.editor.dirty() && app.editor.file.is_none());
}

#[test]
fn a_changed_file_offers_reload_save_as_or_cancel() {
    let mut app = App::new();
    let path = app.file("a.txt", "opened");
    app.open(&path);
    app.type_in("mine ");
    fs::write(&path, "theirs").unwrap();

    app.send(Message::Save);
    assert_eq!(app.editor.prompt, Some(Prompt::Conflict));
    assert!(app.editor.dirty());
    app.send(Message::Cancel);
    assert_eq!(app.text(), "mine opened");
    assert_eq!(read(&path), "theirs");

    app.send(Message::Save);
    app.send(Message::SaveAs);
    app.send(Message::SavePicked(Some(app.path("copy.txt"))));
    assert_eq!(read(&app.path("copy.txt")), "mine opened");
    assert_eq!(read(&path), "theirs");

    app.type_in("x");
    fs::write(app.path("copy.txt"), "newer").unwrap();
    app.send(Message::Save);
    app.send(Message::Reload);
    assert_eq!(app.text(), "newer");
    assert!(!app.editor.dirty());
}

#[test]
fn closing_is_possible_during_a_conflict() {
    let mut app = App::new();
    let path = app.file("a.txt", "opened");
    app.open(&path);
    fs::remove_file(&path).unwrap();
    app.send(Message::Save);
    // The buffer is the only copy now.
    assert!(app.editor.dirty());
    app.send(Message::CloseRequested);
    assert!(matches!(app.editor.prompt, Some(Prompt::Unsaved(_))));
    assert!(!app.closed);
}

#[test]
fn a_read_only_file_keeps_the_buffer_dirty() {
    let mut app = App::new();
    let path = app.file("a.txt", "old");
    app.open(&path);
    app.type_in("new ");
    fs::set_permissions(&path, fs::Permissions::from_mode(0o400)).unwrap();
    app.send(Message::Save);
    assert!(app.editor.dirty());
    assert!(notice(&app).contains("read-only"), "{}", notice(&app));
    assert_eq!(app.editor.prompt, None);
    assert_eq!(read(&path), "old");
}

#[test]
fn the_backup_location_is_shown() {
    let mut app = App::new();
    let path = app.file("a.md", "old");
    app.open(&path);
    app.type_in("new ");
    app.send(Message::Save);
    let backup = app.path("a.backup-1.md");
    assert!(notice(&app).contains(backup.to_str().unwrap()));
    assert_eq!(read(&backup), "old");
}

#[test]
fn text_typed_during_a_save_stays_dirty() {
    let mut app = App::new();
    let path = app.file("a.txt", "");
    app.open(&path);
    app.type_in("one");
    let save = app.editor.update(Message::Save);
    app.type_in(" two");
    // Closing now waits for the save and then asks about the rest.
    app.send(Message::CloseRequested);
    assert!(!app.closed);
    app.run(save);
    assert_eq!(read(&path), "one");
    assert!(app.editor.dirty() && !app.closed);
    assert!(matches!(app.editor.prompt, Some(Prompt::Unsaved(_))));
}

#[test]
fn a_late_save_dialog_never_saves_another_document() {
    let mut app = App::new();
    let target = app.file("target.txt", "keep");
    app.type_in("draft");
    app.send(Message::Save);
    let id = app.editor.session.document.id();
    // The document is replaced while the dialog is open.
    let _ = app.editor.perform(Pending::New);
    assert_ne!(app.editor.session.document.id(), id);
    app.send(Message::SavePicked(Some(target.clone())));
    assert_eq!(read(&target), "keep");
}

#[test]
fn a_save_that_starts_under_a_prompt_answers_it() {
    let mut app = App::new();
    app.type_in("draft");
    app.send(Message::Save);
    app.send(Message::CloseRequested);
    assert!(app.editor.prompt.is_some());
    app.send(Message::SavePicked(Some(app.path("a.txt"))));
    assert_eq!(read(&app.path("a.txt")), "draft");
    assert!(app.closed);
    assert_eq!(app.editor.prompt, None);
}

#[test]
fn edits_wait_while_a_file_opens() {
    let mut app = App::new();
    let path = app.file("a.txt", "loaded");
    let load = app.editor.update(Message::OpenPicked(Some(path)));
    app.type_in("lost");
    app.run(load);
    assert_eq!(app.text(), "loaded");
}

#[test]
fn nul_and_oversized_pastes_are_refused() {
    let mut app = App::new();
    app.type_in("a");
    app.paste("b\0");
    assert_eq!(app.text(), "a");
    assert!(notice(&app).contains("NUL"));
    for separator in ['\u{1C}', '\u{85}', '\u{2029}'] {
        app.paste(&format!("b{separator}\u{5E9}"));
        app.act(Action::Edit(Edit::Insert(separator)));
        assert_eq!(app.text(), "a");
    }
    app.paste(&"x".repeat(MAX_BYTES - 3));
    assert_eq!(app.text(), "a");
    assert!(notice(&app).contains("1 MiB"));
}

#[test]
fn typing_is_undone_by_word_and_after_pauses() {
    let mut app = App::new();
    app.type_in("one two");
    app.send(Message::Undo);
    assert_eq!(app.text(), "one ");
    app.send(Message::Redo);
    assert_eq!(app.text(), "one two");

    // A pause.
    app.editor.session.last_typed = Some(Instant::now() - PAUSE * 2);
    app.type_in("s");
    app.send(Message::Undo);
    assert_eq!(app.text(), "one two");

    // A caret move.
    app.type_in("a");
    app.act(Action::Move(Motion::Left));
    app.act(Action::Move(Motion::Right));
    app.type_in("b");
    app.send(Message::Undo);
    assert_eq!(app.text(), "one twoa");

    // Enter is a step of its own.
    app.act(Action::Edit(Edit::Enter));
    app.send(Message::Undo);
    assert_eq!(app.text(), "one twoa");
}

#[test]
fn undo_puts_the_caret_at_the_change() {
    let mut app = App::new();
    let path = app.file("a.txt", "é first\r\nsecond\r\nthird");
    app.open(&path);
    app.act(Action::Move(Motion::Down));
    app.act(Action::Move(Motion::End));
    app.type_in("!");
    app.send(Message::Undo);
    app.type_in("?");
    assert_eq!(app.text(), "é first\r\nsecond?\r\nthird");
}

#[test]
fn byte_offsets_match_widget_positions() {
    for source in [
        "",
        "a",
        "é\r\n世界\rx\n\ry\n",
        "\n\n",
        "a\n\r\nb",
        "p\u{2028}q\u{c}r\n",
    ] {
        let content: text_editor::Content = text_editor::Content::with_text(source);
        assert_eq!(content.text(), source, "{source:?}");
        for (offset, _) in source.char_indices().chain([(source.len(), ' ')]) {
            let at = position(&content, offset);
            let line = content.line(at.line).expect("the line exists");
            assert!(line.text.is_char_boundary(at.column), "{source:?} {offset}");
            let before: usize = (0..at.line)
                .map(|i| {
                    let line = content.line(i).unwrap();
                    line.text.len() + line.ending.as_str().len()
                })
                .sum();
            // Inside a two byte ending the caret goes to the end of the line.
            assert!(before + at.column <= offset && offset <= before + at.column + 1);
        }
    }
}

#[test]
fn the_last_saved_file_reopens_only_after_opt_in() {
    let mut app = App::new();
    let path = app.file("a.txt", "kept");
    app.open(&path);
    app.type_in("x");
    app.send(Message::Save);
    assert!(
        !app.path("config").exists(),
        "nothing stored without opt-in"
    );

    let config = dirs(&app.folder).config;
    let opted_in = Preferences {
        reopen_last_file: true,
        ..Preferences::default()
    };
    PreferencesStore::open(&config).save(opted_in).unwrap();
    let (editor, _) = Editor::boot(Ok(dirs(&app.folder)));
    app.editor = editor;
    assert_eq!(app.text(), "", "nothing was saved since opting in");
    app.open(&path);
    app.type_in("y");
    app.send(Message::Save);

    let (editor, task) = Editor::boot(Ok(dirs(&app.folder)));
    app.editor = editor;
    app.run(task);
    assert_eq!(app.text(), "yxkept");
    assert!(!app.editor.dirty());

    fs::remove_file(&path).unwrap();
    let (editor, _) = Editor::boot(Ok(dirs(&app.folder)));
    assert!(editor.notice.unwrap().contains("no longer available"));
    let (editor, _) = Editor::boot(Ok(dirs(&app.folder)));
    assert_eq!(editor.notice, None);
}

#[test]
fn damaged_preferences_are_reported_and_kept() {
    let mut app = App::new();
    let config = dirs(&app.folder).config;
    fs::create_dir(&config).unwrap();
    fs::write(config.join("settings.toml"), "nonsense").unwrap();
    let (editor, _) = Editor::boot(Ok(dirs(&app.folder)));
    app.editor = editor;
    assert!(notice(&app).contains("damaged"));
    app.type_in("x");
    app.send(Message::Save);
    app.send(Message::SavePicked(Some(app.path("a.txt"))));
    assert_eq!(read(&app.path("a.txt")), "x");
    assert_eq!(read(&config.join("settings.toml")), "nonsense");
}

#[test]
fn every_store_problem_is_reported_and_the_editor_still_works() {
    let mut app = App::new();
    let dirs_now = dirs(&app.folder);
    fs::create_dir(&dirs_now.config).unwrap();
    fs::create_dir(&dirs_now.data).unwrap();
    let database = dirs_now.data.join("user.db");
    fs::write(&database, "nonsense").unwrap();
    let settings = dirs_now.config.join("settings.toml");
    let gone = "schema_version = 1\nreopen_last_file = true\nlast_file = \"/nowhere/a.txt\"\n";
    for (content, other) in [("nonsense", "settings.toml"), (gone, "no longer available")] {
        fs::write(&settings, content).unwrap();
        let (editor, _) = Editor::boot(Ok(dirs(&app.folder)));
        app.editor = editor;
        assert!(notice(&app).contains("user.db"), "{}", notice(&app));
        assert!(notice(&app).contains(other), "{}", notice(&app));
        app.type_in("x");
        assert_eq!(app.text(), "x");
        assert_eq!(read(&database), "nonsense");
    }
}

#[test]
fn keys_reach_the_focused_editor() {
    let (mut editor, _) = Editor::boot(Err(nativefy_settings::Error::NoHome));
    let pressed = |key: &str, code, modifiers| {
        iced::Event::Keyboard(keyboard::Event::KeyPressed {
            key: Key::Character(key.into()),
            modified_key: Key::Character(key.into()),
            physical_key: Physical::Code(code),
            location: keyboard::Location::Standard,
            modifiers,
            repeat: false,
            text: Some(key.into()),
        })
    };
    let messages = {
        let mut ui = simulator(editor.view());
        ui.click(iced_test::selector::id(EDITOR_ID)).unwrap();
        ui.typewrite("so");
        ui.simulate([
            pressed("s", Code::KeyS, Modifiers::CTRL),
            pressed("z", Code::KeyZ, Modifiers::CTRL),
            pressed("Z", Code::KeyZ, Modifiers::CTRL | Modifiers::SHIFT),
        ]);
        ui.into_messages().collect::<Vec<_>>()
    };
    let shortcuts: Vec<String> = messages
        .iter()
        .filter(|m| !matches!(m, Message::Edit(_)))
        .map(|m| format!("{m:?}"))
        .collect();
    assert_eq!(shortcuts, ["Save", "Undo", "Redo"]);
    let typed: Vec<Message> = messages
        .into_iter()
        .filter(|m| matches!(m, Message::Edit(Action::Edit(_))))
        .collect();
    assert_eq!(typed.len(), 2, "a shortcut must not type");
    for message in typed {
        let _ = editor.update(message);
    }
    assert_eq!(editor.session.document.text(), "so");
}

fn shortcut(key: &Key, physical: Physical, modifiers: Modifiers) -> Option<Message> {
    Keymap::default().message(&Press {
        key: key.clone(),
        physical,
        modifiers,
    })
}

#[test]
fn shortcuts() {
    let map = |key: &str, modifiers| {
        shortcut(
            &Key::Character(key.into()),
            Physical::Code(Code::KeyQ),
            modifiers,
        )
        .map(|m| format!("{m:?}"))
    };
    let ctrl = Modifiers::CTRL;
    assert_eq!(map("n", ctrl).unwrap(), "New");
    assert_eq!(map("o", ctrl).unwrap(), "Open");
    assert_eq!(map("s", ctrl).unwrap(), "Save");
    assert_eq!(map("S", ctrl | Modifiers::SHIFT).unwrap(), "SaveAs");
    assert_eq!(map("y", ctrl).unwrap(), "Redo");
    assert_eq!(map("s", Modifiers::default()), None);
    assert_eq!(map("s", ctrl | Modifiers::ALT), None);
    let escape = shortcut(
        &Key::Named(Named::Escape),
        Physical::Code(Code::Escape),
        Modifiers::default(),
    );
    assert!(matches!(escape, Some(Message::Cancel)));
}

const PIECES: &[&str] = &[
    "\u{5E9}",
    "\u{627}",
    "\u{200F}",
    "\u{200E}",
    "\u{202E}",
    "\u{202D}",
    "\u{2067}",
    "\u{2066}",
    "\u{2069}",
    "\u{202C}",
    "\u{1F}",
    "\u{1}",
    "\u{7f}",
    "\u{9C}",
    "\u{300}",
    "\u{200D}",
    "\u{FE0F}",
    "1",
    "(",
    ")",
    "\u{661}",
    "\u{2028}",
    "\u{FFFD}",
    "\u{10FFFF}",
    "\u{E000}",
    "fi",
    "\u{915}\u{94D}",
    "a",
    " ",
    "é",
    "e\u{301}",
    "👨\u{200D}👩",
    "世",
    "\t",
    "\u{2028}",
    "\u{b}",
    "\u{c}",
    "\n",
    "\r\n",
    "\r",
    "\n\r",
    "\u{FEFF}",
    "ש",
];

fn action() -> impl Strategy<Value = Action> {
    prop_oneof![
        select(vec![
            Motion::Left,
            Motion::Right,
            Motion::Up,
            Motion::Down,
            Motion::Home,
            Motion::End,
            Motion::DocumentStart,
            Motion::DocumentEnd,
            Motion::WordRight,
        ])
        .prop_flat_map(|m| select(vec![Action::Move(m), Action::Select(m)])),
        Just(Action::SelectWord),
        Just(Action::SelectLine),
        select(vec![
            Action::Edit(Edit::Enter),
            Action::Edit(Edit::Backspace),
            Action::Edit(Edit::Delete),
            Action::Edit(Edit::Insert('x')),
            Action::Edit(Edit::Paste(Arc::new("p\nq\n".into()))),
        ]),
    ]
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(512))]

    /// The widget never changes bytes away from the caret.
    #[test]
    fn edits_stay_local_and_undo_restores_the_source(
        source in vec(select(PIECES), 0..16).prop_map(|p| p.concat()),
        actions in vec(prop_oneof![
            6 => action().prop_map(Message::Edit),
            1 => Just(Message::Undo),
            1 => Just(Message::Redo),
        ], 0..24),
    ) {
        let (mut editor, _) = Editor::boot(Err(nativefy_settings::Error::NoHome));
        editor.replace(&source);
        for action in actions {
            let selected = editor.session.content.selection().map_or(0, |s| s.len());
            let before = editor.session.document.text().to_owned();
            let edit = matches!(&action, Message::Edit(a) if a.is_edit());
            let moved = matches!(&action, Message::Edit(a) if !a.is_edit());
            let _ = editor.update(action.clone());
            let after = editor.session.document.text().to_owned();
            prop_assert_eq!(&editor.session.content.text(), &after);
            if !edit {
                if moved {
                    prop_assert_eq!(&after, &before);
                }
                continue;
            }
            // What changed, as the shortest single span.
            let start = before.bytes().zip(after.bytes()).take_while(|(a, b)| a == b).count();
            let end = before.as_bytes()[start..]
                .iter()
                .rev()
                .zip(after.as_bytes()[start..].iter().rev())
                .take_while(|(a, b)| a == b)
                .count();
            let removed = before.len() - start - end;
            let added = after.len() - start - end;
            // One grapheme or line ending at most, unless selected.
            // A selection is reported with LF, so CRLF counts once there.
            let most = 2 * selected + 48;
            prop_assert!(removed <= most, "{:?}: {:?} -> {:?}", action, before, after);
            prop_assert!(added <= 6, "{:?}: {:?} -> {:?}", action, before, after);
        }
        for redo in [false, true] {
            loop {
                let revision = editor.session.document.revision();
                let _ = editor.update(if redo { Message::Redo } else { Message::Undo });
                prop_assert_eq!(&editor.session.content.text(), editor.session.document.text());
                if editor.session.document.revision() == revision {
                    break;
                }
            }
            if !redo {
                prop_assert_eq!(editor.session.document.text(), &source);
            }
        }
    }
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(256))]
    #[test]
    fn any_accepted_text_can_be_shown(
        source in vec(prop_oneof![any::<char>(), proptest::char::range('\0', '\u{2100}')], 0..40),
    ) {
        let source: String = source.into_iter().filter(|&c| c != '\0' && !is_separator(c)).collect();
        let (mut editor, _) = Editor::boot(Err(nativefy_settings::Error::NoHome));
        editor.replace(&source);
        let mut ui = simulator(editor.view());
        ui.click(iced_test::selector::id(EDITOR_ID)).unwrap();
        prop_assert_eq!(editor.session.content.text(), source);
    }
}

#[test]
fn undo_edits_the_widget_without_rebuilding_a_selection_away() {
    let mut app = App::new();
    let path = app.file("a.txt", "one\r\ntwo\r\n");
    app.open(&path);
    app.type_in("x");
    app.act(Action::SelectAll);
    app.send(Message::Undo);
    assert_eq!(app.text(), "one\r\ntwo\r\n");
    assert_eq!(app.editor.session.content.selection(), None);
    app.act(Action::SelectAll);
    app.send(Message::Redo);
    assert_eq!(app.text(), "xone\r\ntwo\r\n");
    app.type_in("y");
    assert_eq!(app.text(), "xyone\r\ntwo\r\n");
}

/// The reports of a real worker, fed back until one revision is complete.
struct Checked {
    app: App,
    reports: iced::futures::stream::BoxStream<'static, Runtime<Message>>,
}

impl Checked {
    fn new() -> Self {
        Self::of(App::new())
    }

    fn of(mut app: App) -> Self {
        let reports = app.editor.start_analysis(None);
        Self {
            app,
            reports: task::into_stream(reports).unwrap(),
        }
    }

    fn next(&mut self) -> Message {
        match block_on(self.reports.next()) {
            Some(Runtime::Output(message)) => message,
            _ => panic!("the report stream ended"),
        }
    }

    fn settle(&mut self) {
        while self.status() == "Checking…" {
            let message = self.next();
            self.app.send(message);
        }
    }

    fn status(&self) -> String {
        self.app.editor.session.analysis.status()
    }

    fn found(&self) -> Vec<&str> {
        let findings = &self.app.editor.session.analysis.findings;
        let document = &self.app.editor.session.document;
        for finding in findings {
            assert_eq!(finding.revision, document.revision());
            assert_eq!(&document.text()[finding.range.clone()], finding.expected);
        }
        findings.iter().map(|f| f.expected.as_str()).collect()
    }
}

#[test]
fn edits_are_checked_and_the_status_is_never_clean_early() {
    let mut checked = Checked::new();
    checked.settle();
    assert_eq!(checked.status(), "No issues found.");

    checked.app.paste("We saw teh cell.");
    assert_eq!(checked.status(), "Checking…");
    checked.settle();
    assert_eq!(checked.status(), "1 possible issue found.");
    assert_eq!(checked.found(), ["teh"]);

    // The finding moves with the text while the new revision is checked.
    checked.app.act(Action::Move(Motion::DocumentStart));
    checked.app.paste("Teh end. ");
    assert_eq!(checked.status(), "Checking…");
    assert_eq!(checked.found(), ["teh"]);
    checked.settle();
    assert_eq!(checked.status(), "2 possible issues found.");
    assert_eq!(checked.found(), ["Teh", "teh"]);

    checked.app.send(Message::Undo);
    assert_eq!(checked.found(), ["teh"]);
    checked.settle();
    checked.app.send(Message::New);
    checked.app.send(Message::Discard);
    assert!(checked.found().is_empty());
    assert_eq!(checked.status(), "Checking…");
    checked.settle();
    assert_eq!(checked.status(), "No issues found.");
}

#[test]
fn a_report_for_an_older_revision_is_dropped() {
    let mut checked = Checked::new();
    checked.settle();
    checked.app.paste("teh");
    let old = loop {
        match checked.next() {
            Message::Analyzed(report)
                if report.revision == checked.app.editor.session.document.revision() =>
            {
                break report;
            }
            _ => {}
        }
    };
    checked.app.type_in(" x");
    checked.app.send(Message::Analyzed(old));
    assert_eq!(checked.status(), "Checking…");
    assert!(checked.found().is_empty());
}

#[test]
fn pause_and_full_check_keys_reach_the_focused_editor() {
    let (mut editor, _) = Editor::boot(Err(nativefy_settings::Error::NoHome));
    let press = |modifiers| shortcut(&Key::Named(Named::F7), Physical::Code(Code::F7), modifiers);
    assert!(matches!(press(Modifiers::empty()), Some(Message::CheckAll)));
    assert!(matches!(
        press(Modifiers::SHIFT),
        Some(Message::TogglePause)
    ));
    assert!(press(Modifiers::CTRL).is_none());

    let _ = editor.update(Message::TogglePause);
    assert_eq!(editor.session.analysis.status(), "Checking paused.");
    let _ = editor.update(Message::CheckAll);
    assert_eq!(editor.session.analysis.status(), "Checking…");
}

/// Run in release with `--ignored --nocapture`. "busy" times each keystroke
/// while the worker is in a full check.
#[test]
#[ignore = "timing"]
fn keystroke_cost() {
    for words in [1_000, 10_000, 50_000] {
        for mode in ["off", "on", "busy"] {
            let (mut editor, _) = Editor::boot(Err(nativefy_settings::Error::NoHome));
            let _reports = (mode != "off").then(|| editor.start_analysis(None));
            let paragraph = "We saw teh results and they was clear. ".repeat(12) + "\n\n";
            let text = paragraph.repeat(words / 96);
            let _ = editor.update(Message::Edit(Action::Edit(Edit::Paste(Arc::new(text)))));
            // The first check loads the rules.
            std::thread::sleep(Duration::from_secs(if mode == "busy" { 3 } else { 0 }));
            let mut times: Vec<f64> = (0..200)
                .map(|_| {
                    if mode == "busy" {
                        let _ = editor.update(Message::CheckAll);
                        std::thread::sleep(Duration::from_millis(5));
                    }
                    let start = Instant::now();
                    let _ = editor.update(Message::Edit(Action::Edit(Edit::Insert('a'))));
                    start.elapsed().as_secs_f64() * 1e3
                })
                .collect();
            times.sort_by(f64::total_cmp);
            println!(
                "{words} words, analysis {mode}: p50 {:.3} ms, p95 {:.3} ms",
                times[99], times[189]
            );
        }
    }
}

mod actions;
mod controls;
mod desktop;
mod find;
mod import;
mod offline;
mod packs;
mod quick;
mod resident;
mod review;
mod screen;
mod view;
mod word;

/// Run in release with `--ignored --nocapture`. One keystroke is the update,
/// the new view, its layout and the draw calls. Pixels are not rasterized.
#[test]
#[ignore = "timing"]
fn frame_cost() {
    for (words, name) in [
        (1_000, "a.txt"),
        (10_000, "a.txt"),
        (50_000, "a.txt"),
        (50_000, "a.md"),
    ] {
        let paragraph = "We saw teh results and they was clear. ".repeat(12) + "\n\n";
        let mut checked = Checked::new();
        let path = checked.app.file(name, &paragraph.repeat(words / 96));
        checked.app.open(&path);
        checked.settle();
        let found = checked.app.editor.session.analysis.findings.len();
        let mut screen = screen::Screen::new(1280.0, 800.0);
        let mut operations = Vec::new();
        screen.frame(&checked.app.editor, None, &[], &mut operations);
        let mut times: Vec<f64> = (0..200)
            .map(|_| {
                let start = Instant::now();
                checked.app.type_in("a");
                screen.frame(&checked.app.editor, None, &[], &mut operations);
                start.elapsed().as_secs_f64() * 1e3
            })
            .collect();
        times.sort_by(f64::total_cmp);
        println!(
            "{words} words {name}, {found} findings: p50 {:.3} ms, p95 {:.3} ms",
            times[99], times[189]
        );
    }
}
