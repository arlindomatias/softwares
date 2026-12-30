//! T05: faults between the protocol steps.

use std::cell::RefCell;
use std::fs;
use std::io;
use std::os::unix::fs::{MetadataExt, PermissionsExt, symlink};
use std::path::{Path, PathBuf};
use std::process::Command;

use tempfile::TempDir;

use super::*;
use crate::open;

const OLD: &str = "old text\r\nsecond\n";
const NEW: &str = "new text\r\nsecond\n";

const STEPS: [Step; 8] = [
    Step::Checked,
    Step::Created,
    Step::Written,
    Step::Verified,
    Step::BackedUp,
    Step::Rechecked,
    Step::Renamed,
    Step::Flushed,
];

fn fixture() -> (TempDir, PathBuf) {
    let folder = tempfile::tempdir().unwrap();
    let path = folder.path().canonicalize().unwrap().join("paper.md");
    fs::write(&path, OLD).unwrap();
    (folder, path)
}

fn names(folder: &Path) -> Vec<String> {
    let mut names: Vec<String> = fs::read_dir(folder)
        .unwrap()
        .map(|entry| entry.unwrap().file_name().into_string().unwrap())
        .collect();
    names.sort();
    names
}

fn read(path: &Path) -> String {
    fs::read_to_string(path).unwrap()
}

fn failure(result: Result<Saved, SaveError>) -> SaveError {
    result.expect_err("the save must not report success")
}

#[test]
fn every_injected_fault_keeps_the_original_or_a_backup() {
    for step in STEPS {
        let (folder, path) = fixture();
        let (file, _) = open(&path).unwrap();
        let error = failure(file.save_with(NEW, &|at| {
            if at == step {
                Err(io::ErrorKind::StorageFull.into())
            } else {
                Ok(())
            }
        }));
        let committed = matches!(step, Step::Renamed | Step::Flushed);
        if committed {
            assert_eq!(error.failure, SaveFailure::Unconfirmed, "{step:?}");
            assert_eq!(read(&path), NEW);
            assert_eq!(read(error.backup.as_deref().unwrap()), OLD);
        } else {
            assert_eq!(read(&path), OLD, "{step:?}");
            assert!(!matches!(error.failure, SaveFailure::Unconfirmed));
        }
        if let Some(backup) = &error.backup {
            assert_eq!(read(backup), OLD);
            assert!(error.to_string().contains("paper.backup-1.md"), "{error}");
        }
        let left = names(folder.path());
        assert!(!left.iter().any(|n| n.contains(TEMPORARY_MARK)), "{left:?}");
        // Saving again works and leaves the right content.
        if !committed {
            file.save(NEW).unwrap();
        } else {
            assert!(!file.save(NEW).unwrap().written);
        }
        assert_eq!(read(&path), NEW);
    }
}

/// Runs only as the child of the test below. It dies at the given step.
#[test]
#[ignore = "helper process"]
fn crash_helper() {
    let (Ok(path), Ok(step)) = (std::env::var("CRASH_FILE"), std::env::var("CRASH_STEP")) else {
        return;
    };
    let (file, _) = open(Path::new(&path)).unwrap();
    let _ = file.save_with(NEW, &|at| {
        if format!("{at:?}") == step {
            std::process::abort();
        }
        Ok(())
    });
}

#[test]
fn a_crash_at_any_step_keeps_the_original_or_a_backup() {
    for step in STEPS {
        let (folder, path) = fixture();
        let status = Command::new(std::env::current_exe().unwrap())
            .args(["save::tests::crash_helper", "--exact", "--ignored"])
            .env("CRASH_FILE", &path)
            .env("CRASH_STEP", format!("{step:?}"))
            .output()
            .unwrap()
            .status;
        assert!(!status.success(), "{step:?} did not crash");
        let backup = folder.path().join("paper.backup-1.md");
        if read(&path) != OLD {
            assert_eq!(read(&path), NEW, "{step:?}");
            assert_eq!(read(&backup), OLD);
        }
        for name in names(folder.path()) {
            assert!(
                name == "paper.md"
                    || name == "paper.backup-1.md"
                    || name.starts_with(".paper.md.nativefy-tmp-"),
                "{step:?} left {name}"
            );
        }
    }
}

/// Runs `change` when the save reaches `step`.
fn interfere(step: Step, change: impl Fn(&Path)) -> (TempDir, PathBuf, SaveError) {
    let (folder, path) = fixture();
    let (file, _) = open(&path).unwrap();
    let error = failure(file.save_with(NEW, &|at| {
        if at == step {
            change(&path);
        }
        Ok(())
    }));
    (folder, path, error)
}

