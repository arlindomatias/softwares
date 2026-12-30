//! T05 and T06 for Word files edited in place. All documents are synthetic.

use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};

use nativefy_core::Document;
use nativefy_documents::{
    DocumentFile, Opened, Regions, SaveFailure, Word, open_word, save_as, save_word_as,
};
use proptest::prelude::*;
use tempfile::TempDir;
use zip::write::SimpleFileOptions;
use zip::{CompressionMethod, DateTime, ZipArchive, ZipWriter};

fn folder() -> (TempDir, PathBuf) {
    let folder = tempfile::tempdir().unwrap();
    let path = folder.path().canonicalize().unwrap();
    (folder, path)
}

const TYPE: &str = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";

fn word(tag: &str, inner: &str) -> String {
    format!(
        "\u{FEFF}<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\r\n<w:{tag} xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\" xmlns:m=\"http://schemas.openxmlformats.org/officeDocument/2006/math\" xmlns:x=\"urn:x\">{inner}</w:{tag}>"
    )
}

/// A package with a note, an unknown part and settings.
fn docx(folder: &Path, body: &str, settings: &str, more: &[(&str, &str)]) -> PathBuf {
    let path = folder.join("a.docx");
    let mut zip = ZipWriter::new(File::create(&path).unwrap());
    let main = format!(
        r#"<Relationships><Relationship Type="{TYPE}/officeDocument" Target="word/document.xml"/></Relationships>"#
    );
    let rels = format!(
        r#"<Relationships><Relationship Type="{TYPE}/footnotes" Target="footnotes.xml"/><Relationship Type="{TYPE}/settings" Target="settings.xml"/></Relationships>"#
    );
    let note = word(
        "footnotes",
        &format!(
            "<w:footnote w:id=\"1\">{}</w:footnote>",
            p(&r("", " A note recieved."))
        ),
    );
    let parts = [
        ("[Content_Types].xml", "<Types/>".to_owned()),
        ("_rels/.rels", main),
        (
            "word/document.xml",
            word("document", &format!("<w:body>{body}<w:sectPr/></w:body>")),
        ),
        ("word/_rels/document.xml.rels", rels),
        ("word/footnotes.xml", note),
        ("word/settings.xml", word("settings", settings)),
        ("custom/unknown.bin", "\u{0}\u{1}stay".repeat(100)),
    ];
    for (index, (name, text)) in parts
        .iter()
        .map(|(name, text)| (*name, text.as_str()))
        .chain(more.iter().copied())
        .enumerate()
    {
        let options = SimpleFileOptions::default()
            .last_modified_time(DateTime::from_date_and_time(2020, 1, 2, 3, 4, 6).unwrap())
            .compression_method(if index == 0 {
                CompressionMethod::Stored
            } else {
                CompressionMethod::Deflated
            });
        zip.start_file(name, options).unwrap();
        zip.write_all(text.as_bytes()).unwrap();
    }
    zip.finish().unwrap();
    path
}

