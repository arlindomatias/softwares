use std::process::ExitCode;
use std::{env, io};

fn main() -> ExitCode {
    let mut args = env::args_os().skip(1);
    let (Some(library), None) = (args.next(), args.next()) else {
        eprintln!("usage: reader-pdf-worker <path to the PDFium library>");
        return ExitCode::from(2);
    };
    match reader_pdf::run(library.as_ref(), io::stdin(), io::stdout()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("reader-pdf-worker: {error}");
            ExitCode::FAILURE
        }
    }
}
