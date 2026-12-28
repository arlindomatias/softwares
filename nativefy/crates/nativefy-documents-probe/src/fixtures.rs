//! Synthetic packages built from the readable sources in `fixtures/`.

use std::io::{Cursor, Write};
use zip::write::SimpleFileOptions;
use zip::{CompressionMethod, ZipWriter};

macro_rules! sources {
    ($format:literal, $($name:literal),+) => {
        &[$(($name, include_bytes!(concat!("../fixtures/", $format, "/", $name)).as_slice())),+]
    };
}

pub const DOCX: &[(&str, &[u8])] = sources!(
    "docx",
    "[Content_Types].xml",
    "_rels/.rels",
    "word/document.xml",
    "word/comments.xml",
    "word/_rels/document.xml.rels",
    "custom/unknown.bin"
);

pub const ODT: &[(&str, &[u8])] = sources!(
    "odt",
    "mimetype",
    "content.xml",
    "META-INF/manifest.xml",
    "custom/unknown.bin"
);

/// Zip the entries in order. An entry named `mimetype` is stored uncompressed.
pub fn zip(entries: &[(&str, &[u8])]) -> Vec<u8> {
    let mut out = ZipWriter::new(Cursor::new(Vec::new()));
    for (name, data) in entries {
        let method = if *name == "mimetype" {
            CompressionMethod::Stored
        } else {
            CompressionMethod::Deflated
        };
        let options = SimpleFileOptions::default().compression_method(method);
        out.start_file(*name, options).expect("fixture entry");
        out.write_all(data).expect("fixture data");
    }
    out.finish().expect("fixture archive").into_inner()
}
