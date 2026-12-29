use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

use nativefy_settings::{
    Dialect, Dirs, Error, Preferences, PreferencesStore, Release, Rigor, Store, TermStore, Theme,
    View,
};

fn temp_dirs() -> (tempfile::TempDir, Dirs) {
    let root = tempfile::tempdir().unwrap();
    let dirs = Dirs {
        config: root.path().join("config/nativefy"),
        data: root.path().join("data/nativefy"),
    };
    (root, dirs)
}

fn opted_in() -> Preferences {
    Preferences {
        dialect: Dialect::EnGb,
        theme: Theme::Dark,
        analysis_delay_ms: 650,
        reopen_last_file: true,
        strict_offline: false,
        diagnostics: false,
        global_shortcut: true,
        keep_running: false,
        power_saving: true,
        release: Release::AtOnce,
        rigor: Rigor::Conservative,
        disabled_rules: vec!["Spaces".into()],
        excluded_apps: vec!["kate".into()],
        substitutions: vec![("teh".into(), "the".into())],
        autocorrect: true,
        view: View {
            zoom: 125,
            line_numbers: true,
            ..View::default()
        },
        keys: [("save".into(), "F6".into())].into(),
    }
}

fn files_under(dir: &Path) -> Vec<PathBuf> {
    let mut files = Vec::new();
    for entry in fs::read_dir(dir).unwrap() {
        let path = entry.unwrap().path();
        if path.is_dir() {
            files.extend(files_under(&path));
        } else {
            files.push(path);
        }
    }
    files
}

#[test]
fn first_run_gives_empty_defaults() {
    let (_root, dirs) = temp_dirs();
    let mut preferences = PreferencesStore::open(&dirs.config);
    let terms = TermStore::open(&dirs.data);
    assert_eq!(preferences.problem(), None);
    assert_eq!(terms.problem(), None);
    let found = preferences.preferences().clone();
    assert_eq!(found.dialect, Dialect::EnUs);
    assert_eq!(found.theme, Theme::System);
    assert_eq!(found.analysis_delay_ms, 400);
    assert!(!found.reopen_last_file);
    assert!(found.keep_running && !found.power_saving);
    assert_eq!(found.release, Release::FiveMinutes);
    assert_eq!(preferences.file_to_reopen(), Ok(None));
    assert!(terms.list().unwrap().is_empty());
    assert!(!dirs.config.exists(), "reading preferences must not write");
}

#[test]
fn preferences_survive_reopen() {
    let (root, dirs) = temp_dirs();
    let document = root.path().join("paper é.txt");
    fs::write(&document, "x").unwrap();
    let mut store = PreferencesStore::open(&dirs.config);
    store.save(opted_in()).unwrap();
    store.record_saved_path(&document).unwrap();

    let mut store = PreferencesStore::open(&dirs.config);
    assert_eq!(store.preferences(), &opted_in());
    assert_eq!(store.file_to_reopen(), Ok(Some(document)));
    assert_eq!(files_under(&dirs.config).len(), 1, "no temporary file left");
}

#[test]
fn partial_file_uses_defaults() {
    let (_root, dirs) = temp_dirs();
    fs::create_dir_all(&dirs.config).unwrap();
    let file = dirs.config.join("settings.toml");
    fs::write(file, "schema_version = 1\ndialect = \"en-GB\"\n").unwrap();
    let store = PreferencesStore::open(&dirs.config);
    assert_eq!(store.problem(), None);
    assert_eq!(store.preferences().dialect, Dialect::EnGb);
    assert_eq!(store.preferences().analysis_delay_ms, 400);
}

#[test]
fn path_is_stored_only_while_opted_in() {
    let (root, dirs) = temp_dirs();
    let document = root.path().join("secret-document-name.txt");
    fs::write(&document, "x").unwrap();
    let file = dirs.config.join("settings.toml");
    let stored = || fs::read_to_string(&file).unwrap();

    let mut store = PreferencesStore::open(&dirs.config);
    store.save(Preferences::default()).unwrap();
    store.record_saved_path(&document).unwrap();
    assert!(!stored().contains("secret-document-name"));

    store.save(opted_in()).unwrap();
    store.record_saved_path(&document).unwrap();
    assert!(stored().contains("secret-document-name"));

    store.save(Preferences::default()).unwrap();
    assert!(!stored().contains("secret-document-name"));
    store.save(opted_in()).unwrap();
    assert!(!stored().contains("secret-document-name"));
}

