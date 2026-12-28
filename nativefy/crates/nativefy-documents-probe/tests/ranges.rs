//! T06 and T07 invariants for the NAT-005 probe.

use nativefy_documents_probe::package::{LIMITS, Limits, Package};
use nativefy_documents_probe::{Projection, docx, fixtures, odt, tex};
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

const SEPARATOR: Option<&str> = Some("synthetic paragraph separator");

fn open(entries: &[(&str, &[u8])]) -> Package {
    Package::open(fixtures::zip(entries), LIMITS).unwrap()
}

fn table(projection: &Projection) -> Vec<(Option<&str>, &str)> {
    let ranges = projection.ranges().leak();
    ranges
        .iter()
        .filter(|r| r.0 != SEPARATOR)
        .map(|r| (r.0, r.1.as_str()))
        .collect()
}

fn blocked(projection: &Projection, needle: &str) -> &'static str {
    let range = projection.find(needle).unwrap();
    projection.map(range, "x").unwrap_err()
}

#[test]
fn docx_ranges() {
    let projection = docx::project(&open(fixtures::DOCX)).unwrap();
    assert_eq!(
        table(&projection),
        [
            (None, "We recieved the samples & controls."),
            (None, "Keep them "),
            (None, "sep"),
            (None, "erate today."),
            (None, "As shown "),
            (Some("field result"), "(Silva, 2020)"),
            (None, " before."),
            (None, "The dose was "),
            (Some("unresolved tracked insertion"), "doubled"),
            (None, "."),
            (None, "This "),
            (Some("commented text"), "claim"),
            (None, " needs work."),
            (None, "Energy is "),
            (Some("equation"), "E=mc2"),
            (None, " here."),
            (None, "Outside "),
            (Some("unknown structure"), "mystery"),
            (None, " text."),
        ]
    );
    assert_eq!(blocked(&projection, "seperate"), "different run styles");
    assert_eq!(blocked(&projection, "shown (Silva"), "field result");
    assert_eq!(blocked(&projection, "Silva"), "field result");
    assert_eq!(
        blocked(&projection, "doubled"),
        "unresolved tracked insertion"
    );
    assert_eq!(
        blocked(&projection, "doubled."),
        "unresolved tracked insertion"
    );
    assert_eq!(blocked(&projection, "claim"), "commented text");
    assert_eq!(blocked(&projection, "mc2"), "equation");
    assert_eq!(blocked(&projection, "mystery"), "unknown structure");
    assert_eq!(
        blocked(&projection, "controls.\nKeep"),
        "synthetic paragraph separator"
    );
}

#[test]
fn odt_ranges() {
    let projection = odt::project(&open(fixtures::ODT)).unwrap();
    assert_eq!(
        table(&projection),
        [
            (None, "We "),
            (None, "recieved"),
            (None, " the samples."),
            (None, "Keep them "),
            (None, "sep"),
            (None, "erate today."),
            (None, "A tabel cell."),
            (None, "This "),
            (Some("commented text"), "claim"),
            (None, " needs work."),
            (None, "Today is "),
            (Some("field or unknown element"), "2026-01-01"),
            (None, " here."),
        ]
    );
    assert_eq!(blocked(&projection, "seperate"), "different span styles");
    assert_eq!(blocked(&projection, "We rec"), "different span styles");
    assert_eq!(blocked(&projection, "claim"), "commented text");
    assert_eq!(blocked(&projection, "2026"), "field or unknown element");
    let cell = projection.find("tabel").unwrap();
    assert_eq!(projection.map(cell, "table").unwrap().len(), 1);
}

/// Every entry is unchanged except `part`, which equals `expected`.
fn assert_only(before: &Package, after: &[u8], part: &str, expected: &str) {
    let after = Package::open(after.to_vec(), LIMITS).unwrap();
    assert_eq!(before.entries.len(), after.entries.len());
    for (a, b) in before.entries.iter().zip(&after.entries) {
        assert_eq!(a.0, b.0, "entry order");
        if a.0 != part {
            assert_eq!(a.1, b.1, "{} changed", a.0);
        }
    }
    assert_eq!(after.part(part).unwrap(), expected);
}

