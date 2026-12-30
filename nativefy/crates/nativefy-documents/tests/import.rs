//! T03 to T07 and T11 for Quick Import. All documents are synthetic.

use std::fs::{self, File};
use std::io::Write;
use std::os::unix::fs::{MetadataExt, symlink};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use nativefy_documents::{
    Import, ImportError, LeftOut, MAX_BYTES, OpenError, SaveFailure, import, save_as,
};
use tempfile::TempDir;
use zip::write::SimpleFileOptions;
use zip::{CompressionMethod, ZipWriter};

fn folder() -> (TempDir, PathBuf) {
    let folder = tempfile::tempdir().unwrap();
    let path = folder.path().canonicalize().unwrap();
    (folder, path)
}

fn file(folder: &Path, name: &str, bytes: &[u8]) -> PathBuf {
    let path = folder.join(name);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(&path, bytes).unwrap();
    path
}

fn package(folder: &Path, name: &str, parts: &[(&str, &str)]) -> PathBuf {
    let path = folder.join(name);
    let mut zip = ZipWriter::new(File::create(&path).unwrap());
    let options = SimpleFileOptions::default().compression_method(CompressionMethod::Deflated);
    for (name, text) in parts {
        zip.start_file(*name, options).unwrap();
        zip.write_all(text.as_bytes()).unwrap();
    }
    zip.finish().unwrap();
    path
}

const RELS: &str = r#"<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>"#;

fn word(tag: &str, inner: &str) -> String {
    format!(
        r#"<?xml version="1.0"?><w:{tag} xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:x="urn:x">{inner}</w:{tag}>"#
    )
}

fn docx(folder: &Path, body: &str) -> PathBuf {
    let document = word("document", &format!("<w:body>{body}</w:body>"));
    package(
        folder,
        "a.docx",
        &[("_rels/.rels", RELS), ("word/document.xml", &document)],
    )
}