#[test]
fn unstorable_path_forgets_the_older_one() {
    let (root, dirs) = temp_dirs();
    let document = root.path().join("older.txt");
    let mut store = PreferencesStore::open(&dirs.config);
    store.save(opted_in()).unwrap();
    store.record_saved_path(&document).unwrap();
    let result = store.record_saved_path(Path::new("relative.txt"));
    assert_eq!(result, Err(Error::PathNotStorable));
    let text = fs::read_to_string(dirs.config.join("settings.toml")).unwrap();
    assert!(!text.contains("older.txt"));
}

#[test]
fn missing_last_file_is_reported_once() {
    let (root, dirs) = temp_dirs();
    let mut store = PreferencesStore::open(&dirs.config);
    store.save(opted_in()).unwrap();
    store
        .record_saved_path(&root.path().join("gone.txt"))
        .unwrap();

    let mut store = PreferencesStore::open(&dirs.config);
    let error = store.file_to_reopen().unwrap_err();
    assert_eq!(error, Error::LastFileMissing);
    assert!(!format!("{error} {error:?}").contains("gone.txt"));
    assert_eq!(store.file_to_reopen(), Ok(None));
    assert_eq!(
        PreferencesStore::open(&dirs.config).file_to_reopen(),
        Ok(None)
    );
}

#[test]
fn terms_keep_case_and_unicode() {
    let (_root, dirs) = temp_dirs();
    let mut store = TermStore::open(&dirs.data);
    for term in ["pH", "PH", "ph", "naïve", "β-catenin", "in vitro", "🧬"] {
        assert_eq!(store.add(term), Ok(true), "{term}");
    }
    assert_eq!(store.add("pH"), Ok(false));
    assert_eq!(store.add("  pH  "), Ok(false));
    // Composed and decomposed forms are kept as typed.
    assert_eq!(store.add("nai\u{308}ve"), Ok(true));
    for bad in ["", "   ", "two\nlines", "nul\0"] {
        assert_eq!(store.add(bad), Err(Error::InvalidTerm));
    }
    drop(store);

    let mut store = TermStore::open(&dirs.data);
    assert_eq!(store.list().unwrap().len(), 8);
    assert_eq!(store.remove("PH"), Ok(true));
    assert_eq!(store.remove("PH"), Ok(false));
    let left = TermStore::open(&dirs.data).list().unwrap();
    assert!(left.contains(&"pH".to_owned()));
    assert!(left.contains(&"ph".to_owned()));
    assert!(!left.contains(&"PH".to_owned()));
}

const CHILD_ROOT: &str = "NATIVEFY_TEST_CHILD_ROOT";

/// Does nothing unless `data_survives_separate_processes` starts it.
#[test]
fn child_process_writes() {
    let Some(root) = std::env::var_os(CHILD_ROOT) else {
        return;
    };
    let root = PathBuf::from(root);
    let mut store = PreferencesStore::open(&root.join("config"));
    store.save(opted_in()).unwrap();
    TermStore::open(&root.join("data"))
        .add("angiogenin")
        .unwrap();
}

#[test]
fn data_survives_separate_processes() {
    let root = tempfile::tempdir().unwrap();
    let status = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", "child_process_writes"])
        .env(CHILD_ROOT, root.path())
        .status()
        .unwrap();
    assert!(status.success());
    let preferences = PreferencesStore::open(&root.path().join("config"));
    assert_eq!(preferences.preferences(), &opted_in());
    let terms = TermStore::open(&root.path().join("data"));
    assert_eq!(terms.list().unwrap(), ["angiogenin"]);
}

