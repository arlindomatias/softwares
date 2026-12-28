//! T03 and T05: round trips, refusals, links, backups and failed writes.

use std::fs;
use std::os::unix::fs::{MetadataExt, PermissionsExt, symlink};
use std::path::{Path, PathBuf};
use std::process::Command;

use nativefy_documents::{LineEnding, MAX_BYTES, OpenError, SaveFailure, open, save_as};
use tempfile::TempDir;

fn folder() -> (TempDir, PathBuf) {
    let folder = tempfile::tempdir().unwrap();
    let path = folder.path().canonicalize().unwrap();
    (folder, path)
}

fn file(folder: &Path, name: &str, bytes: &[u8]) -> PathBuf {
    let path = folder.join(name);
    fs::write(&path, bytes).unwrap();
    path
}

fn mode(path: &Path) -> u32 {
    fs::metadata(path).unwrap().mode() & 0o777
}

fn set_mode(path: &Path, mode: u32) {
    fs::set_permissions(path, fs::Permissions::from_mode(mode)).unwrap();
}

fn names(folder: &Path) -> Vec<String> {
    let mut names: Vec<String> = fs::read_dir(folder)
        .unwrap()
        .map(|entry| entry.unwrap().file_name().into_string().unwrap())
        .collect();
    names.sort();
    names
}

const SOURCES: &[&str] = &[
    "",
    "one\ntwo\n",
    "one\r\ntwo\r\n",
    "one\rtwo\r",
    "one\ntwo\r\nthree\rfour\n\rfive",
    "no final newline",
    "\r\n\r\n\n",
    "\u{FEFF}with a mark\r\n",
    "\u{FEFF}",
    "é 世 👨\u{200D}👩\u{200D}👧 \t trailing   \n",
    "form\u{c}feed \u{2028}line \u{b}\n",
];

#[test]
fn untouched_and_edited_sources_round_trip() {
    let (_keep, dir) = folder();
    for (index, source) in SOURCES.iter().enumerate() {
        let path = file(&dir, &format!("{index}.txt"), source.as_bytes());
        let before = fs::metadata(&path).unwrap();
        let (document, text) = open(&path).unwrap();
        assert_eq!(document.has_bom(), source.starts_with('\u{FEFF}'));
        assert_eq!(text, source.trim_start_matches('\u{FEFF}'));

        let saved = document.save(&text).unwrap();
        assert!(!saved.written && saved.backup.is_none());
        assert_eq!(fs::read(&path).unwrap(), source.as_bytes());
        let after = fs::metadata(&path).unwrap();
        assert_eq!(
            (before.ino(), before.mtime_nsec()),
            (after.ino(), after.mtime_nsec())
        );

        let edited = format!("X{text}");
        let saved = saved.file.save(&edited).unwrap();
        assert!(saved.written);
        let mark = if document.has_bom() { "\u{FEFF}" } else { "" };
        assert_eq!(
            fs::read(&path).unwrap(),
            format!("{mark}{edited}").as_bytes()
        );
        assert_eq!(fs::read(saved.backup.unwrap()).unwrap(), source.as_bytes());
        assert_eq!(open(&path).unwrap().1, edited);
    }
    assert!(!names(&dir).iter().any(|n| n.contains("nativefy-tmp")));
}

#[test]
fn other_encodings_are_refused_unchanged() {
    let (_keep, dir) = folder();
    let cases: &[(&[u8], OpenError)] = &[
        (b"caf\xE9\n", OpenError::NotUtf8(3)),
        (b"\xEF\xBB\xBFab\xC0\xAF", OpenError::NotUtf8(5)),
        (b"\xED\xA0\x80", OpenError::NotUtf8(0)),
        (b"ab\xE4\xB8", OpenError::NotUtf8(2)),
        (b"\xFF\xFEa\0b\0", OpenError::Utf16),
        (b"\xFE\xFF\0a", OpenError::Utf16),
        (b"\xFF\xFE\0\0a\0\0\0", OpenError::Utf16),
        (b"a\0b\0", OpenError::Nul),
        (b"binary\0data", OpenError::Nul),
    ];
    let separators: &[(&[u8], OpenError)] = &[
        (b"a\xE2\x80\xA9b", OpenError::Separator('\u{2029}')),
        (b"a\xC2\x85b", OpenError::Separator('\u{85}')),
        (b"a\x1Cb", OpenError::Separator('\u{1C}')),
    ];
    for (bytes, expected) in cases.iter().chain(separators) {
        let path = file(&dir, "bad.txt", bytes);
        assert_eq!(open(&path).unwrap_err(), *expected, "{bytes:?}");
        assert_eq!(fs::read(&path).unwrap(), *bytes);
    }
}

