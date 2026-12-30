//! Prints what Quick Import makes of a file.

fn main() {
    let path = std::env::args_os().nth(1).expect("a file");
    match nativefy_documents::import(path.as_ref()) {
        Ok(import) => println!("{}\n----\n{}", import.text, import.summary()),
        Err(error) => println!("{error}"),
    }
}
