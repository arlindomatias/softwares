use std::path::PathBuf;
use std::process::ExitCode;

use reader_desktop::Bench;
use reader_desktop::backend::{start_fake, start_worker};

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
    match reader_desktop::run(backend, file, bench, |_, _| {}) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}