fn r(properties: &str, text: &str) -> String {
    format!(r#"<w:r><w:rPr>{properties}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>"#)
}

fn p(inner: &str) -> String {
    format!("<w:p><w:pPr><w:jc w:val=\"both\"/></w:pPr>{inner}</w:p>")
}

fn parts(path: &Path) -> Vec<(String, Vec<u8>)> {
    let mut zip = ZipArchive::new(File::open(path).unwrap()).unwrap();
    (0..zip.len())
        .map(|index| {
            let mut file = zip.by_index(index).unwrap();
            let mut bytes = Vec::new();
            file.read_to_end(&mut bytes).unwrap();
            (file.name().unwrap().into_owned(), bytes)
        })
        .collect()
}

fn part(path: &Path, name: &str) -> String {
    let parts: BTreeMap<_, _> = parts(path).into_iter().collect();
    String::from_utf8(parts[name].clone()).unwrap()
}

/// A document as the editor holds it.
struct Open {
    file: DocumentFile,
    word: Word,
    regions: Regions,
    document: Document,
}

fn open(path: &Path) -> Open {
    let Opened::Word(file, word) = open_word(path).unwrap() else {
        panic!("only imported");
    };
    Open {
        file,
        regions: word.regions(),
        document: Document::new(word.text()),
        word,
    }
}

impl Open {
    fn change(&mut self, after: &str) -> bool {
        let before = self.document.text().to_owned();
        if !self.regions.allow_text(&before, after) {
            return false;
        }
        let done = self.document.replace_text(after);
        assert!(self.regions.follow(&before, done.changes()));
        true
    }

    fn replace(&mut self, from: &str, to: &str) -> bool {
        assert_eq!(self.document.text().matches(from).count(), 1, "{from}");
        self.change(&self.document.text().replacen(from, to, 1))
    }

    fn undo(&mut self) {
        let before = self.document.text().to_owned();
        let done = self.document.undo().unwrap();
        assert!(self.regions.follow(&before, done.changes()));
    }

    fn save(&mut self) -> bool {
        let saved = self
            .file
            .save_word(&self.word, self.document.text(), &self.regions)
            .unwrap();
        self.file = saved.file;
        saved.written
    }
}

fn field(result: &str) -> String {
    let mark = |kind| format!(r#"<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>"#);
    [
        mark("begin"),
        "<w:r><w:instrText> ADDIN ZOTERO_ITEM {recieved} </w:instrText></w:r>".into(),
        mark("separate"),
        r("", result),
        mark("end"),
    ]
    .concat()
}

/// All that must stay, around text that may change.
fn body() -> String {
    [
        p(&(r("<w:b/>", "We rec") + "<w:proofErr/>" + &r("", "ieved the &amp; samples."))),
        p(&(r("", "As ") + &field("(Silva, 2020)") + &r("", " shown."))),
        p(&format!(
            "{}<w:ins w:id=\"7\" w:author=\"A\">{}</w:ins><w:del w:id=\"8\" w:author=\"A\"><w:r><w:delText>halved</w:delText></w:r></w:del>{}",
            r("", "Dose "),
            r("", "doubled"),
            r("", " then.")
        )),
        p(&(r("", "A ") + "<w:commentRangeStart w:id=\"0\"/>" + &r("", "clame") + "<w:commentRangeEnd w:id=\"0\"/><w:r><w:commentReference w:id=\"0\"/></w:r>" + &r("", " here."))),
        p(&(r("", "So ") + "<m:oMath><m:r><m:t>E</m:t></m:r></m:oMath>" + &r("", " holds."))),
        format!("<w:tbl><w:tr><w:tc>{}</w:tc><w:tc>{}</w:tc></w:tr></w:tbl>", p(&r("", "Cell one")), p(&r("", "Cell two"))),
        format!("<w:sdt><w:sdtContent>{}</w:sdtContent></w:sdt>", p(&r("", "Controlled"))),
        p("<w:r><w:t>Bare</w:t><w:br/><w:t>line</w:t></w:r>"),
        p(&format!("<x:odd>{}</x:odd>", r("", "Odd"))),
        p(&(r("", "x") + &r("<w:vertAlign w:val=\"superscript\"/>", "2") + &r("", " end"))),
    ]
    .concat()
}

const TEXT: &str = "We recieved the & samples.\n\nAs (Silva, 2020) shown.\n\nDose doubled then.\n\nA clame here.\n\nSo [math] holds.\n\nCell one\n\nCell two\n\nControlled\n\nBare\nline\n\nOdd\n\nx2 end\n\nA note recieved.\n";

#[test]
fn only_the_words_change() {
    let (_keep, at) = folder();
    let path = docx(&at, &body(), "", &[]);
    let original = fs::read(&path).unwrap();
    let before = parts(&path);
    let mut open = open(&path);
    assert_eq!(open.document.text(), TEXT);
    assert!(!open.save(), "nothing to write");
    assert_eq!(fs::read(&path).unwrap(), original);

    assert!(open.replace("We recieved the &", "We received the < &"));
    assert!(open.replace("clame", "claim"));
    assert!(open.replace("Cell two", "Cell 2"));
    assert!(open.replace("note recieved", "note received"));
    assert!(open.save());
    let after = parts(&path);
    assert_eq!(before.len(), after.len());
    for ((name, old), (new_name, new)) in before.iter().zip(&after) {
        assert_eq!(name, new_name);
        let old = String::from_utf8(old.clone()).unwrap();
        let expected = match name.as_str() {
            "word/document.xml" => old
                .replace(">ieved the &amp; s", ">eived the &lt; &amp; s")
                .replace("clame", "claim")
                .replace("Cell two", "Cell 2"),
            "word/footnotes.xml" => old.replace("recieved", "received"),
            _ => old,
        };
        assert_eq!(String::from_utf8(new.clone()).unwrap(), expected, "{name}");
    }
    let again = self::open(&path);
    assert_eq!(again.document.text(), open.document.text());

    // The backup is the original. Undoing everything restores it too.
    assert_eq!(fs::read(at.join("a.backup-1.docx")).unwrap(), original);
    for _ in 0..4 {
        open.undo();
    }
    assert!(open.save());
    assert_eq!(fs::read(&path).unwrap(), original);
}

#[test]
fn what_must_stay_cannot_be_edited() {
    let (_keep, at) = folder();
    let mut open = open(&docx(&at, &body(), "", &[]));
    for (from, to) in [
        ("(Silva", "(Silver"),
        ("doubled", "trebled"),
        ("[math]", "x"),
        ("Controlled", "Control"),
        ("Odd", "Even"),
        ("Bare\nline", "Bare line"),
        ("one\n\nCell", "one Cell"),
        ("As (Silva, 2020) s", "As s"),
        ("samples", "sam\nples"),
        ("samples", "sam\tples"),
        ("samples", "sam\u{85}ples"),
    ] {
        assert!(!open.replace(from, to), "{from}");
    }
    assert_eq!(open.document.text(), TEXT);
    // Right beside them is fine, also with equal characters.
    for (from, to) in [
        ("As (Silva, 2020) s", "As ((Silva, 2020) s"),
        ("[math] holds", "[math]] holds"),
        ("Cell one", "\u{e9}"),
        ("Dose doubled", "doubled"),
    ] {
        assert!(open.replace(from, to), "{from}");
    }
    assert!(open.save());
    let path = open.file.path().to_owned();
    assert_eq!(self::open(&path).document.text(), open.document.text());
    let document = part(&path, "word/document.xml");
    assert!(document.contains("ADDIN ZOTERO_ITEM {recieved}"));
    assert!(document.contains(">As (<") && document.contains(">] holds.<"));
}

#[test]
fn typed_text_takes_the_format_before_it() {
    let (_keep, at) = folder();
    let bare = "<w:r><w:t>plain</w:t></w:r>";
    let body = p(&(r("<w:b/>", "Bold") + &r("<w:i/>", " slanted ") + bare));
    let mut open = open(&docx(&at, &body, "", &[]));
    assert!(open.replace("Bold", " Bolder"));
    assert!(open.replace("slanted", "new slanted"));
    assert!(open.replace("plain", "plain  and "));
    open.save();
    let document = part(open.file.path(), "word/document.xml");
    assert!(
        document.contains(r#"<w:b/></w:rPr><w:t xml:space="preserve"> Bolder<"#),
        "{document}"
    );
    assert!(document.contains(r#"<w:i/></w:rPr><w:t xml:space="preserve"> new slanted <"#));
    assert!(
        document.contains("<w:t xml:space=\"preserve\">plain  and <"),
        "{document}"
    );
}

#[test]
fn a_changed_paragraph_keeps_the_format_of_other_words() {
    let (_keep, at) = folder();
    let body = p(&(r("", "One ")
        + &r("<w:b/>", "two")
        + &r("", " three ")
        + &r("<w:i/>", "four")
        + &r("", " five.")));
    let mut open = open(&docx(&at, &body, "", &[]));
    assert!(open.replace("One", "First one"));
    assert!(open.replace("three", "3"));
    assert!(open.replace("five", "and then five"));
    open.save();
    let document = part(open.file.path(), "word/document.xml");
    for kept in [
        ">First one <",
        ">two<",
        "> 3 <",
        ">four<",
        "> and then five.<",
    ] {
        assert!(document.contains(kept), "{kept} {document}");
    }
    // Across formats, then back.
    assert!(open.replace("one two 3 four", "gone"));
    open.save();
    assert_eq!(
        self::open(open.file.path()).document.text(),
        open.document.text()
    );
    open.undo();
    open.save();
    assert_eq!(part(open.file.path(), "word/document.xml"), document);
}

#[test]
fn emptied_text_can_come_back() {
    let (_keep, at) = folder();
    let mut open = open(&docx(&at, &body(), "", &[]));
    assert!(open.replace("Cell one", ""));
    open.save();
    let document = part(open.file.path(), "word/document.xml");
    assert!(document.contains(r#"<w:t xml:space="preserve"></w:t>"#));
    let text = open
        .document
        .text()
        .replace("holds.\n\n\n\n", "holds.\n\nNew\n\n");
    assert!(open.change(&text));
    open.save();
    assert!(part(open.file.path(), "word/document.xml").contains(">New<"));
}

#[test]
fn files_that_cannot_be_written_back_are_imported() {
    let (_keep, at) = folder();
    let why = |path: &Path| match open_word(path).unwrap() {
        Opened::Text(import, why) => {
            assert!(!import.text.is_empty());
            why
        }
        Opened::Word(..) => panic!("editable"),
    };
    let text = p(&r("", "Text."));
    let locked = r#"<w:documentProtection w:edit="readOnly" w:enforcement="1"/>"#;
    assert!(why(&docx(&at, &text, locked, &[])).contains("restricted"));
    let signed = docx(&at, &text, "", &[("_xmlsignatures/sig1.xml", "<s/>")]);
    assert!(why(&signed).contains("signed"));
    let open_again =
        r#"<w:documentProtection w:edit="readOnly" w:enforcement="0"/><w:trackRevisions/>"#;
    let tracked = open(&docx(&at, &text, open_again, &[]));
    assert!(tracked.word.summary().contains("Track Changes"));
}

#[test]
fn save_as_keeps_the_format_and_the_first_file() {
    let (_keep, at) = folder();
    let path = docx(&at, &body(), "", &[]);
    let original = fs::read(&path).unwrap();
    let mut open = open(&path);
    open.replace("clame", "claim");
    let save = |name: &str, open: &Open| {
        let text = open.document.text();
        save_word_as(&at.join(name), &open.word, text, &open.regions, &open.file)
    };
    assert_eq!(
        save("b.txt", &open).unwrap_err().failure,
        SaveFailure::NotWord
    );
    let saved = save("b.docx", &open).unwrap();
    assert_eq!(fs::read(&path).unwrap(), original);
    assert_eq!(
        self::open(saved.file.path()).document.text(),
        open.document.text()
    );
    // Not over a file that changed meanwhile.
    fs::write(&path, "theirs").unwrap();
    let text = open.document.text();
    let error = open
        .file
        .save_word(&open.word, text, &open.regions)
        .unwrap_err();
    assert!(error.is_conflict());
    assert_eq!(fs::read(&path).unwrap(), b"theirs");
    // Nor with a text that does not belong to these regions.
    let error = saved
        .file
        .save_word(&open.word, "other", &open.regions)
        .unwrap_err();
    assert_eq!(error.failure, SaveFailure::Unsafe);
    assert!(save_as(&at.join("c.docx"), "x", false, None).is_err());
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(300))]

    /// Any edits at any places: refused, or written and read back the same.
    #[test]
    fn edits_survive_a_round_trip(
        edits in prop::collection::vec((0usize..400, 0usize..12, "[ab &<é]{0,4}|recieved| [(m\\]]"), 1..12)
    ) {
        let (_keep, at) = folder();
        let path = docx(&at, &body(), "", &[]);
        let original = fs::read(&path).unwrap();
        let mut open = open(&path);
        let mut made = 0;
        for (start, length, added) in edits {
            let text = open.document.text();
            let places: Vec<usize> = text.char_indices().map(|(at, _)| at).chain([text.len()]).collect();
            let start = start % places.len();
            let end = (start + length).min(places.len() - 1);
            let after = [&text[..places[start]], &added, &text[places[end]..]].concat();
            if after != text && open.change(&after) {
                made += 1;
            }
        }
        open.save();
        // Reading trims blanks at the ends of a paragraph and drops empty ones.
        let shape = |text: &str| -> Vec<String> {
            text.split('\n').map(|line| line.trim().to_owned()).filter(|line| !line.is_empty()).collect()
        };
        prop_assert_eq!(shape(self::open(&path).document.text()), shape(open.document.text()));
        for _ in 0..made {
            open.undo();
        }
        open.save();
        prop_assert_eq!(fs::read(&path).unwrap(), original);
    }
}