#[test]
fn size_and_kind_limits() {
    let (_keep, dir) = folder();
    let path = file(&dir, "big.txt", &vec![b'a'; MAX_BYTES]);
    assert_eq!(open(&path).unwrap().1.len(), MAX_BYTES);
    let big = file(&dir, "bigger.txt", &vec![b'a'; MAX_BYTES + 1]);
    assert_eq!(open(&big).unwrap_err(), OpenError::TooLarge);
    assert_eq!(
        save_as(&big, "small", false, None).unwrap_err().failure,
        SaveFailure::TooLarge
    );
    assert_eq!(fs::metadata(&big).unwrap().len(), MAX_BYTES as u64 + 1);

    assert_eq!(open(&dir).unwrap_err(), OpenError::NotAFile);
    let pipe = dir.join("pipe");
    assert!(
        Command::new("mkfifo")
            .arg(&pipe)
            .status()
            .unwrap()
            .success()
    );
    assert_eq!(open(&pipe).unwrap_err(), OpenError::NotAFile);
    assert_eq!(
        save_as(&pipe, "text", false, None).unwrap_err().failure,
        SaveFailure::NotAFile
    );
}

#[test]
fn a_new_file_is_private_and_needs_no_backup() {
    let (_keep, dir) = folder();
    let saved = save_as(&dir.join("new.md"), "text\n", false, None).unwrap();
    assert!(saved.written && saved.backup.is_none());
    assert_eq!(mode(saved.file.path()), 0o600);
    assert_eq!(names(&dir), ["new.md"]);
    let error = save_as(&dir.join("nul.md"), "a\0", false, None).unwrap_err();
    assert_eq!(error.failure, SaveFailure::Nul);
    assert_eq!(names(&dir), ["new.md"]);
}

#[test]
fn overwriting_keeps_numbered_backups_and_permissions() {
    let (_keep, dir) = folder();
    let path = file(&dir, "paper.md", b"v1");
    set_mode(&path, 0o640);
    file(&dir, "paper.backup-7.md", b"mine");
    let mut before = fs::File::open(&path).unwrap();
    let saved = save_as(&path, "v2", false, None).unwrap();
    assert_eq!(
        saved.backup.as_deref(),
        Some(dir.join("paper.backup-8.md").as_path())
    );
    // The file is replaced, never rewritten in place.
    let mut old = String::new();
    std::io::Read::read_to_string(&mut before, &mut old).unwrap();
    assert_eq!(old, "v1");
    let saved = saved.file.save("v3").unwrap();
    assert_eq!(
        saved.backup.as_deref(),
        Some(dir.join("paper.backup-9.md").as_path())
    );
    for (name, content) in [
        ("paper.md", "v3"),
        ("paper.backup-7.md", "mine"),
        ("paper.backup-8.md", "v1"),
        ("paper.backup-9.md", "v2"),
    ] {
        assert_eq!(fs::read_to_string(dir.join(name)).unwrap(), content);
    }
    assert_eq!(mode(&path), 0o640);
    assert_eq!(mode(&dir.join("paper.backup-8.md")), 0o640);
    assert_eq!(names(&dir).len(), 4);
}

