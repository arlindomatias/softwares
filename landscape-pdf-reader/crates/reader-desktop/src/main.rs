use std::path::PathBuf;
use std::process::ExitCode;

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
    if !fake {
        eprintln!("The real PDF worker is not connected yet. Use --fake for generated pages.");
        return ExitCode::from(2);
    }
    let bench = std::env::var_os("READER_BENCH").is_some_and(|value| value == "first-page");
    match reader_desktop::run(file, bench, |_, _| {}) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}
