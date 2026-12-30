// Without this, Windows opens a console beside the reader.
#![cfg_attr(windows, windows_subsystem = "windows")]

use std::path::PathBuf;
use std::process::ExitCode;

use reader_desktop::backend::{start_fake, start_worker};
use reader_desktop::handover::{self, Start};
use reader_desktop::{Bench, Files};
use reader_desktop::{fake_services, fake_store};

/// The variable and the fallback of the folder for notes and the one for settings.
const FOLDERS: [(&str, &str); 2] = if cfg!(windows) {
    [
        ("LOCALAPPDATA", "AppData/Local"),
        ("APPDATA", "AppData/Roaming"),
    ]
} else {
    [
        ("XDG_DATA_HOME", ".local/share"),
        ("XDG_CONFIG_HOME", ".config"),
    ]
};

/// Tells the installer that the reader is open (packaging/windows.iss).
#[cfg(windows)]
fn mark_open() {
    use std::ffi::c_void;
    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn CreateMutexW(security: *const c_void, owned: i32, name: *const u16) -> *mut c_void;
    }
    let name: Vec<u16> = "LandscapePdfReader\0".encode_utf16().collect();
    // SAFETY: the name ends with a zero and lives longer than the call. Windows
    // closes the mutex when the reader ends.
    unsafe { CreateMutexW(std::ptr::null(), 0, name.as_ptr()) };
}

/// Windows shows no console, so an error needs a window.
fn fail(error: &str) -> ExitCode {
    eprintln!("{error}");
    #[cfg(windows)]
    rfd::MessageDialog::new()
        .set_level(rfd::MessageLevel::Error)
        .set_title("Landscape PDF Reader")
        .set_description(error)
        .show();
    ExitCode::FAILURE
}

/// The folder of the reader in one of `FOLDERS`. The variable counts only when it
/// is absolute.
fn folder((variable, fallback): (&str, &str)) -> PathBuf {
    let base = std::env::var_os(variable).map(PathBuf::from);
    let base = base.filter(|path| path.is_absolute()).unwrap_or_else(|| {
        let home = std::env::home_dir().unwrap_or_default();
        home.join(fallback)
    });
    base.join("landscape-pdf-reader")
}

fn main() -> ExitCode {
    #[cfg(windows)]
    mark_open();
    let mut fake = false;
    let mut file = None;
    for argument in std::env::args_os().skip(1) {
        if argument == "--fake" {
            fake = true;
        } else if file.is_none() && !argument.to_string_lossy().starts_with("--") {
            file = Some(PathBuf::from(argument));
        } else {
            eprintln!("Usage: reader-desktop [--fake] [file.pdf]");
            return ExitCode::from(2);
        }
    }
    let bench = match std::env::var("READER_BENCH").as_deref() {
        Ok("first-page") => Some(Bench::FirstPage),
        Ok("interaction") => Some(Bench::Interaction),
        _ => None,
    };
    // A benchmark never opens the notes or the key of the user.
    let mut files = None;
    if !fake && bench.is_none() {
        let data = folder(FOLDERS[0]);
        let first = match handover::start(&data.join("session.json"), file.as_deref()) {
            Start::First(first) => Some(first),
            Start::Second => None,
            Start::Done => return ExitCode::SUCCESS,
        };
        files = Some(Files {
            notes: data.join("notes.sqlite"),
            settings: folder(FOLDERS[1]).join("settings.json"),
            chat_settings: folder(FOLDERS[1]).join("chat.json"),
            first,
        });
    }
    let backend = if fake {
        start_fake()
    } else {
        let folder = std::env::current_exe().unwrap_or_default();
        match start_worker(folder.parent().unwrap_or(&folder)) {
            Ok(backend) => backend,
            Err(error) => return fail(&format!("Cannot start the PDF worker: {error}")),
        }
    };
    let (store, services) = match &files {
        Some(files) => (
            reader_store::start(files.notes.clone()),
            reader_services::start(),
        ),
        None => (fake_store::start().0, fake_services::start().0),
    };
    match reader_desktop::run(backend, store, services, file, files, bench, |_, _| {}) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => fail(&error.to_string()),
    }
}