#[test]
fn a_change_during_the_save_is_kept() {
    for step in [Step::Checked, Step::Written, Step::BackedUp] {
        let (_folder, path, error) = interfere(step, |path| fs::write(path, "theirs").unwrap());
        assert_eq!(error.failure, SaveFailure::Changed, "{step:?}");
        assert_eq!(read(&path), "theirs");
    }
}

#[test]
fn a_replacement_with_equal_content_is_still_a_change() {
    let (_folder, path, error) = interfere(Step::BackedUp, |path| {
        let other = path.with_extension("other");
        fs::write(&other, OLD).unwrap();
        fs::rename(other, path).unwrap();
    });
    assert_eq!(error.failure, SaveFailure::Changed);
    assert_eq!(read(&path), OLD);
}

#[test]
fn a_deletion_or_link_during_the_save_is_refused() {
    let (_folder, path, error) = interfere(Step::BackedUp, |path| fs::remove_file(path).unwrap());
    assert_eq!(error.failure, SaveFailure::Missing);
    assert!(!path.exists());
    assert_eq!(read(error.backup.as_deref().unwrap()), OLD);

    let (_folder, path, error) = interfere(Step::BackedUp, |path| {
        let real = path.with_extension("real");
        fs::rename(path, &real).unwrap();
        symlink(real, path).unwrap();
    });
    assert_eq!(error.failure, SaveFailure::Link);
    assert!(path.symlink_metadata().unwrap().is_symlink());
    assert_eq!(read(&path), OLD);
}

#[test]
fn a_new_file_never_overwrites_a_late_one() {
    let (folder, _) = fixture();
    let target = folder.path().canonicalize().unwrap().join("new.md");
    for step in [Step::Checked, Step::BackedUp, Step::Rechecked] {
        let error = failure(write(
            &target,
            None,
            false,
            encoded(NEW, false).unwrap(),
            MAX_BYTES,
            &|at| {
                if at == step {
                    fs::write(&target, "theirs").unwrap();
                }
                Ok(())
            },
        ));
        assert_eq!(error.failure, SaveFailure::Appeared, "{step:?}");
        assert_eq!(read(&target), "theirs");
        fs::remove_file(&target).unwrap();
    }
}

#[test]
fn the_temporary_file_is_private_and_recognizable() {
    let (folder, path) = fixture();
    fs::set_permissions(&path, fs::Permissions::from_mode(0o644)).unwrap();
    let (file, _) = open(&path).unwrap();
    let seen = RefCell::new(Vec::new());
    file.save_with(NEW, &|at| {
        if at == Step::Written {
            for name in names(folder.path()) {
                if name.contains(TEMPORARY_MARK) {
                    let mode = fs::metadata(folder.path().join(&name)).unwrap().mode();
                    seen.borrow_mut().push((name, mode & 0o777));
                }
            }
        }
        Ok(())
    })
    .unwrap();
    let seen = seen.into_inner();
    assert_eq!(seen.len(), 1);
    assert!(seen[0].0.starts_with(".paper.md.nativefy-tmp-"));
    assert_eq!(seen[0].1, 0o600);
}

#[test]
fn a_damaged_temporary_file_is_never_committed() {
    let (folder, path) = fixture();
    let (file, _) = open(&path).unwrap();
    let error = failure(file.save_with(NEW, &|at| {
        if at == Step::Written {
            for name in names(folder.path()) {
                if name.contains(TEMPORARY_MARK) {
                    fs::write(folder.path().join(name), "damaged").unwrap();
                }
            }
        }
        Ok(())
    }));
    assert!(matches!(error.failure, SaveFailure::Temporary(_)));
    assert_eq!(read(&path), OLD);
}

#[test]
fn a_damaged_result_is_not_confirmed() {
    let (_folder, path, error) =
        interfere(Step::Flushed, |path| fs::write(path, "damaged").unwrap());
    assert_eq!(error.failure, SaveFailure::Unconfirmed);
    assert_eq!(read(error.backup.as_deref().unwrap()), OLD);
    assert_eq!(read(&path), "damaged");
}

#[test]
fn a_new_file_never_replaces_another_without_an_exclusive_rename() {
    let folder = tempfile::tempdir().unwrap();
    let path = folder.path().join("a.txt");
    let temporary = |text: &str| {
        let mut file = NamedTempFile::new_in(folder.path()).unwrap();
        file.write_all(text.as_bytes()).unwrap();
        file
    };
    persist_over_empty(temporary("first"), &path).unwrap();
    assert_eq!(fs::read(&path).unwrap(), b"first");
    let error = persist_over_empty(temporary("second"), &path).unwrap_err();
    assert_eq!(error.error.kind(), io::ErrorKind::AlreadyExists);
    drop(error);
    assert_eq!(fs::read(&path).unwrap(), b"first");
    assert_eq!(fs::read_dir(folder.path()).unwrap().count(), 1);
}