#[test]
fn only_our_oldest_backups_are_removed() {
    let (_folder, dir) = folder();
    let path = file(&dir, "paper.md", b"v0");
    // Not made by Nativefy: a similar name, another document, a link.
    file(&dir, "paper.backup-0.md", b"mine");
    file(&dir, "other.backup-1.md", b"other");
    symlink(
        dir.join("paper.backup-1.md"),
        dir.join("paper.backup-00.md"),
    )
    .unwrap();
    let (mut document, _) = open(&path).unwrap();
    let mut save = |n: usize| {
        document = document.save(&format!("v{n}")).unwrap().file;
    };
    (1..=10).for_each(&mut save);
    // Edited since, so it is the user's now.
    file(&dir, "paper.backup-2.md", b"edited");
    assert!(dir.join("paper.backup-1.md").exists());

    (11..=14).for_each(&mut save);
    let mut expected: Vec<String> = [0, 2]
        .into_iter()
        .chain(5..=14)
        .map(|n| format!("paper.backup-{n}.md"))
        .chain(["paper.backup-00.md", "other.backup-1.md", "paper.md"].map(String::from))
        .collect();
    expected.sort();
    assert_eq!(names(&dir), expected);
    assert_eq!(fs::read(dir.join("paper.backup-2.md")).unwrap(), b"edited");
    assert_eq!(fs::read(dir.join("paper.backup-5.md")).unwrap(), b"v4");
    assert_eq!(fs::read(dir.join("paper.backup-14.md")).unwrap(), b"v13");
}

#[test]
fn user_attributes_survive() {
    let (_keep, dir) = folder();
    let path = file(&dir, "paper.txt", b"v1");
    if let Err(error) =
        rustix::fs::setxattr(&path, "user.note", b"kept", rustix::fs::XattrFlags::empty())
    {
        eprintln!("skipped, no user attributes here: {error}");
        return;
    }
    let saved = save_as(&path, "v2", false, None).unwrap();
    for path in [&path, &saved.backup.unwrap()] {
        let mut value = [0; 16];
        let length = rustix::fs::getxattr(path, "user.note", &mut value[..]).unwrap();
        assert_eq!(&value[..length], b"kept");
    }
}

#[test]
fn a_changed_or_removed_source_is_a_conflict() {
    let (_keep, dir) = folder();
    let path = file(&dir, "a.txt", b"opened");
    let (document, _) = open(&path).unwrap();

    fs::write(&path, b"theirs").unwrap();
    let error = document.save("mine").unwrap_err();
    assert_eq!(error.failure, SaveFailure::Changed);
    assert!(error.is_conflict());
    // Save As to the same place is the same save.
    let error = save_as(&path, "mine", false, Some(&document)).unwrap_err();
    assert_eq!(error.failure, SaveFailure::Changed);
    // An unchanged buffer does not hide the conflict.
    assert_eq!(
        document.save("opened").unwrap_err().failure,
        SaveFailure::Changed
    );
    assert_eq!(fs::read(&path).unwrap(), b"theirs");

    fs::remove_file(&path).unwrap();
    let error = document.save("mine").unwrap_err();
    assert_eq!(error.failure, SaveFailure::Missing);
    assert!(names(&dir).is_empty());
    // Save As to the old place creates it again.
    let saved = save_as(&path, "mine", false, Some(&document)).unwrap();
    assert!(saved.written && saved.backup.is_none());
    assert_eq!(fs::read(&path).unwrap(), b"mine");
}

#[test]
fn links_are_followed_and_never_replaced() {
    let (_keep, dir) = folder();
    let real = file(&dir, "real.txt", b"v1");
    let link = dir.join("link.txt");
    symlink(&real, &link).unwrap();

    let (document, _) = open(&link).unwrap();
    assert_eq!(document.path(), real);
    document.save("v2").unwrap();
    assert!(link.symlink_metadata().unwrap().is_symlink());
    assert_eq!(fs::read(&real).unwrap(), b"v2");

    let saved = save_as(&link, "v3", false, None).unwrap();
    assert_eq!(saved.file.path(), real);
    assert!(link.symlink_metadata().unwrap().is_symlink());
    assert_eq!(fs::read(&real).unwrap(), b"v3");

    let dangling = dir.join("dangling.txt");
    symlink(dir.join("nowhere"), &dangling).unwrap();
    let error = save_as(&dangling, "v4", false, None).unwrap_err();
    assert_eq!(error.failure, SaveFailure::BrokenLink);
    assert!(!dir.join("nowhere").exists());
}