fn assert_preferences_refused(content: &[u8], expected: Error) {
    let (_root, dirs) = temp_dirs();
    fs::create_dir_all(&dirs.config).unwrap();
    let file = dirs.config.join("settings.toml");
    fs::write(&file, content).unwrap();

    let mut store = PreferencesStore::open(&dirs.config);
    assert_eq!(store.problem(), Some(expected));
    assert_eq!(store.preferences(), &Preferences::default());
    assert_eq!(store.save(opted_in()), Err(expected));
    assert_eq!(store.record_saved_path(Path::new("/a")), Ok(()));
    assert_eq!(store.file_to_reopen(), Ok(None));
    assert_eq!(fs::read(&file).unwrap(), content);
    assert!(!format!("{expected} {expected:?}").contains("marker"));
}

#[test]
fn bad_preferences_stay_byte_identical() {
    let corrupt = Error::Corrupt(Store::Preferences);
    assert_preferences_refused(b"schema_version = 1\nlast_file = \"/marker", corrupt);
    assert_preferences_refused(b"\xff\xfe marker", corrupt);
    assert_preferences_refused(b"", corrupt);
    assert_preferences_refused(b"dialect = \"en-US\"\n", corrupt);
    assert_preferences_refused(b"schema_version = 0\n", corrupt);
    assert_preferences_refused(b"schema_version = 1\nmarker = 1\n", corrupt);
    assert_preferences_refused(b"schema_version = 1\ndialect = \"marker\"\n", corrupt);
    assert_preferences_refused(
        b"schema_version = 2\nmarker = true\n",
        Error::NewerSchema(Store::Preferences),
    );
}

fn assert_database_refused(dirs: &Dirs, expected: Error) {
    let file = dirs.data.join("user.db");
    let before = fs::read(&file).unwrap();
    let mut store = TermStore::open(&dirs.data);
    assert_eq!(store.problem(), Some(expected));
    assert_eq!(store.add("marker"), Err(expected));
    assert_eq!(store.remove("marker"), Err(expected));
    drop(store);
    assert_eq!(fs::read(&file).unwrap(), before);
    assert!(!format!("{expected} {expected:?}").contains("marker"));
}

#[test]
fn garbage_database_stays_byte_identical() {
    let (_root, dirs) = temp_dirs();
    fs::create_dir_all(&dirs.data).unwrap();
    fs::write(dirs.data.join("user.db"), "marker ".repeat(1000)).unwrap();
    assert_database_refused(&dirs, Error::Corrupt(Store::Terms));
}

#[test]
fn truncated_database_stays_byte_identical() {
    let (_root, dirs) = temp_dirs();
    let mut store = TermStore::open(&dirs.data);
    for number in 0..2000 {
        store.add(&format!("term-{number}")).unwrap();
    }
    drop(store);
    let file = dirs.data.join("user.db");
    let bytes = fs::read(&file).unwrap();
    fs::write(&file, &bytes[..bytes.len() / 2]).unwrap();
    assert_database_refused(&dirs, Error::Corrupt(Store::Terms));
}

#[test]
fn newer_database_stays_byte_identical_and_readable() {
    let (_root, dirs) = temp_dirs();
    TermStore::open(&dirs.data).add("kinase").unwrap();
    let file = dirs.data.join("user.db");
    // Bytes 60 to 63 of the SQLite header hold user_version.
    let mut bytes = fs::read(&file).unwrap();
    bytes[60..64].copy_from_slice(&99u32.to_be_bytes());
    fs::write(&file, bytes).unwrap();
    assert_database_refused(&dirs, Error::NewerSchema(Store::Terms));
    assert_eq!(TermStore::open(&dirs.data).list().unwrap(), ["kinase"]);
}

#[test]
fn foreign_database_is_not_adopted() {
    let (_root, dirs) = temp_dirs();
    TermStore::open(&dirs.data);
    let file = dirs.data.join("user.db");
    let mut bytes = fs::read(&file).unwrap();
    // Has tables, but user_version is zero.
    bytes[60..64].copy_from_slice(&0u32.to_be_bytes());
    fs::write(&file, bytes).unwrap();
    assert_database_refused(&dirs, Error::Corrupt(Store::Terms));
}