fn run(text: &str) -> String {
    format!(r#"<w:r><w:t xml:space="preserve">{text}</w:t></w:r>"#)
}

fn paragraph(inner: &str) -> String {
    format!("<w:p>{inner}</w:p>")
}

/// Imports and checks that the source did not change in any way.
fn read(path: &Path) -> Import {
    let state = |path: &Path| {
        let metadata = fs::metadata(path).unwrap();
        (
            fs::read(path).unwrap(),
            metadata.ino(),
            metadata.modified().unwrap(),
            metadata.mode(),
        )
    };
    let before = state(path);
    let import = import(path).unwrap();
    assert!(before == state(path), "the source changed");
    import
}

fn left(import: &Import) -> Vec<(LeftOut, usize)> {
    import.left_out.iter().map(|(k, v)| (*k, *v)).collect()
}

fn tex(source: &str) -> Import {
    let (_keep, at) = folder();
    read(&file(&at, "a.tex", source.as_bytes()))
}

#[test]
fn word_text_joins_runs_and_parts_paragraphs() {
    let (_keep, at) = folder();
    let body = [
        paragraph(&(run("We rec") + "<w:proofErr/>" + &run("ieved &amp; kept."))),
        paragraph(""),
        paragraph(&(run("One") + "<w:r><w:tab/><w:t>two</w:t><w:br/><w:t>three</w:t></w:r>")),
        format!(
            "<w:tbl><w:tr><w:tc>{}</w:tc><w:tc>{}</w:tc></w:tr></w:tbl>",
            paragraph(&run("Cell A")),
            paragraph(&run("Cell B"))
        ),
        paragraph(&format!("<x:odd>{}</x:odd>", run("Kept."))),
    ];
    let got = read(&docx(&at, &body.concat()));
    assert_eq!(
        got.text,
        "We recieved & kept.\n\nOne\ttwo\nthree\n\nCell A\n\nCell B\n\nKept.\n"
    );
    assert!(left(&got).is_empty() && !got.insertions);
}

#[test]
fn word_fields_revisions_and_the_rest() {
    let (_keep, at) = folder();
    let field = |kind: &str| format!(r#"<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>"#);
    let body = [
        paragraph(
            &(run("As ")
                + &field("begin")
                + "<w:r><w:instrText>ADDIN SECRET</w:instrText></w:r>"
                + &field("begin")
                + &run("INNER")
                + &field("end")
                + &field("separate")
                + &run("(Silva, 2020)")
                + &field("end")
                + &run(" said.")),
        ),
        paragraph(&format!(
            "{}<w:ins>{}</w:ins><w:del><w:r><w:delText>halved</w:delText></w:r></w:del>{}",
            run("It "),
            run("doubled"),
            run(".")
        )),
        paragraph(&(run("Claim") + "<w:r><w:commentReference/></w:r>")),
        paragraph(&(run("So ") + "<m:oMath><m:r><m:t>E</m:t></m:r></m:oMath>" + &run(" here."))),
        paragraph(
            "<w:r><w:rPr><w:vanish/></w:rPr><w:t>hidden</w:t></w:r>\
             <w:r><w:rPr><w:vanish w:val=\"0\"/></w:rPr><w:t>Seen</w:t></w:r>",
        ),
        paragraph(&format!(
            "{}<w:r><mc:AlternateContent><mc:Choice><w:drawing><w:txbxContent>{box_}</w:txbxContent></w:drawing></mc:Choice>\
             <mc:Fallback><w:pict><w:txbxContent>{box_}</w:txbxContent></w:pict></mc:Fallback></mc:AlternateContent></w:r>{}",
            run("Around "),
            run("it."),
            box_ = paragraph(&run("In a box."))
        )),
        paragraph(
            "<w:r><w:drawing><a:blip/></w:drawing></w:r><w:r><w:object/></w:r><w:r><w:sym/></w:r>",
        ),
    ];
    let got = read(&docx(&at, &body.concat()));
    assert_eq!(
        got.text,
        "As (Silva, 2020) said.\n\nIt doubled.\n\nClaim\n\nSo [math] here.\n\nSeen\n\n\
         Around it.\n\nIn a box.\n"
    );
    assert!(got.insertions);
    assert_eq!(
        left(&got),
        [
            (LeftOut::Images, 1),
            (LeftOut::Objects, 1),
            (LeftOut::Comments, 1),
            (LeftOut::Deletions, 1),
            (LeftOut::HiddenText, 1),
            (LeftOut::Symbols, 1),
            (LeftOut::Formulas, 1),
        ]
    );
    let summary = got.summary();
    assert!(summary.contains("tracked deletions: 1; "), "{summary}");
    assert!(summary.contains("as if accepted"));
}

#[test]
fn word_notes_follow_the_text() {
    let (_keep, at) = folder();
    let base = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
    let rels = format!(
        r#"<Relationships><Relationship Type="{base}/footnotes" Target="footnotes.xml"/><Relationship Type="{base}/header" Target="/word/header1.xml"/></Relationships>"#
    );
    let path = package(
        &at,
        "a.docx",
        &[
            ("_rels/.rels", RELS),
            (
                "word/document.xml",
                &word(
                    "document",
                    &format!("<w:body>{}</w:body>", paragraph(&run("Body."))),
                ),
            ),
            ("word/_rels/document.xml.rels", &rels),
            (
                "word/footnotes.xml",
                &word(
                    "footnotes",
                    &format!(
                        r#"<w:footnote w:type="separator">{}</w:footnote><w:footnote>{}</w:footnote>"#,
                        paragraph(&run("LINE")),
                        paragraph(&run(" A note."))
                    ),
                ),
            ),
            ("word/header1.xml", &word("hdr", &paragraph(&run("Head")))),
        ],
    );
    let got = read(&path);
    assert_eq!(got.text, "Body.\n\nA note.\n");
    assert_eq!(left(&got), [(LeftOut::HeadersAndFooters, 1)]);
}

#[test]
fn opendocument_text() {
    let (_keep, at) = folder();
    let ns =
        |name: &str| format!(r#"xmlns:{name}="urn:oasis:names:tc:opendocument:xmlns:{name}:1.0""#);
    let content = format!(
        r#"<office:document-content {} {} {} {}><office:body><office:text>
        <text:tracked-changes><text:changed-region><text:deletion><text:p>GONE</text:p></text:deletion></text:changed-region></text:tracked-changes>
        <text:h>Title</text:h>
        <text:p>We <text:span>rec</text:span><text:span>ieved</text:span>
           them<text:note><text:note-citation>1</text:note-citation><text:note-body><text:p>A note.</text:p></text:note-body></text:note>.<text:s text:c="2"/>End</text:p>
        <table:table><table:table-row><table:table-cell><text:p>Cell</text:p></table:table-cell></table:table-row></table:table>
        <text:p>This <office:annotation><text:p>COMMENT</text:p></office:annotation>claim.<draw:frame><draw:image/></draw:frame></text:p>
        <text:p>So <draw:frame><draw:object href="./F 1"/><draw:image/></draw:frame> here.</text:p>
        </office:text></office:body></office:document-content>"#,
        ns("office"),
        ns("text"),
        ns("table"),
        r#"xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0""#
    );
    let got = read(&package(
        &at,
        "a.odt",
        &[
            (
                "META-INF/manifest.xml",
                r#"<m><f media-type="application/vnd.oasis.opendocument.formula" full-path="F 1/"/></m>"#,
            ),
            ("content.xml", &content),
        ],
    ));
    assert_eq!(
        got.text,
        "Title\n\nWe recieved them.  End\n\nCell\n\nThis claim.\n\nSo [math] here.\n\nA note.\n"
    );
    assert_eq!(
        left(&got),
        [
            (LeftOut::Images, 1),
            (LeftOut::Comments, 1),
            (LeftOut::Deletions, 1),
            (LeftOut::Formulas, 1)
        ]
    );
    let locked = package(
        &at,
        "b.odt",
        &[
            ("META-INF/manifest.xml", "<m><encryption-data/></m>"),
            ("content.xml", "x"),
        ],
    );
    assert_eq!(import(&locked).unwrap_err(), ImportError::Encrypted);
}

#[test]
fn markdown_and_text() {
    let (_keep, at) = folder();
    let source = "# Title\n\nSome *em* and [link](http://x.y) with `code`.\n\n```\nCODE\n```\n\n- One\n- Two\n\n![alt](p.png)\n";
    let got = read(&file(&at, "a.md", source.as_bytes()));
    assert_eq!(
        got.text,
        "Title\n\nSome em and link with code.\n\nOne\n\nTwo\n"
    );
    assert_eq!(left(&got), [(LeftOut::Images, 1), (LeftOut::Code, 1)]);
    let got = read(&file(&at, "a.txt", b"  As it\n\n\nis. \n\n"));
    assert_eq!(got.text, "  As it\n\n\nis. \n\n");
}

#[test]
fn tex_prose() {
    let got = tex(r#"\documentclass{article}
\newcommand{\x}{HIDDEN}
% \title{NOT}
\title{A \emph{fine} study}
\begin{document}
\maketitle
\section{Recieved samples}\label{sec:a}
We ``recieve'' data from \emph{two} sites~\cite{s20}. % COMMENT
The value $x_{A}$ is 5\% higher--or
not\footnote{A \textbf{note}.}.
\begin{equation}
  E = 1
\end{equation}
\begin{itemize}
  \item S\~ao Jo\~{a}o, na\"\i ve, \c{c}, Erd\H{o}s, \LaTeX\ too
  \item See Figure~\ref{f}. \verb|a_b|
\end{itemize}
\noindent{\bf Bold} start. \gene{BRCA1} {\sc small} cat% joined
s
\begin{verbatim}
CODE \input{secret}
\end{verbatim}
\begin{tabular}{ll}
A & B \\ C \\ \hline
\end{tabular}
\write18{touch probe}
\iffalse NO \ifx a b \fi NO \fi
End.
\end{document}
TRAILING"#);
    assert_eq!(
        got.text,
        "A fine study\n\nRecieved samples\n\nWe “recieve” data from two sites [cite]. \
         The value [math] is 5% higher–or not. [math]\n\nSão João, naïve, ç, Erdős, LaTeX too\n\n\
         See Figure [ref]. a_b\n\nBold start. small cats\n\nA\n\nB\n\nC\n\nEnd.\n\nA note.\n"
    );
    assert_eq!(
        left(&got),
        [
            (LeftOut::Code, 1),
            (LeftOut::Commands, 3),
            (LeftOut::Formulas, 2),
            (LeftOut::Citations, 1),
            (LeftOut::References, 1),
        ]
    );
}

#[test]
fn tex_reads_only_its_folder() {
    let (_keep, at) = folder();
    file(&at, "outside.tex", b"OUTSIDE");
    symlink("../outside.tex", {
        fs::create_dir_all(at.join("p/ch")).unwrap();
        at.join("p/link.tex")
    })
    .unwrap();
    let outside = at.join("outside.tex");
    file(&at, "p/ch/one.tex", b"One. \\input{ch/loop}");
    file(&at, "p/ch/loop.tex", b"Loop. \\input{ch/one}\\input{main}");
    let main = file(
        &at,
        "p/main.tex",
        format!(
            "\\input{{ch/one}}\n\n\\include{{missing}}\\input{{../outside}}\\input{{link}}\\input{{\\dyn}}\\input{{{}}}Done.",
            outside.display()
        )
        .as_bytes(),
    );
    let got = read(&main);
    assert_eq!(got.text, "One. Loop.\n\nDone.\n");
    assert_eq!(left(&got), [(LeftOut::Files, 7)]);
    // Each file that was read is protected.
    for name in ["p/main.tex", "p/ch/one.tex", "p/ch/loop.tex"] {
        assert_eq!(
            got.origin.protect(&at.join(name)).unwrap_err().failure,
            SaveFailure::Original
        );
    }
    got.origin.protect(&outside).unwrap();
}

#[test]
fn no_name_of_the_original_is_a_target() {
    let (_keep, at) = folder();
    let path = file(&at, "a.txt", b"Text.\n");
    fs::hard_link(&path, at.join("hard.txt")).unwrap();
    symlink("a.txt", at.join("soft.txt")).unwrap();
    symlink(".", at.join("here")).unwrap();
    symlink("a.txt", at.join("chosen.txt")).unwrap();
    let got = read(&at.join("chosen.txt"));
    assert_eq!(got.origin.path(), path);
    for alias in [
        "a.txt",
        "hard.txt",
        "soft.txt",
        "here/a.txt",
        "./a.txt",
        "chosen.txt",
    ] {
        let error = got.origin.protect(&at.join(alias)).unwrap_err();
        assert_eq!(error.failure, SaveFailure::Original, "{alias}");
    }
    got.origin.protect(&at.join("new.txt")).unwrap();
    // Another program may have put a new file there.
    fs::remove_file(&path).unwrap();
    fs::write(&path, "Other.\n").unwrap();
    assert!(got.origin.protect(&path).is_err());
}

#[test]
fn plain_text_never_gets_the_name_of_a_package() {
    let (_keep, at) = folder();
    for name in ["new.docx", "new.ODT", "new.doc"] {
        let error = save_as(&at.join(name), "x", false, None).unwrap_err();
        assert_eq!(error.failure, SaveFailure::Format);
        assert!(!at.join(name).exists());
    }
}

#[test]
fn bad_files_are_refused() {
    let (_keep, at) = folder();
    let refused = |path: &Path| import(path).unwrap_err();
    assert_eq!(
        refused(&at),
        ImportError::Open(OpenError::NotAFile),
        "a folder"
    );
    assert_eq!(
        refused(&file(&at, "a.docx", b"no zip")),
        ImportError::Damaged
    );
    let ole = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1rest";
    assert_eq!(refused(&file(&at, "a.docx", ole)), ImportError::Encrypted);
    assert_eq!(refused(&file(&at, "a.doc", ole)), ImportError::Encrypted);
    assert_eq!(refused(&docx(&at, &paragraph(""))), ImportError::Empty);
    assert_eq!(refused(&docx(&at, "<w:p>")), ImportError::Damaged);
    let no_main = package(&at, "b.docx", &[("_rels/.rels", RELS)]);
    assert_eq!(refused(&no_main), ImportError::Damaged);
    // Two parts of one name.
    let twice = package(
        &at,
        "d.docx",
        &[
            ("_rels/.rels", RELS),
            ("word/document.xml", &word("document", &run("One"))),
            ("word/documenT.xml", &word("document", &run("Two"))),
        ],
    );
    assert_eq!(read(&twice).text, "One\n");
    let mut bytes = fs::read(&twice).unwrap();
    while let Some(found) = bytes.windows(8).position(|w| w == b"documenT") {
        bytes[found + 7] = b't';
    }
    assert_eq!(refused(&file(&at, "d.docx", &bytes)), ImportError::Damaged);
    // A cut package.
    let whole = fs::read(docx(&at, &paragraph(&run("Text")))).unwrap();
    for cut in [whole.len() / 3, whole.len() - 5] {
        assert_eq!(
            refused(&file(&at, "c.docx", &whole[..cut])),
            ImportError::Damaged
        );
    }
}

#[test]
fn bombs_are_refused_soon() {
    let (_keep, at) = folder();
    let start = Instant::now();
    let refused = |path: &Path| import(path).unwrap_err();
    // An entity bomb never expands.
    let dtd = r#"<!DOCTYPE w [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;">]><w>&b;</w>"#;
    let path = package(
        &at,
        "a.docx",
        &[("_rels/.rels", RELS), ("word/document.xml", dtd)],
    );
    assert_eq!(refused(&path), ImportError::Damaged);
    let deep = "<w:p>".repeat(5000) + &"</w:p>".repeat(5000);
    assert_eq!(refused(&docx(&at, &deep)), ImportError::TooLarge);
    let long = paragraph(&run(&"word ".repeat(MAX_BYTES / 5 + 1)));
    assert_eq!(refused(&docx(&at, &long)), ImportError::TooLarge);
    // 200 MB of blanks from a small file.
    let blanks = " ".repeat(200 << 20);
    let path = package(
        &at,
        "b.docx",
        &[("_rels/.rels", RELS), ("word/document.xml", &blanks)],
    );
    assert!(fs::metadata(&path).unwrap().len() < 1 << 20);
    assert_eq!(refused(&path), ImportError::TooLarge);
    assert!(start.elapsed() < Duration::from_secs(60));
}

#[test]
fn hostile_tex_ends_soon() {
    let start = Instant::now();
    for unit in [
        "\\foo[",
        "\\emph{",
        "\\footnote{",
        "$",
        "{",
        "\\ifa ",
        "\\verb",
        "\\begin{",
        "\\'",
        "%",
        "\\title",
        "\\begin{equation}",
        "\\cite",
        "\\iffalse \\fi",
        "\\def",
        "\\",
        "\\input{",
        "`",
    ] {
        let (_keep, at) = folder();
        let source = "é ".to_owned() + &unit.repeat(500_000 / unit.len()) + " é";
        let one = Instant::now();
        let _ = import(&file(&at, "a.tex", source.as_bytes()));
        println!("{unit:?} {:?}", one.elapsed());
        assert!(start.elapsed() < Duration::from_secs(60), "{unit}");
    }
}
