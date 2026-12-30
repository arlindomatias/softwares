//! T04 to T06 for Quick Import, from the command to the saved copy.

use super::*;

fn sample(app: &App) -> PathBuf {
    app.file("a.md", "# Title\n\nSee *teh* cell.\n")
}

fn import(app: &mut App, path: &Path) {
    app.send(Message::Import);
    app.send(Message::ImportPicked(Some(path.to_owned())));
}

#[test]
fn imported_text_is_a_copy_without_a_file() {
    let mut app = App::new();
    let path = sample(&app);
    let before = read(&path);
    import(&mut app, &path);
    assert_eq!(app.text(), "Title\n\nSee teh cell.\n");
    assert_eq!(app.editor.title(), "Text of a.md - Nativefy");
    assert!(notice(&app).starts_with("Imported as plain text"));
    assert!(!app.editor.dirty() && app.editor.file.is_none());

    app.type_in("My ");
    assert!(app.editor.dirty());
    // Save asks for a name, and the original is never one.
    app.send(Message::Save);
    assert!(app.editor.picking);
    let alias = app.path("alias.txt");
    fs::hard_link(&path, &alias).unwrap();
    for target in [&path, &alias] {
        app.send(Message::SavePicked(Some(target.clone())));
        assert!(notice(&app).contains("original of the imported"));
        assert_eq!(read(&path), before);
        assert!(app.editor.dirty() && app.editor.prompt.is_none());
        app.send(Message::SaveAs);
    }
    let copy = app.path("a-text.txt");
    app.send(Message::SavePicked(Some(copy.clone())));
    assert_eq!(read(&copy), "My Title\n\nSee teh cell.\n");
    assert_eq!(app.editor.title(), "a-text.txt - Nativefy");

    // Also not later, when the text has its own file.
    app.type_in("x");
    app.send(Message::SaveAs);
    app.send(Message::SavePicked(Some(path.clone())));
    assert_eq!(read(&path), before);
    app.send(Message::Save);
    assert!(read(&copy).starts_with("My x"));

    // A normal open ends the import. A file with two names is not written.
    fs::remove_file(&alias).unwrap();
    app.open(&path);
    app.type_in("y");
    app.send(Message::Save);
    assert_eq!(read(&path), format!("y{before}"));
}

#[test]
fn unsaved_work_comes_before_an_import() {
    let mut app = App::new();
    let path = sample(&app);
    app.type_in("mine");
    import(&mut app, &path);
    assert!(matches!(app.editor.prompt, Some(Prompt::Unsaved(_))));
    app.send(Message::Cancel);
    assert_eq!(app.text(), "mine");
    import(&mut app, &path);
    app.send(Message::Discard);
    assert_eq!(app.text(), "Title\n\nSee teh cell.\n");
    app.send(Message::New);
    assert_eq!(app.editor.title(), "Untitled - Nativefy");
}

#[test]
fn a_word_file_is_imported_however_it_is_opened() {
    let mut app = App::new();
    app.type_in("mine");
    let bad = app.file("a.docx", "not a package");
    for start in [
        Message::OpenPicked(Some(bad.clone())),
        Message::OpenFile(bad.clone()),
        Message::ImportPicked(Some(bad.clone())),
    ] {
        app.send(start);
        app.send(Message::Discard);
        assert!(notice(&app).contains("damaged"), "{}", notice(&app));
        assert_eq!(app.text(), "mine");
    }
    // Plain text never gets such a name.
    app.send(Message::SaveAs);
    app.send(Message::SavePicked(Some(app.path("b.docx"))));
    assert!(notice(&app).contains("plain text"), "{}", notice(&app));
    assert!(!app.path("b.docx").exists());
}