#[test]
fn no_draft_text_is_persisted() {
    const MARKER: &str = "zq-draft-marker-5f1c9a";
    let (root, dirs) = temp_dirs();
    let document = root.path().join("draft.txt");
    fs::write(&document, format!("Unsaved sentence {MARKER}.")).unwrap();

    let mut preferences = PreferencesStore::open(&dirs.config);
    preferences.save(opted_in()).unwrap();
    preferences.record_saved_path(&document).unwrap();
    TermStore::open(&dirs.data).add("kinase").unwrap();

    for dir in [&dirs.config, &dirs.data] {
        for file in files_under(dir) {
            let bytes = fs::read(&file).unwrap();
            assert!(!bytes.windows(MARKER.len()).any(|w| w == MARKER.as_bytes()));
        }
    }
}

#[test]
fn removed_term_leaves_no_bytes() {
    let (_root, dirs) = temp_dirs();
    let mut store = TermStore::open(&dirs.data);
    store.add("zq-removed-term").unwrap();
    store.remove("zq-removed-term").unwrap();
    drop(store);
    for file in files_under(&dirs.data) {
        let bytes = fs::read(file).unwrap();
        assert!(!bytes.windows(15).any(|w| w == b"zq-removed-term"));
    }
}

#[cfg(unix)]
mod unix {
    use std::os::unix::ffi::OsStrExt;
    use std::os::unix::fs::PermissionsExt;

    use super::*;

    fn mode(path: &Path) -> u32 {
        fs::metadata(path).unwrap().permissions().mode() & 0o777
    }

    fn set_mode(path: &Path, mode: u32) {
        fs::set_permissions(path, fs::Permissions::from_mode(mode)).unwrap();
    }

    #[test]
    fn files_and_folders_are_private() {
        let (_root, dirs) = temp_dirs();
        PreferencesStore::open(&dirs.config)
            .save(opted_in())
            .unwrap();
        TermStore::open(&dirs.data).add("kinase").unwrap();
        assert_eq!(mode(&dirs.config), 0o700);
        assert_eq!(mode(&dirs.data), 0o700);
        assert_eq!(mode(&dirs.config.join("settings.toml")), 0o600);
        assert_eq!(mode(&dirs.data.join("user.db")), 0o600);
    }

    #[test]
    fn non_utf8_path_is_refused() {
        let (_root, dirs) = temp_dirs();
        let mut store = PreferencesStore::open(&dirs.config);
        store.save(opted_in()).unwrap();
        let path = Path::new(std::ffi::OsStr::from_bytes(b"/tmp/\xff.txt"));
        assert_eq!(store.record_saved_path(path), Err(Error::PathNotStorable));
    }

    /// Root ignores these permissions, so this test expects a normal user.
    #[test]
    fn read_only_folders_keep_prior_data() {
        let (_root, dirs) = temp_dirs();
        PreferencesStore::open(&dirs.config)
            .save(opted_in())
            .unwrap();
        TermStore::open(&dirs.data).add("kinase").unwrap();
        let settings = dirs.config.join("settings.toml");
        let before = fs::read(&settings).unwrap();
        set_mode(&dirs.config, 0o500);
        set_mode(&dirs.data, 0o500);
        set_mode(&dirs.data.join("user.db"), 0o400);

        let mut preferences = PreferencesStore::open(&dirs.config);
        let saved = preferences.save(Preferences::default());
        let kept = preferences.preferences().clone();
        let mut terms = TermStore::open(&dirs.data);
        let listed = terms.list();
        let added = terms.add("new");
        let empty = temp_dirs().1;
        fs::create_dir_all(&empty.data).unwrap();
        set_mode(&empty.data, 0o500);
        let missing = TermStore::open(&empty.data).problem();

        set_mode(&dirs.config, 0o700);
        set_mode(&dirs.data, 0o700);
        set_mode(&empty.data, 0o700);

        let denied = std::io::ErrorKind::PermissionDenied;
        assert_eq!(saved, Err(Error::Io(Store::Preferences, denied)));
        assert_eq!(kept, opted_in());
        assert_eq!(fs::read(&settings).unwrap(), before);
        assert_eq!(listed.unwrap(), ["kinase"]);
        assert_eq!(added, Err(Error::Io(Store::Terms, denied)));
        assert_eq!(missing, Some(Error::Io(Store::Terms, denied)));
    }
}

