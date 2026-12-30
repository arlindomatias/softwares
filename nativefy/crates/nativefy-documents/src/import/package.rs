//! Bounded reading of single parts of a ZIP package. Nothing is unpacked to
//! disk, and pictures are never read.

use std::io::{Read, Seek, SeekFrom};

use roxmltree::{Document, Node, ParsingOptions};
use zip::ZipArchive;

use super::ImportError;

const MAX_PACKAGE: u64 = 512 * 1024 * 1024;
const MAX_ENTRIES: usize = 10_000;
const MAX_PART: u64 = 64 * 1024 * 1024;
const MAX_NODES: u32 = 3_000_000;
const MAX_DEPTH: usize = 200;

/// The start of an OLE file: an encrypted package or a format before 2007.
const OLE: [u8; 8] = [0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1];

pub struct Package<R>(ZipArchive<R>);

impl<R: Read + Seek> Package<R> {
    pub fn open(mut file: R) -> Result<Self, ImportError> {
        if file.seek(SeekFrom::End(0))? > MAX_PACKAGE {
            return Err(ImportError::TooLarge);
        }
        file.seek(SeekFrom::Start(0))?;
        let mut start = Vec::new();
        file.by_ref()
            .take(OLE.len() as u64)
            .read_to_end(&mut start)?;
        if start == OLE {
            return Err(ImportError::Encrypted);
        }
        file.seek(SeekFrom::Start(0))?;
        let zip = ZipArchive::new(file).map_err(|_| ImportError::Damaged)?;
        // Two parts of one name can show different texts to two programs.
        if zip.has_duplicate_names() {
            return Err(ImportError::Damaged);
        }
        if zip.len() > MAX_ENTRIES {
            return Err(ImportError::TooLarge);
        }
        Ok(Self(zip))
    }

    /// A change would break its signature.
    pub fn is_signed(&self) -> bool {
        self.0
            .file_names()
            .any(|name| name.is_ok_and(|name| name.starts_with("_xmlsignatures/")))
    }

    /// `None` if there is no such part.
    pub fn part(&mut self, name: &str) -> Result<Option<String>, ImportError> {
        let file = match self.0.by_name(name) {
            Ok(file) => file,
            Err(zip::result::ZipError::FileNotFound) => return Ok(None),
            Err(_) => return Err(ImportError::Damaged),
        };
        // The declared size is not trusted.
        let mut bytes = Vec::new();
        file.take(MAX_PART + 1)
            .read_to_end(&mut bytes)
            .map_err(|_| ImportError::Damaged)?;
        if bytes.len() as u64 > MAX_PART {
            return Err(ImportError::TooLarge);
        }
        let text = String::from_utf8(bytes).map_err(|_| ImportError::Damaged)?;
        Ok(Some(match text.strip_prefix('\u{FEFF}') {
            Some(rest) => rest.to_owned(),
            None => text,
        }))
    }
}

/// DTDs are refused, so no entity is ever expanded or fetched. The nesting is
/// bounded, so the readers may recurse.
pub fn parse(source: &str) -> Result<Document<'_>, ImportError> {
    let options = ParsingOptions {
        allow_dtd: false,
        nodes_limit: MAX_NODES,
        ..Default::default()
    };
    let document = Document::parse_with_options(source, options).map_err(|error| match error {
        roxmltree::Error::NodesLimitReached => ImportError::TooLarge,
        _ => ImportError::Damaged,
    })?;
    // Nodes come in document order.
    let mut open = Vec::new();
    for node in document.descendants() {
        while open.last().copied() != node.parent().map(|parent| parent.id()) {
            open.pop();
        }
        open.push(node.id());
        if open.len() > MAX_DEPTH {
            return Err(ImportError::TooLarge);
        }
    }
    Ok(document)
}

/// The value of an attribute, whatever its namespace.
pub fn attribute<'a>(node: Node<'a, '_>, name: &str) -> Option<&'a str> {
    node.attributes()
        .find(|attribute| attribute.name() == name)
        .map(|attribute| attribute.value())
}
