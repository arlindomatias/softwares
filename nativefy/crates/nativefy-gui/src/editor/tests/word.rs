//! T05 and T06 in the window: a Word file from opening to the saved file.

use std::io::{Read, Write};

use zip::write::SimpleFileOptions;
use zip::{ZipArchive, ZipWriter};

use super::review::checked;
use super::*;

const MAIN: &str = "word/document.xml";

/// Two paragraphs. The citation holds a word that would be reported.
fn document(app: &App) -> PathBuf {
    let run = |format: &str, text: &str| {
        format!(r#"<w:r><w:rPr>{format}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>"#)
    };
    let mark = |kind: &str| format!(r#"<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>"#);
    let main = [
        r#"<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p>"#,
        &run("<w:b/>", "We recieved"),
        &run("", " cells "),
        &mark("begin"),
        "<w:r><w:instrText>ADDIN X</w:instrText></w:r>",
        &mark("separate"),
        &run("", "(recieved 2020)"),
        &mark("end"),
        &run("", " here."),
        "</w:p><w:p>",
        &run("", "The end."),
        "</w:p></w:body></w:document>",
    ]
    .concat();
    let rels = r#"<Relationships><Relationship Type="http://x/officeDocument" Target="word/document.xml"/></Relationships>"#;
    let path = app.path("a.docx");
    let mut zip = ZipWriter::new(fs::File::create(&path).unwrap());
    for (name, text) in [("_rels/.rels", rels), (MAIN, &main)] {
        zip.start_file(name, SimpleFileOptions::default()).unwrap();
        zip.write_all(text.as_bytes()).unwrap();
    }
    zip.finish().unwrap();
    path
}

fn main_part(path: &Path) -> String {
    let mut zip = ZipArchive::new(fs::File::open(path).unwrap()).unwrap();
    let mut text = String::new();
    zip.by_name(MAIN)
        .unwrap()
        .read_to_string(&mut text)
        .unwrap();
    text
}

const TEXT: &str = "We recieved cells (recieved 2020) here.\n\nThe end.\n";

fn opened() -> (App, PathBuf) {
    let mut app = App::new();
    let path = document(&app);
    app.open(&path);
    assert_eq!(app.text(), TEXT);
    (app, path)
}

/// Types at a place.
fn type_at(app: &mut App, at: usize, typed: &str) {
    app.editor.session.move_caret(at);
    app.type_in(typed);
}

#[test]
fn a_word_file_is_corrected_saved_and_undone() {
    let (app, path) = opened();
    let original = fs::read(&path).unwrap();
    assert_eq!(app.editor.title(), "a.docx - Nativefy");
    assert!(notice(&app).contains("Saving keeps the formatting"));
    let mut checked = checked(app);
    let app = &mut checked.app;
    // Only the word outside of the citation is reported.
    let words: Vec<_> = app
        .editor
        .session
        .analysis
        .findings
        .iter()
        .map(|f| f.range.clone())
        .collect();
    assert_eq!(words, vec![3..11; 1]);
    app.send(Message::Step(true));
    app.send(Message::Accept(0));
    assert_eq!(app.text(), TEXT.replacen("recieved", "received", 1));
    app.send(Message::Save);
    assert!(notice(app).starts_with("Saved."), "{}", notice(app));
    assert!(!app.editor.dirty());
    let main = main_part(&path);
    assert!(main.contains(r#"<w:b/></w:rPr><w:t xml:space="preserve">We received<"#));
    assert!(main.contains("(recieved 2020)") && main.contains("ADDIN X"));

    app.send(Message::Undo);
    assert_eq!(app.text(), TEXT);
    app.send(Message::Save);
    assert_eq!(fs::read(&path).unwrap(), original);
    app.send(Message::Redo);
    app.send(Message::Save);
    assert_eq!(main_part(&path), main);
    app.send(Message::Save);
    assert!(notice(app).starts_with("Already"));
}

#[test]
fn fixed_parts_refuse_every_kind_of_edit() {
    let (mut app, path) = opened();
    let citation = TEXT.find("2020").unwrap();
    type_at(&mut app, citation, "x");
    assert_eq!(app.text(), TEXT);
    assert!(notice(&app).starts_with("Not changed."), "{}", notice(&app));
    assert_eq!(
        caret(&app.editor.session.content),
        citation,
        "the caret stays"
    );
    app.act(Action::Edit(Edit::Backspace));
    app.act(Action::Edit(Edit::Enter));
    app.editor.session.move_caret(2);
    app.act(Action::Edit(Edit::Enter));
    app.paste("one\ntwo");
    app.act(Action::SelectAll);
    app.act(Action::Edit(Edit::Delete));
    assert_eq!(app.text(), TEXT);
    assert!(!app.editor.dirty());

    // Replace all leaves the citation.
    app.send(Message::OpenFind(true));
    app.send(Message::FindPattern("recieved".into()));
    app.send(Message::FindWith("got".into()));
    app.send(Message::ReplaceAll);
    app.send(Message::ReplaceAll);
    assert_eq!(app.text(), TEXT.replacen("recieved", "got", 1));
    assert!(
        notice(&app).contains("Not replaced: 1 match"),
        "{}",
        notice(&app)
    );
    let end = app.text().find("end").unwrap();
    type_at(&mut app, end, "very ");
    app.send(Message::Save);
    let main = main_part(&path);
    assert!(main.contains(">We got<") && main.contains(">The very end.<"));
}

#[test]
fn a_word_file_stays_one_through_the_other_ways() {
    let (mut app, path) = opened();
    type_at(&mut app, 0, "Now ");
    // Quick Review in between.
    app.send(Message::ToggleQuick);
    app.paste("Other\ntext");
    app.send(Message::ToggleQuick);
    app.send(Message::SaveAs);
    app.send(Message::SavePicked(Some(app.path("b.txt"))));
    assert!(notice(&app).contains("ends in .docx"), "{}", notice(&app));
    app.send(Message::SaveAs);
    app.send(Message::SavePicked(Some(app.path("b.docx"))));
    assert!(main_part(&app.path("b.docx")).contains(">Now We recieved<"));
    assert!(main_part(&path).contains(">We recieved<"));
    assert_eq!(app.editor.title(), "b.docx - Nativefy");

    // A changed file is a conflict. Reloading starts over.
    type_at(&mut app, 0, "x");
    fs::copy(&path, app.path("b.docx")).unwrap();
    app.send(Message::Save);
    assert_eq!(app.editor.prompt, Some(Prompt::Conflict));
    app.send(Message::Reload);
    assert_eq!(app.text(), TEXT);

    // Import still makes a plain copy, and New ends the Word file.
    app.send(Message::ImportPicked(Some(path.clone())));
    assert_eq!(app.editor.title(), "Text of a.docx - Nativefy");
    app.act(Action::Edit(Edit::Enter));
    assert!(app.text().starts_with('\n'), "plain text is free");
    app.send(Message::New);
    app.send(Message::Discard);
    app.type_in("a");
    app.act(Action::Edit(Edit::Enter));
    app.send(Message::Save);
    app.send(Message::SavePicked(Some(app.path("c.txt"))));
    assert_eq!(read(&app.path("c.txt")), "a\n");
}

#[test]
fn discarding_on_close_goes_back_to_the_saved_word_file() {
    let mut app = super::resident::resident();
    let path = document(&app);
    app.open(&path);
    type_at(&mut app, 0, "Now ");
    app.send(Message::Save);
    type_at(&mut app, 0, "Lost ");
    app.send(Message::CloseRequested);
    app.send(Message::Discard);
    let text = app.editor.session.document.text().to_owned();
    assert_eq!(text, format!("Now {TEXT}"));
    app.send(Message::WindowOpened);
    let regions = app.editor.session.regions.clone().unwrap();
    assert!(regions.allow(&text, &(0..0), "a") && !regions.allow(&text, &(24..24), "a"));
    app.editor.session.unpack();
    type_at(&mut app, 0, "So ");
    app.send(Message::Save);
    assert!(
        main_part(&path).contains(">So Now We recieved<"),
        "{}",
        notice(&app)
    );
}