#[test]
fn docx_edit_keeps_the_package() {
    let original = fixtures::zip(fixtures::DOCX);
    let package = Package::open(original.clone(), LIMITS).unwrap();
    let projection = docx::project(&package).unwrap();
    let patches = projection
        .map(projection.find("recieved").unwrap(), "received")
        .unwrap();
    let edited = docx::apply(&package, &projection, &patches).unwrap();

    let source = package.part(docx::BODY).unwrap();
    let expected = source
        .replace(">We rec<", ">We received<")
        .replace(">ieved the samples", "> the samples");
    assert_ne!(source, expected);
    assert_only(&package, &edited, docx::BODY, &expected);

    let after = docx::project(&Package::open(edited, LIMITS).unwrap()).unwrap();
    assert_eq!(
        after.visible(),
        projection.visible().replace("recieved", "received")
    );
    assert_eq!(original, fixtures::zip(fixtures::DOCX));
}

#[test]
fn odt_edit_keeps_the_package_and_mimetype() {
    let package = open(fixtures::ODT);
    let projection = odt::project(&package).unwrap();
    let patches = projection
        .map(projection.find("recieved").unwrap(), "received")
        .unwrap();
    let edited = odt::apply(&package, &projection, &patches).unwrap();

    let source = package.part(odt::BODY).unwrap();
    let expected = source
        .replace(">rec</text:span>", ">received</text:span>")
        .replace(">ieved</text:span>", "></text:span>");
    assert_only(&package, &edited, odt::BODY, &expected);

    // First local header: stored, no extra field, name then media type.
    assert_eq!(&edited[..4], b"PK\x03\x04");
    assert_eq!(&edited[8..10], [0, 0]);
    assert_eq!(&edited[26..30], [8, 0, 0, 0]);
    assert!(edited[30..].starts_with(b"mimetypeapplication/vnd.oasis.opendocument.text"));

    let patches = projection
        .map(projection.find("tabel").unwrap(), "table ")
        .unwrap();
    assert!(odt::apply(&package, &projection, &patches).is_err());
}

#[test]
fn file_on_disk_keeps_its_bytes() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("original.docx");
    fs::write(&path, fixtures::zip(fixtures::DOCX)).unwrap();
    let before = fs::read(&path).unwrap();
    let package = Package::open(fs::read(&path).unwrap(), LIMITS).unwrap();
    let projection = docx::project(&package).unwrap();
    let patches = projection
        .map(projection.find("recieved").unwrap(), "received")
        .unwrap();
    let edited = docx::apply(&package, &projection, &patches).unwrap();
    fs::write(dir.path().join("edited.docx"), edited).unwrap();
    assert_eq!(fs::read(&path).unwrap(), before);
}

#[test]
fn entities_and_unicode_map_to_source_bytes() {
    let body = fixtures::DOCX[2].1;
    let body = std::str::from_utf8(body).unwrap().replace(
        "samples &amp; controls",
        "caf&#233; &lt;é x\u{301}&gt; tset",
    );
    let mut entries = fixtures::DOCX.to_vec();
    entries[2].1 = body.as_bytes();
    let package = open(&entries);
    let projection = docx::project(&package).unwrap();
    let patches = projection
        .map(projection.find("tset").unwrap(), "<test>")
        .unwrap();
    let edited = docx::apply(&package, &projection, &patches).unwrap();
    let expected = body.replace("tset", "&lt;test&gt;");
    assert_only(&package, &edited, docx::BODY, &expected);
    let found = projection.find("é x").unwrap();
    let accent = found.end - 1..found.end;
    assert_eq!(projection.map(accent, "y"), Err("splits a grapheme"));
}

