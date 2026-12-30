//! Safe reading and writing of TXT and Markdown files, and the Markdown
//! source projection. See docs/DOCUMENT_HANDLING.md.
//!
//! Text is the file content without its byte order mark. Nothing else is
//! changed or substituted.

mod import;
mod markdown;
mod save;
mod word;

use std::error::Error;
use std::fmt;
use std::fs::{File, Metadata, OpenOptions};
use std::io::{self, Read};
use std::os::unix::fs::OpenOptionsExt;
use std::path::{Path, PathBuf};

use rustix::fs::OFlags;

pub use import::{Import, ImportError, LeftOut, Opened, Origin, import, is_package, open_word};
pub use markdown::{Projection, keeps_structure, project};
pub use save::{SaveError, SaveFailure, Saved, save_as, save_word_as};
pub use word::{Regions, Word};

/// Largest file that can be opened, overwritten or edited. The editor shapes
/// the whole text when it loads it, which limits the size.
pub const MAX_BYTES: usize = 1024 * 1024;

const BOM: &[u8] = b"\xEF\xBB\xBF";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    Text,
    Markdown,
}

impl Kind {
    /// By file extension. Anything unknown is plain text.
    pub fn of(path: &Path) -> Self {
        let extension = path.extension().and_then(|e| e.to_str()).unwrap_or("");
        match extension.to_ascii_lowercase().as_str() {
            "md" | "markdown" | "mdown" | "mkd" => Self::Markdown,
            _ => Self::Text,
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum LineEnding {
    #[default]
    Lf,
    CrLf,
    Cr,
}

impl LineEnding {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Lf => "\n",
            Self::CrLf => "\r\n",
            Self::Cr => "\r",
        }
    }

    /// The most frequent ending. A tie goes to the one seen first.
    /// Text without any gives LF.
    pub fn dominant(text: &str) -> Self {
        // Count and first position of each ending.
        let mut seen = [(Self::Lf, 0, 0), (Self::CrLf, 0, 0), (Self::Cr, 0, 0)];
        let bytes = text.as_bytes();
        let mut at = 0;
        while at < bytes.len() {
            let index = match bytes[at] {
                b'\n' => Some(0),
                b'\r' if bytes.get(at + 1) == Some(&b'\n') => Some(1),
                b'\r' => Some(2),
                _ => None,
            };
            if let Some(index) = index {
                if seen[index].1 == 0 {
                    seen[index].2 = at;
                }
                seen[index].1 += 1;
                if index == 1 {
                    at += 1;
                }
            }
            at += 1;
        }
        seen.into_iter()
            .filter(|&(_, count, _)| count > 0)
            .max_by_key(|&(_, count, first)| (count, std::cmp::Reverse(first)))
            .map_or(Self::Lf, |(ending, ..)| ending)
    }

    /// Every ending of `text` becomes this one.
    pub fn convert(self, text: &str) -> String {
        let lf = text.replace("\r\n", "\n").replace('\r', "\n");
        match self {
            Self::Lf => lf,
            _ => lf.replace('\n', self.as_str()),
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum OpenError {
    NotAFile,
    TooLarge,
    /// A UTF-16 or UTF-32 byte order mark.
    Utf16,
    Nul,
    /// A paragraph separator that the editor cannot hold.
    Separator(char),
    /// The offset of the first bad byte.
    NotUtf8(usize),
    Io(io::ErrorKind),
}

impl fmt::Display for OpenError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match *self {
            Self::NotAFile => f.write_str("This is not a regular file."),
            Self::TooLarge => write!(
                f,
                "The file is larger than {} MiB, the limit of Nativefy.",
                MAX_BYTES / (1024 * 1024)
            ),
            Self::Utf16 => f.write_str(
                "The file is UTF-16 or UTF-32. Nativefy reads UTF-8 only. \
                 Save it as UTF-8 in another program.",
            ),
            Self::Nul => f.write_str(
                "The file contains NUL bytes. It is binary or not UTF-8 text. \
                 Nativefy did not open it.",
            ),
            Self::Separator(c) => write!(
                f,
                "The file contains the separator U+{:04X}, which the editor cannot \
                 display safely. Replace it with a line break in another program. \
                 Nothing was changed.",
                u32::from(c)
            ),
            Self::NotUtf8(at) => write!(
                f,
                "The file is not valid UTF-8 (first bad byte at offset {at}). \
                 Save it as UTF-8 in another program. Nothing was changed."
            ),
            Self::Io(kind) => write!(f, "Cannot read the file: {kind}."),
        }
    }
}

impl Error for OpenError {}

impl From<io::Error> for OpenError {
    fn from(error: io::Error) -> Self {
        Self::Io(error.kind())
    }
}

/// Unicode paragraph separators other than CR and LF. The editor crashes on
/// a line that holds one next to right-to-left text, so none is accepted.
pub fn is_separator(c: char) -> bool {
    matches!(c, '\u{1C}'..='\u{1E}' | '\u{85}' | '\u{2029}')
}

/// The file behind a document, as last read or written.
#[derive(Clone, Debug)]
pub struct DocumentFile {
    /// Links are resolved.
    path: PathBuf,
    bom: bool,
    disk: Disk,
}

/// The fingerprint of a file: its identity and its bytes.
#[derive(Clone, Debug, PartialEq, Eq)]
struct Disk {
    /// Device and inode. `None` on FUSE, where rclone renumbers files that
    /// nobody touched.
    identity: Option<(u64, u64)>,
    bytes: std::sync::Arc<Vec<u8>>,
}

impl DocumentFile {
    /// The real file, after following links.
    pub fn path(&self) -> &Path {
        &self.path
    }

    pub fn has_bom(&self) -> bool {
        self.bom
    }

    pub fn kind(&self) -> Kind {
        Kind::of(&self.path)
    }
}

/// Reads a UTF-8 file. A link is followed once, here.
pub fn open(path: &Path) -> Result<(DocumentFile, String), OpenError> {
    let path = path.canonicalize()?;
    // Checked first, so that no device or pipe is ever opened.
    if !path.symlink_metadata()?.is_file() {
        return Err(OpenError::NotAFile);
    }
    let (mut file, metadata) = open_regular(&path)?;
    if !metadata.is_file() {
        return Err(OpenError::NotAFile);
    }
    let bytes = read_limited(&mut file, MAX_BYTES)?;
    if bytes.len() > MAX_BYTES {
        return Err(OpenError::TooLarge);
    }
    if bytes.starts_with(b"\xFF\xFE") || bytes.starts_with(b"\xFE\xFF") {
        return Err(OpenError::Utf16);
    }
    let bom = bytes.starts_with(BOM);
    let content = &bytes[if bom { BOM.len() } else { 0 }..];
    if content.contains(&0) {
        return Err(OpenError::Nul);
    }
    let text = std::str::from_utf8(content)
        .map_err(|e| OpenError::NotUtf8(e.valid_up_to() + bytes.len() - content.len()))?
        .to_owned();
    if let Some(c) = text.chars().find(|&c| is_separator(c)) {
        return Err(OpenError::Separator(c));
    }
    let disk = disk(&file, &metadata, bytes.into());
    Ok((DocumentFile { path, bom, disk }, text))
}

fn disk(file: &File, metadata: &Metadata, bytes: std::sync::Arc<Vec<u8>>) -> Disk {
    use std::os::unix::fs::MetadataExt;
    Disk {
        identity: (!is_fuse(file)).then(|| (metadata.dev(), metadata.ino())),
        bytes,
    }
}

fn is_fuse(file: &File) -> bool {
    const FUSE_SUPER_MAGIC: u32 = 0x6573_5546;
    rustix::fs::fstatfs(file).is_ok_and(|system| system.f_type as u32 == FUSE_SUPER_MAGIC)
}

/// Never follows a final link and never blocks on a pipe.
fn open_regular(path: &Path) -> io::Result<(File, Metadata)> {
    let file = OpenOptions::new()
        .read(true)
        .custom_flags((OFlags::NOFOLLOW | OFlags::NONBLOCK).bits() as i32)
        .open(path)?;
    let metadata = file.metadata()?;
    Ok((file, metadata))
}

/// Reads one byte past the limit at most.
fn read_limited(file: &mut File, limit: usize) -> io::Result<Vec<u8>> {
    let mut bytes = Vec::new();
    file.take(limit as u64 + 1).read_to_end(&mut bytes)?;
    Ok(bytes)
}
