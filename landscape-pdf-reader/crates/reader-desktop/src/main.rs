use std::path::PathBuf;
use std::process::ExitCode;

use reader_desktop::Bench;
use reader_desktop::backend::{start_fake, start_worker};
use reader_desktop::{fake_services, fake_store};

/// The folder of the reader in one of the XDG folders. The variable counts only
/// when it is absolute.
fn folder(variable: &str, fallback: &str) -> PathBuf {
    let base = std::env::var_os(variable).map(PathBuf::from);
    let base = base.filter(|path| path.is_absolute()).unwrap_or_else(|| {
        let home = std::env::home_dir().unwrap_or_default();
        home.join(fallback)
    });
    base.join("landscape-pdf-reader")
}

fn main() -> ExitCode {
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
    let backend = if fake {
        start_fake()
    } else {
        let folder = std::env::current_exe().unwrap_or_default();
        match start_worker(folder.parent().unwrap_or(&folder)) {
            Ok(backend) => backend,
            Err(error) => {
                eprintln!("Cannot start the PDF worker: {error}");
                return ExitCode::FAILURE;
            }
        }
    };
    let bench = match std::env::var("READER_BENCH").as_deref() {
        Ok("first-page") => Some(Bench::FirstPage),
        Ok("interaction") => Some(Bench::Interaction),
        _ => None,
    };
    // A benchmark never opens the notes or the key of the user.
    let (store, services, settings) = if fake || bench.is_some() {
        (fake_store::start().0, fake_services::start().0, None)
    } else {
        let database = folder("XDG_DATA_HOME", ".local/share").join("notes.sqlite");
        let settings = folder("XDG_CONFIG_HOME", ".config").join("chat.json");
        let store = reader_store::start(database);
        (store, reader_services::start(), Some(settings))
    };
    match reader_desktop::run(backend, store, services, file, settings, bench, |_, _| {}) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}