#[test]
fn hostile_packages_are_refused() {
    let good = fixtures::zip(fixtures::DOCX);
    let refused = |bytes: Vec<u8>, limits: Limits| Package::open(bytes, limits).unwrap_err();

    let small = Limits {
        archive: 100,
        ..LIMITS
    };
    assert_eq!(refused(good.clone(), small), "archive too large");
    let few = Limits {
        entries: 2,
        ..LIMITS
    };
    assert_eq!(refused(good.clone(), few), "too many entries");

    let zeros = vec![0; 4 << 20];
    let bomb = fixtures::zip(&[("word/document.xml", &zeros)]);
    assert!(bomb.len() < 64 << 10);
    let tight = Limits {
        decompressed: 1 << 20,
        ..LIMITS
    };
    assert_eq!(refused(bomb, tight), "decompressed data too large");

    for name in ["../evil.xml", "/etc/evil", "a/..\\evil", "word/../../evil"] {
        let bytes = fixtures::zip(&[(name, b"x")]);
        assert!(
            refused(bytes, LIMITS).starts_with("unsafe entry name"),
            "{name}"
        );
    }

    // The writer refuses duplicate names, so patch one after writing.
    let mut twice = fixtures::zip(&[("part-a", b"1"), ("part-b", b"2")]);
    for i in 0..twice.len() - 5 {
        if twice[i..].starts_with(b"part-b") {
            twice[i + 5] = b'a';
        }
    }
    assert_eq!(refused(twice, LIMITS), "duplicate entry names");

    let signed = fixtures::zip(&[("_xmlsignatures/sig1.xml", b"x")]);
    assert_eq!(refused(signed, LIMITS), "signed package");
}

#[test]
fn hostile_xml_is_refused() {
    let with_body = |xml: &str| {
        let mut entries = fixtures::DOCX.to_vec();
        entries[2].1 = xml.as_bytes();
        docx::project(&open(&entries)).unwrap_err()
    };
    let external = r#"<!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/hostname">]><d>&x;</d>"#;
    assert!(with_body(external).contains("DTD"));
    let deep = format!("{}{}", "<a>".repeat(100_000), "</a>".repeat(100_000));
    assert_eq!(with_body(&deep), "XML: nesting too deep");
    assert!(with_body("<a><b></a>").starts_with("XML:"));
}

fn tex_root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("fixtures/tex/project")
}

fn snapshot(dir: &Path, base: &Path, out: &mut BTreeMap<PathBuf, Vec<u8>>) {
    for entry in fs::read_dir(dir).unwrap() {
        let path = entry.unwrap().path();
        if path.is_dir() {
            snapshot(&path, base, out);
        } else {
            out.insert(
                path.strip_prefix(base).unwrap().into(),
                fs::read(path).unwrap(),
            );
        }
    }
}

fn files(dir: &Path) -> BTreeMap<PathBuf, Vec<u8>> {
    let mut out = BTreeMap::new();
    snapshot(dir, dir, &mut out);
    out
}