#[test]
fn hard_linked_files_are_not_split() {
    let (_keep, dir) = folder();
    let path = file(&dir, "a.txt", b"v1");
    let other = dir.join("b.txt");
    fs::hard_link(&path, &other).unwrap();
    let (document, _) = open(&path).unwrap();
    assert_eq!(
        document.save("v2").unwrap_err().failure,
        SaveFailure::HardLinked
    );
    let error = save_as(&other, "v2", false, Some(&document)).unwrap_err();
    assert_eq!(error.failure, SaveFailure::HardLinked);
    assert_eq!(fs::read(&path).unwrap(), b"v1");
    assert_eq!(fs::metadata(&path).unwrap().nlink(), 2);
    assert_eq!(names(&dir), ["a.txt", "b.txt"]);
}

#[test]
fn read_only_files_and_folders_stay_untouched() {
    let (_keep, dir) = folder();
    let path = file(&dir, "a.txt", b"v1");
    set_mode(&path, 0o400);
    let (document, _) = open(&path).unwrap();
    let error = document.save("v2").unwrap_err();
    assert_eq!(error.failure, SaveFailure::ReadOnly);
    set_mode(&path, 0o600);

    set_mode(&dir, 0o500);
    let error = document.save("v2").unwrap_err();
    let new = save_as(&dir.join("new.txt"), "v2", false, None).unwrap_err();
    set_mode(&dir, 0o700);
    for error in [error, new] {
        assert!(
            matches!(error.failure, SaveFailure::Temporary(_)),
            "{error}"
        );
    }
    assert_eq!(fs::read(&path).unwrap(), b"v1");
    assert_eq!(names(&dir), ["a.txt"]);
}

#[test]
fn a_failed_backup_stops_the_save() {
    let (_keep, dir) = folder();
    // The name is valid. The backup name is too long.
    let name = format!("{}.txt", "n".repeat(250));
    let path = file(&dir, &name, b"v1");
    let (document, _) = open(&path).unwrap();
    let error = document.save("v2").unwrap_err();
    assert!(matches!(error.failure, SaveFailure::Backup(_)), "{error}");
    assert_eq!(fs::read(&path).unwrap(), b"v1");
    assert_eq!(names(&dir), [name]);
}

/// Runs only as the child of the test below, under a file size limit.
#[test]
#[ignore = "helper process"]
fn full_disk_helper() {
    let Ok(path) = std::env::var("FULL_DISK_FILE") else {
        return;
    };
    let (document, _) = open(Path::new(&path)).unwrap();
    let error = document.save(&"x".repeat(100_000)).unwrap_err();
    println!("outcome: {:?}", error.failure);
    // The backup alone can exceed the limit too.
    let error = document.save("short").unwrap_err();
    println!("outcome: {:?}", error.failure);
}

#[test]
fn a_write_that_runs_out_of_space_changes_nothing() {
    let (_keep, dir) = folder();
    let old = "o".repeat(20_000);
    let path = file(&dir, "a.txt", old.as_bytes());
    // The limit makes writes fail as a full disk would. The signal is ignored
    // so that the write returns an error.
    let output = Command::new("sh")
        .args(["-c", "trap '' XFSZ; ulimit -f 8; exec \"$@\"", "sh"])
        .arg(std::env::current_exe().unwrap())
        .args(["full_disk_helper", "--exact", "--ignored", "--nocapture"])
        .env("FULL_DISK_FILE", &path)
        .output()
        .unwrap();
    let out = String::from_utf8_lossy(&output.stdout);
    assert!(output.status.success(), "{out}");
    assert!(out.contains("outcome: Temporary"), "{out}");
    assert!(out.contains("outcome: Backup"), "{out}");
    assert_eq!(fs::read(&path).unwrap(), old.as_bytes());
    assert_eq!(names(&dir), ["a.txt"]);
}

#[test]
fn line_endings() {
    assert_eq!(LineEnding::dominant(""), LineEnding::Lf);
    assert_eq!(LineEnding::dominant("a\r\nb\n\r\n"), LineEnding::CrLf);
    assert_eq!(LineEnding::dominant("a\rb\n\r"), LineEnding::Cr);
    assert_eq!(LineEnding::dominant("a\r\nb\n"), LineEnding::CrLf);
    assert_eq!(LineEnding::dominant("a\nb\r\n"), LineEnding::Lf);
    assert_eq!(LineEnding::CrLf.convert("a\nb\r\nc\r"), "a\r\nb\r\nc\r\n");
    assert_eq!(LineEnding::Lf.convert("a\r\nb\r"), "a\nb\n");
}
