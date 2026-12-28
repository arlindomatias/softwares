//! Write the synthetic packages and their edited copies for a manual check.

use nativefy_documents_probe::package::{LIMITS, Package};
use nativefy_documents_probe::{docx, fixtures, odt};
use std::path::PathBuf;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let dir = PathBuf::from(std::env::args().nth(1).ok_or("usage: emit <dir>")?);
    std::fs::create_dir_all(&dir)?;

    for (name, entries) in [("docx", fixtures::DOCX), ("odt", fixtures::ODT)] {
        let original = fixtures::zip(entries);
        let package = Package::open(original.clone(), LIMITS)?;
        let projection = if name == "docx" {
            docx::project(&package)?
        } else {
            odt::project(&package)?
        };
        let patches = projection.map(projection.find("recieved")?, "received")?;
        let edited = if name == "docx" {
            docx::apply(&package, &projection, &patches)?
        } else {
            odt::apply(&package, &projection, &patches)?
        };
        std::fs::write(dir.join(format!("original.{name}")), original)?;
        std::fs::write(dir.join(format!("edited.{name}")), edited)?;
    }
    Ok(())
}