#[test]
fn tex_ranges_and_include_limits() {
    let project = tex::project(&tex_root(), "main.tex").unwrap();
    assert_eq!(
        project.files,
        ["main.tex", "chapters/methods.tex", "chapters/loop.tex"]
    );
    assert_eq!(
        project.issues,
        [
            "include cycle: chapters/methods",
            "missing file: chapters/missing",
            "outside root: ../outside",
            "dynamic path: \\dynamic",
        ]
    );
    let projection = &project.projection;
    assert!(!projection.visible().contains("OUTSIDE-SECRET"));
    assert!(!tex_root().join("nativefy-probe-executed").exists());
    assert!(!Path::new("nativefy-probe-executed").exists());

    // Segments tile every loaded file.
    for part in &project.files {
        let mut at = 0;
        for s in projection.segments.iter().filter(|s| &s.part == part) {
            assert_eq!(s.src.start, at);
            assert_eq!(s.text, projection.parts[part][s.src.clone()]);
            at = s.src.end;
        }
        assert_eq!(at, projection.parts[part].len());
    }

    let reason = |needle| blocked(projection, needle);
    assert_eq!(reason("{article}"), "command argument");
    assert_eq!(reason("silva2020"), "citation key");
    assert_eq!(reason("in a comment"), "comment");
    assert_eq!(reason("x_{recieve}"), "math");
    assert_eq!(reason("recieve = 1"), "math");
    assert_eq!(reason("{secret}"), "verbatim");
    assert_eq!(reason("|recieve|"), "verbatim");
    assert_eq!(reason("BRCA1"), "unknown macro");
    assert_eq!(reason("recieve this"), "unknown macro");
    assert_eq!(reason("touch"), "unknown macro");
    assert_eq!(reason("fig:one"), "label or reference");
    assert_eq!(reason("chapters/missing"), "include command");
    assert_eq!(reason("Trailing"), "after end of document");
    assert_eq!(reason("from \\emph{two"), "markup");

    let safe: String = projection
        .segments
        .iter()
        .filter(|s| s.blocked.is_none())
        .map(|s| s.text.as_str())
        .collect();
    for prose in [
        "Recieved samples",
        "We recieve data from ",
        "two",
        "now.",
        "definately",
    ] {
        assert!(safe.contains(prose), "{prose}");
    }
    for hidden in ["silva2020", "BRCA1", "touch", "comment", "fig:one", "= 1"] {
        assert!(!safe.contains(hidden), "{hidden}");
    }
}

#[test]
fn tex_edit_touches_only_mapped_bytes() {
    let before = files(&tex_root());
    let project = tex::project(&tex_root(), "main.tex").unwrap();
    let patches = project
        .projection
        .map(project.projection.find("definately").unwrap(), "definitely")
        .unwrap();
    assert_eq!(patches.len(), 1);
    let copy = tempfile::tempdir().unwrap();
    tex::apply_to_copy(&project, &patches, copy.path()).unwrap();

    let after = files(copy.path());
    assert_eq!(after.len(), project.files.len());
    for (name, bytes) in &after {
        let mut expected = before[name].clone();
        if name == Path::new("chapters/methods.tex") {
            expected.splice(patches[0].range.clone(), *b"definitely");
            assert_ne!(expected, before[name]);
        }
        assert_eq!(bytes, &expected, "{name:?}");
    }
    assert_eq!(files(&tex_root()), before);
    assert!(tex::apply_to_copy(&project, &patches, copy.path()).is_err());

    let special = project
        .projection
        .map(project.projection.find("definately").unwrap(), "\\input{x}")
        .unwrap();
    let other = tempfile::tempdir().unwrap();
    assert!(tex::apply_to_copy(&project, &special, other.path()).is_err());
}

#[cfg(unix)]
#[test]
fn tex_links_cannot_leave_the_root() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().join("root");
    fs::create_dir(&root).unwrap();
    fs::write(dir.path().join("secret.tex"), "OUTSIDE-SECRET").unwrap();
    std::os::unix::fs::symlink(dir.path().join("secret.tex"), root.join("link.tex")).unwrap();
    std::os::unix::fs::symlink(dir.path(), root.join("up")).unwrap();
    let main = "\\begin{document}\n\\input{link}\n\\input{up/secret}\n\\input{/etc/hostname}\n\\end{document}\n";
    fs::write(root.join("main.tex"), main).unwrap();

    let project = tex::project(&root, "main.tex").unwrap();
    assert_eq!(project.files, ["main.tex"]);
    assert_eq!(project.issues.len(), 3);
    assert!(project.issues.iter().all(|i| i.starts_with("outside root")));
    assert!(!project.projection.visible().contains("OUTSIDE-SECRET"));
    assert!(tex::project(&root, "../secret.tex").is_err());
}
