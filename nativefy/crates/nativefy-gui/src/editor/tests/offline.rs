//! NAT-012: the offline switch, the diagnostic report and manuscript markers.

use std::process::Command;

use nativefy_core::{Purpose, Refused};
use nativefy_settings::PreferencesStore;

use super::review::{checked, report};
use super::*;

fn settings_file(app: &App) -> PathBuf {
    app.folder.path().join("config/settings.toml")
}

/// A window whose settings file holds `content`.
fn booted_with(content: &str) -> App {
    let mut app = App::new();
    fs::create_dir_all(app.folder.path().join("config")).unwrap();
    fs::write(settings_file(&app), content).unwrap();
    app.editor = Editor::boot(Ok(dirs(&app.folder))).0;
    app
}

fn blocked(app: &App) -> bool {
    app.editor.network.permit(Purpose::UpdateCheck).err() == Some(Refused(Purpose::UpdateCheck))
}

#[test]
fn the_block_is_on_at_first_and_after_damage() {
    let app = App::new();
    assert!(blocked(&app));
    assert!(!app.folder.path().join("config").exists());
    assert!(blocked(&booted_with("garbage")));
}

#[test]
fn the_switch_is_stored_and_survives_a_restart() {
    let mut app = App::new();
    app.send(Message::ToggleSettings);
    app.send(Message::ToggleOffline);
    let permit = app.editor.network.permit(Purpose::Catalog).unwrap();
    let stored = fs::read_to_string(settings_file(&app)).unwrap();
    assert!(stored.contains("strict_offline = false"));
    assert!(!Editor::boot(Ok(dirs(&app.folder))).0.network.strict());
    app.send(Message::ToggleOffline);
    assert!(blocked(&app) && permit.cancelled());
    let again = Editor::boot(Ok(dirs(&app.folder))).0;
    assert!(again.network.strict() && again.settings.strict_offline);
}

#[test]
fn the_switch_fails_closed_when_it_cannot_be_saved() {
    let read_only = |app: &App, on: bool| {
        let folder = app.folder.path().join("config");
        let mode = if on { 0o500 } else { 0o700 };
        fs::set_permissions(folder, fs::Permissions::from_mode(mode)).unwrap();
    };
    // Turning on holds for the session.
    let mut app = booted_with("schema_version = 1\nstrict_offline = false\n");
    assert!(!blocked(&app));
    read_only(&app, true);
    app.send(Message::ToggleSettings);
    app.send(Message::ToggleOffline);
    assert!(blocked(&app) && app.editor.settings.strict_offline);
    assert!(notice(&app).starts_with("Not saved for the next start."));
    read_only(&app, false);
    // Turning off does not happen.
    let mut app = booted_with("schema_version = 1\n");
    fs::create_dir_all(app.folder.path().join("config")).unwrap();
    read_only(&app, true);
    app.send(Message::ToggleSettings);
    app.send(Message::ToggleOffline);
    assert!(blocked(&app) && app.editor.settings.strict_offline);
    assert!(notice(&app).starts_with("Strict Offline Mode stays on."));
    read_only(&app, false);
}

#[test]
fn the_switches_work_by_mouse_and_keyboard_where_shown() {
    use iced::keyboard::Modifiers;
    let physical = |code| Physical::Code(code);
    let keys = [
        ("n", Code::KeyN, Message::ToggleOffline),
        ("d", Code::KeyD, Message::ToggleDiagnostics),
        ("r", Code::KeyR, Message::SaveDiagnostics),
    ];
    for (key, code, expected) in keys {
        let found = shortcut(
            &Key::Character(key.into()),
            physical(code),
            Modifiers::CTRL | Modifiers::SHIFT,
        );
        assert_eq!(format!("{:?}", found.unwrap()), format!("{expected:?}"));
    }
    let mut app = App::new();
    app.send(Message::ToggleOffline);
    app.send(Message::ToggleDiagnostics);
    app.send(Message::SaveDiagnostics);
    assert!(blocked(&app) && app.editor.settings.diagnostics && !app.editor.picking);

    app.send(Message::ToggleSettings);
    for label in ["Strict Offline Mode: on", "Diagnostics: on"] {
        let messages: Vec<Message> = {
            // Tall enough to show the whole panel.
            let mut ui = iced_test::Simulator::with_size(
                iced::Settings::default(),
                iced::Size::new(1024.0, 1200.0),
                app.editor.view(),
            );
            ui.click(label).expect(label);
            ui.into_messages().collect()
        };
        assert_eq!(messages.len(), 1, "{label}");
        messages.into_iter().for_each(|m| app.send(m));
    }
    assert!(!blocked(&app) && !app.editor.settings.diagnostics);
    // Nothing to save while recording is off.
    app.send(Message::SaveDiagnostics);
    assert!(!app.editor.picking);
}

fn save_report(app: &mut App, name: &str) -> String {
    let path = app.path(name);
    app.send(Message::SaveDiagnostics);
    app.send(Message::DiagnosticsPicked(Some(path.clone())));
    assert_eq!(notice(app), "Report saved.");
    read(&path)
}