#[test]
fn strict_offline_is_on_unless_the_user_turned_it_off() {
    let (_root, dirs) = temp_dirs();
    let settings = dirs.config.join("settings.toml");
    let open = || PreferencesStore::open(&dirs.config);
    assert!(open().preferences().strict_offline, "no file");
    fs::create_dir_all(&dirs.config).unwrap();
    // As 0.1.0 wrote it.
    let old = "schema_version = 1\ndialect = \"en-GB\"\ntheme = \"dark\"\n\
               analysis_delay_ms = 800\nreopen_last_file = false\n";
    fs::write(&settings, old).unwrap();
    let store = open();
    assert_eq!(store.problem(), None);
    assert_eq!(store.preferences().dialect, Dialect::EnGb);
    assert!(store.preferences().strict_offline && store.preferences().diagnostics);
    for damaged in [
        "schema_version = 1\nstrict_offline = \"false\"\n",
        "schema_version = 1\nstrict_offline = false\nbroken",
        "schema_version = 2\nstrict_offline = false\n",
    ] {
        fs::write(&settings, damaged).unwrap();
        let store = open();
        assert!(store.problem().is_some());
        assert!(store.preferences().strict_offline, "{damaged}");
    }
}

#[test]
fn only_a_changed_choice_adds_a_key() {
    let (_root, dirs) = temp_dirs();
    let settings = dirs.config.join("settings.toml");
    let mut store = PreferencesStore::open(&dirs.config);
    store.save(Preferences::default()).unwrap();
    let text = fs::read_to_string(&settings).unwrap();
    for key in [
        "strict_offline",
        "diagnostics",
        "global_shortcut",
        "rigor",
        "disabled_rules",
        "excluded_apps",
        "substitutions",
        "autocorrect",
        "view",
        "keys",
    ] {
        assert!(!text.contains(key), "{key}");
    }
    let changed = Preferences {
        strict_offline: false,
        diagnostics: false,
        global_shortcut: true,
        keep_running: false,
        power_saving: true,
        release: Release::AtOnce,
        rigor: Rigor::Strict,
        disabled_rules: vec!["AnA".into()],
        excluded_apps: vec!["kate".into()],
        substitutions: vec![("a \"b\"".into(), "ç\\d".into()), ("x".into(), "".into())],
        autocorrect: true,
        ..Preferences::default()
    };
    store.save(changed.clone()).unwrap();
    assert_eq!(PreferencesStore::open(&dirs.config).preferences(), &changed);
}

/// Some users keep their settings in another folder behind a link.
#[cfg(unix)]
#[test]
fn a_linked_settings_file_stays_a_link() {
    let (_keep, dirs) = temp_dirs();
    let real = dirs.data.join("mine.toml");
    fs::create_dir_all(&dirs.data).unwrap();
    fs::create_dir_all(&dirs.config).unwrap();
    fs::write(&real, "schema_version = 1\n").unwrap();
    let link = dirs.config.join("settings.toml");
    std::os::unix::fs::symlink(&real, &link).unwrap();
    PreferencesStore::open(&dirs.config)
        .save(opted_in())
        .unwrap();
    assert!(link.symlink_metadata().unwrap().is_symlink());
    assert!(
        fs::read_to_string(&real)
            .unwrap()
            .contains("reopen_last_file = true")
    );
    assert_eq!(fs::read_dir(&dirs.config).unwrap().count(), 1);
}

#[test]
fn extreme_view_values_are_bounded() {
    let (_root, dirs) = temp_dirs();
    fs::create_dir_all(&dirs.config).unwrap();
    let text = "schema_version = 1\n[view]\nzoom = 0\nfont_size = 4000000000\nline_spacing = 0\n";
    fs::write(dirs.config.join("settings.toml"), text).unwrap();
    let store = PreferencesStore::open(&dirs.config);
    assert_eq!(store.problem(), None);
    let view = store.preferences().view;
    assert_eq!(
        (view.zoom, view.font_size, view.line_spacing),
        (50, 48, 100)
    );
}
