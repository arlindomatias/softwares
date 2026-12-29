//! Drives real files through open, review, save and undo. See
//! docs/DOCUMENT_HANDLING.md. It writes only to the folder or file given.
//!
//! files review OUT FILE...  accepts every suggestion in copies of the files
//! files save FILE TEXT      saves once and prints the outcome
//! files loop FILE           saves until it is killed

use std::fs;
use std::ops::Range;
use std::path::{Path, PathBuf};

use nativefy_core::Document;
use nativefy_documents::{Kind, keeps_structure, open, project, save_as};
use nativefy_engine::{Analyzer, Dialect, full_pass};

fn markdown(text: &str) -> Vec<Range<usize>> {
    project(text, Kind::Markdown).prose
}

/// The file as it is, and with other line endings and a byte order mark.
fn variants(source: &str) -> [(&'static str, String); 4] {
    let lf = source.replace("\r\n", "\n");
    let mut mixed = String::new();
    for (i, line) in lf.split_inclusive('\n').enumerate() {
        let body = line.strip_suffix('\n');
        mixed.push_str(body.unwrap_or(line));
        if body.is_some() {
            // A CR before an empty line would join its LF and remove the line.
            let blank = body == Some("") && mixed.ends_with('\r');
            mixed.push_str(["\n", "\r\n", "\r"][if blank { 2 } else { i % 3 }]);
        }
    }
    [
        ("same", source.to_owned()),
        ("crlf", lf.replace('\n', "\r\n")),
        ("mixed", mixed),
        ("bom", format!("\u{feff}{lf}")),
    ]
}

fn review(analyzer: &mut Analyzer, path: &Path) -> (usize, usize) {
    let original = fs::read(path).unwrap();
    let (file, text) = open(path).unwrap();
    assert!(!file.save(&text).unwrap().written, "a clean save wrote");

    let mut document = Document::new(text.as_str());
    let findings = full_pass(analyzer, &document.snapshot(), markdown);
    let (mut applied, mut refused) = (0, 0);
    // From the end, so that earlier ranges stay valid.
    for finding in findings.iter().rev() {
        let Some(new) = finding.replacements.first() else {
            continue;
        };
        let snapshot = document.snapshot();
        let proposal = snapshot
            .propose(finding.range.clone(), new.clone())
            .unwrap();
        let before = document.text();
        let mut after = before.to_owned();
        after.replace_range(finding.range.clone(), new);
        let protection = project(before, Kind::Markdown)
            .protection(&snapshot)
            .unwrap();
        if !keeps_structure(Kind::Markdown, before, &after)
            || document.apply(&proposal, &protection).is_err()
        {
            refused += 1;
            continue;
        }
        assert_eq!(document.text(), after);
        applied += 1;
    }
    let edited = document.text().to_owned();
    let saved = file.save(&edited).unwrap();
    let (again, reopened) = open(path).unwrap();
    assert_eq!(reopened, edited);
    if saved.written {
        assert_eq!(fs::read(saved.backup.unwrap()).unwrap(), original);
    }
    while document.undo().is_some() {}
    assert_eq!(document.text(), text);
    again.save(document.text()).unwrap();
    assert_eq!(fs::read(path).unwrap(), original, "undo and save");
    // Left for a comparison by another program.
    fs::write(path.with_extension("edited"), edited).unwrap();
    (applied, refused)
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let target = PathBuf::from(&args[1]);
    match args[0].as_str() {
        "review" => {
            let mut analyzer = Analyzer::new(Dialect::American);
            for path in &args[2..] {
                if let Err(error) = open(Path::new(path)) {
                    println!("refused\t{path}\t{error}");
                    continue;
                }
                let source = fs::read_to_string(path).unwrap();
                let name = path.replace('/', "_");
                let name = &name[name.floor_char_boundary(name.len().saturating_sub(120))..];
                for (kind, text) in variants(source.trim_start_matches('\u{feff}')) {
                    let folder = target.join(kind).join(name.trim_end_matches(".md"));
                    fs::create_dir_all(&folder).unwrap();
                    let copy = folder.join("a.md");
                    fs::write(&copy, &text).unwrap();
                    let (applied, refused) = review(&mut analyzer, &copy);
                    println!("ok\t{path}\t{kind}\t{applied}\t{refused}");
                }
            }
        }
        "save" => {
            let text = args[2].repeat(20_000 / args[2].len());
            let current = open(&target).ok().map(|(file, _)| file);
            match save_as(&target, &text, false, current.as_ref()) {
                Ok(saved) => println!("saved, backup {:?}", saved.backup),
                Err(error) => println!("{:?}: {error}", error.failure),
            }
        }
        "loop" => {
            let (mut file, _) = open(&target).unwrap();
            for letter in ('a'..='z').cycle() {
                file = file.save(&letter.to_string().repeat(300_000)).unwrap().file;
            }
        }
        other => panic!("mode {other}"),
    }
}