#[test]
fn the_report_counts_and_is_written_only_on_request() {
    let mut app = App::new();
    let path = app.file("a.txt", "one");
    app.open(&path);
    app.open(&app.path("missing.txt"));
    app.type_in("x");
    app.send(Message::Save);
    app.send(Message::ToggleSettings);
    let report = save_report(&mut app, "report.txt");
    for line in [
        "strict_offline on",
        "app.start count=1 ",
        "document.open count=1 ",
        "document.open_failed count=1 ",
        "document.save count=1 ",
    ] {
        assert!(report.contains(line), "{line}: {report}");
    }
    assert!(!report.contains("a.txt") && !report.contains("missing"));
    // The open document is never overwritten.
    let document = read(&path);
    app.send(Message::SaveDiagnostics);
    app.send(Message::DiagnosticsPicked(Some(path.clone())));
    assert_eq!(notice(&app), "Report not saved. Choose another file.");
    assert_eq!(read(&path), document);
    // Turning it off forgets.
    app.send(Message::ToggleDiagnostics);
    app.send(Message::ToggleDiagnostics);
    assert!(save_report(&mut app, "empty.txt").contains("app.start count=0 "));
}

const MARKER: &str = "Zqxmarkerzq";
/// Only ever in Quick Review, so no file at all may hold it.
const QUICK: &str = "Wvkquickmarkerwv";
const CHILD: &str = "NATIVEFY_MARKER_CHILD";

/// Local actions on a manuscript that holds the marker. The text, the ignored
/// word, the pasted text and the file name must stay in the document only.
fn local_actions() {
    let mut app = App::new();
    let name = format!("{MARKER}name.txt");
    app.paste(&format!(
        "This {MARKER}one is teh {MARKER}two.\n\nplaceholder"
    ));
    let mut app = checked(app).app;
    assert!(
        !app.editor.session.analysis.findings.is_empty(),
        "the worker ran"
    );
    report(&mut app, &[(&format!("{MARKER}one"), "SpellCheck", &[])]);
    app.send(Message::Card(0));
    app.send(Message::Ignore);
    // A refused dictionary entry is not stored.
    app.editor
        .change_terms(|store| store.add(&format!("{MARKER}\ttwo")));
    report(&mut app, &[("teh", "SpellCheck", &["the"])]);
    app.send(Message::Card(0));
    app.send(Message::AddWord);
    app.send(Message::Save);
    app.send(Message::SavePicked(Some(app.path(&name))));
    app.send(Message::ToggleSettings);
    app.send(Message::Dialect(Dialect::EnGb));
    app.send(Message::Theme(Theme::Dark));
    app.open(&app.path(&format!("{MARKER}gone.txt")));

    quick_actions(&mut app);

    let report = save_report(&mut app, "report.txt");
    assert!(report.contains("document.save count=1 "), "{report}");
    assert!(!report.contains(MARKER), "{report}");
    assert!(!report.contains(QUICK), "{report}");
    assert!(
        !holds(app.folder.path(), QUICK),
        "a file holds Quick Review"
    );
    let marker = MARKER.as_bytes();
    let mut stored = 0;
    for folder in ["config", "data"] {
        for entry in fs::read_dir(app.folder.path().join(folder)).unwrap() {
            let bytes = fs::read(entry.unwrap().path()).unwrap();
            assert!(
                !bytes.windows(marker.len()).any(|w| w == marker),
                "{folder}"
            );
            stored += 1;
        }
    }
    assert_eq!(stored, 2, "settings and dictionary were written");
    assert!(
        PreferencesStore::open(&app.folder.path().join("config"))
            .problem()
            .is_none()
    );
    println!("local actions done");
}

/// Everything Quick Review does, with its own marker.
fn quick_actions(app: &mut App) {
    app.editor.focused = true;
    app.primary = Some(format!("This {QUICK} is teh selection."));
    app.send(Message::QuickSelection);
    assert!(app.text().contains(QUICK));
    report(app, &[("teh", "SpellCheck", &["the"])]);
    app.send(Message::Card(0));
    app.send(Message::Accept(0));
    app.send(Message::Undo);
    app.send(Message::Redo);
    report(app, &[(QUICK, "SpellCheck", &[])]);
    app.send(Message::Card(0));
    app.send(Message::Ignore);
    app.send(Message::Save);
    app.send(Message::SaveAs);
    app.clipboard = Some(format!("{QUICK} from the clipboard"));
    app.send(Message::AnalyzeClipboard);
    app.send(Message::CopyQuick);
    assert!(app.clipboard.as_deref().unwrap().contains(QUICK));
    app.type_in(" x");
    app.send(Message::CloseRequested);
    app.send(Message::Cancel);
    app.send(Message::DiscardQuick);
    app.paste(&format!("{QUICK}\u{2029}"));
    app.send(Message::Received(
        Source::Clipboard,
        Some(format!("{QUICK}\0")),
    ));
    app.paste(QUICK);
    app.send(Message::ToggleQuick);
}

fn holds(folder: &std::path::Path, marker: &str) -> bool {
    fs::read_dir(folder).unwrap().any(|entry| {
        let path = entry.unwrap().path();
        if path.is_dir() {
            return holds(&path, marker);
        }
        let bytes = fs::read(path).unwrap();
        bytes.windows(marker.len()).any(|w| w == marker.as_bytes())
    })
}

#[test]
fn markers_stay_out_of_stores_report_and_output() {
    if std::env::var_os(CHILD).is_some() {
        return local_actions();
    }
    // A child process, so that everything written to stdout and stderr is seen.
    let name = "editor::tests::offline::markers_stay_out_of_stores_report_and_output";
    let output = Command::new(std::env::current_exe().unwrap())
        .args([name, "--exact", "--nocapture"])
        .env(CHILD, "1")
        .output()
        .unwrap();
    let all = [output.stdout, output.stderr].concat();
    let all = String::from_utf8_lossy(&all);
    assert!(output.status.success(), "{all}");
    assert!(all.contains("local actions done"), "{all}");
    assert!(!all.contains(MARKER), "{all}");
    assert!(!all.contains(QUICK), "{all}");
}
