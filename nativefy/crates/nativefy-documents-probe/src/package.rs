//! Bounded ZIP reading and single-part rewriting. Nothing is extracted to disk.

use std::io::{Cursor, Read, Write};
use zip::{ZipArchive, ZipWriter};

#[derive(Debug, Clone, Copy)]
pub struct Limits {
    pub archive: usize,
    pub entries: usize,
    pub decompressed: usize,
}

pub const LIMITS: Limits = Limits {
    archive: 8 << 20,
    entries: 256,
    decompressed: 32 << 20,
};

#[derive(Debug)]
pub struct Package {
    bytes: Vec<u8>,
    /// Names and decompressed content in central directory order.
    pub entries: Vec<(String, Vec<u8>)>,
}

impl Package {
    pub fn open(bytes: Vec<u8>, limits: Limits) -> Result<Self, String> {
        if bytes.len() > limits.archive {
            return Err("archive too large".into());
        }
        let mut zip = ZipArchive::new(Cursor::new(&bytes)).map_err(|e| format!("ZIP: {e}"))?;
        if zip.has_duplicate_names() {
            return Err("duplicate entry names".into());
        }
        if zip.len() > limits.entries {
            return Err("too many entries".into());
        }
        let mut left = limits.decompressed;
        let mut entries = Vec::new();
        for i in 0..zip.len() {
            let file = zip.by_index(i).map_err(|e| format!("ZIP: {e}"))?;
            let name = file.name().map_err(|e| format!("ZIP: {e}"))?.into_owned();
            if unsafe_name(&name) {
                return Err(format!("unsafe entry name: {name}"));
            }
            if name.starts_with("_xmlsignatures/") || name == "META-INF/documentsignatures.xml" {
                return Err("signed package".into());
            }
            // Declared sizes are not trusted.
            let mut data = Vec::new();
            file.take(left as u64 + 1)
                .read_to_end(&mut data)
                .map_err(|e| format!("ZIP: {e}"))?;
            left = left
                .checked_sub(data.len())
                .ok_or("decompressed data too large")?;
            entries.push((name, data));
        }
        Ok(Self { bytes, entries })
    }

    pub fn part(&self, name: &str) -> Result<&str, String> {
        let (_, data) = self
            .entries
            .iter()
            .find(|e| e.0 == name)
            .ok_or_else(|| format!("missing part: {name}"))?;
        std::str::from_utf8(data).map_err(|_| format!("{name} is not UTF-8"))
    }

    /// A new archive with one part replaced. Other entries are copied still compressed.
    pub fn with_part(&self, name: &str, data: &[u8]) -> Result<Vec<u8>, String> {
        let err = |e: zip::result::ZipError| format!("ZIP: {e}");
        let mut source = ZipArchive::new(Cursor::new(&self.bytes)).map_err(err)?;
        let mut out = ZipWriter::new(Cursor::new(Vec::new()));
        for (i, (entry, _)) in self.entries.iter().enumerate() {
            let file = source.by_index_raw(i).map_err(err)?;
            if entry == name {
                let options = file.options();
                drop(file);
                out.start_file(name, options).map_err(err)?;
                out.write_all(data).map_err(|e| format!("ZIP: {e}"))?;
            } else {
                out.raw_copy_file(file).map_err(err)?;
            }
        }
        Ok(out.finish().map_err(err)?.into_inner())
    }
}

fn unsafe_name(name: &str) -> bool {
    name.starts_with('/')
        || name.contains(['\\', ':', '\0'])
        || name.split('/').any(|c| c == ".." || c == ".")
}
