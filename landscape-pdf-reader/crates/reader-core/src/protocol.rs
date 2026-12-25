//! Messages between the desktop process and the PDF worker process.
//!
//! The desktop starts the worker as a child process. Messages travel over the
//! worker's stdin and stdout. Each frame is a little-endian u32 length followed
//! by a postcard payload. Worker logs go to stderr.

use std::fmt;
use std::io::{self, Read, Write};
use std::path::PathBuf;

use serde::{Deserialize, Serialize, de::DeserializeOwned};

use crate::{Colors, Destination, DocumentId, PageRect, PageSize, RequestId, Revision, Rotation};

pub const MAX_FRAME: usize = 64 * 1024 * 1024;

/// A pixel rectangle of a page rendered at `scale` pixels per point.
/// The origin is the top left corner of the page after `rotation`.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct TileKey {
    pub document: DocumentId,
    pub revision: Revision,
    pub page: u32,
    pub rotation: Rotation,
    pub colors: Colors,
    /// Physical pixels per point, times 1000. An integer keeps the key hashable.
    pub scale_milli: u32,
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
}

impl TileKey {
    pub fn scale(&self) -> f64 {
        f64::from(self.scale_milli) / 1000.0
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum ToWorker {
    /// Open read-only.
    Open {
        document: DocumentId,
        revision: Revision,
        path: PathBuf,
        password: Option<Password>,
    },
    Close {
        document: DocumentId,
    },
    /// Renders run in the order received, before any waiting background work.
    /// `Outline`, `Links`, `Text` and `Search` are background work. A search yields to
    /// renders after every page.
    Render {
        request: RequestId,
        tile: TileKey,
    },
    /// Drop a queued render. The worker still answers with `Dropped`,
    /// or with `Rendered` if the work had already finished.
    Cancel {
        request: RequestId,
    },
    /// Answered with `Outline`.
    Outline {
        document: DocumentId,
        revision: Revision,
    },
    /// Answered with `Properties`.
    Properties {
        document: DocumentId,
        revision: Revision,
    },
    /// Answered with `Links`.
    Links {
        document: DocumentId,
        revision: Revision,
        page: u32,
    },
    /// Answered with `Text`.
    Text {
        document: DocumentId,
        revision: Revision,
        page: u32,
    },
    /// Find `query` in every page, starting at `first_page` and wrapping around.
    /// Case is ignored. Answered with `Found` for each page that has matches,
    /// then with `SearchDone`. A new search replaces the running one, which
    /// then gets no `SearchDone`.
    Search {
        request: RequestId,
        document: DocumentId,
        revision: Revision,
        query: String,
        first_page: u32,
    },
    /// Stop the running search if it has this ID. There is no answer.
    StopSearch {
        request: RequestId,
    },
}

/// The password of a PDF. It is kept only in memory, and debug output never shows it.
#[derive(Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Password(pub String);

impl fmt::Debug for Password {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("Password(hidden)")
    }
}

/// Names the file that the worker opened. Later its path can hold another one.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct FileId {
    pub device: u64,
    pub inode: u64,
    pub size: u64,
    /// Nanoseconds since 1970.
    pub mtime: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum FromWorker {
    /// The next work is for this document. Sent when it differs from the last one.
    /// If the worker then crashes, this document is the likely cause.
    Working {
        document: DocumentId,
    },
    Opened {
        document: DocumentId,
        revision: Revision,
        file: FileId,
        pages: Vec<PageSize>,
    },
    OpenFailed {
        document: DocumentId,
        revision: Revision,
        error: OpenError,
    },
    /// `rgba` holds `width * height * 4` opaque bytes, rows top to bottom.
    Rendered {
        request: RequestId,
        tile: TileKey,
        rgba: Vec<u8>,
    },
    RenderFailed {
        request: RequestId,
        tile: TileKey,
        message: String,
    },
    Dropped {
        request: RequestId,
    },
    /// Both lists are empty for a document without them or a stale revision.
    Outline {
        document: DocumentId,
        revision: Revision,
        items: Vec<OutlineItem>,
        /// One printed label per page, or empty if the PDF defines none.
        labels: Vec<String>,
    },
    /// Empty for a stale revision.
    Properties {
        document: DocumentId,
        revision: Revision,
        properties: Properties,
    },
    Links {
        document: DocumentId,
        revision: Revision,
        page: u32,
        links: Vec<Link>,
    },
    /// Empty for a page without text, such as a scan, or a stale revision.
    Text {
        document: DocumentId,
        revision: Revision,
        page: u32,
        glyphs: Vec<Glyph>,
    },
    Found {
        request: RequestId,
        page: u32,
        matches: Vec<Match>,
    },
    SearchDone {
        request: RequestId,
        /// Pages without a usable text layer, such as scans.
        pages_without_text: u32,
        /// The search stopped early because it found `MAX_MATCHES`.
        limited: bool,
    },
}

/// The most matches one search reports.
pub const MAX_MATCHES: usize = 5000;

/// One line of the chapter tree, in reading order.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct OutlineItem {
    pub title: String,
    /// Zero for the top level.
    pub depth: u32,
    pub destination: Option<Destination>,
}

/// What a PDF says about itself, and the file it was opened from. A text is empty
/// when the PDF does not have it.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct Properties {
    pub title: String,
    pub author: String,
    pub subject: String,
    pub keywords: String,
    pub creator: String,
    pub producer: String,
    /// The dates as the PDF writes them.
    pub created: String,
    pub modified: String,
    pub version: String,
    /// In bytes.
    pub file_size: u64,
    /// Seconds since 1970. Not every file system knows both.
    pub file_created: Option<i64>,
    pub file_modified: Option<i64>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum LinkTarget {
    /// A place in the same document.
    Page(Destination),
    /// An address that `web_address` accepted.
    Web(String),
}

const MAX_ADDRESS: usize = 2000;

/// The address if a browser may open it. The PDF can hold anything here, so other
/// schemes and characters that a program could misread are refused.
pub fn web_address(text: &str) -> Option<&str> {
    let text = text.trim();
    let (scheme, rest) = text.split_once("://")?;
    let web = ["http", "https"]
        .iter()
        .any(|s| scheme.eq_ignore_ascii_case(s));
    let bad = |c: char| c.is_control() || c.is_whitespace() || "\"'<>`\\".contains(c);
    let good = web && !rest.is_empty() && text.len() <= MAX_ADDRESS && !text.contains(bad);
    good.then_some(text)
}

/// A link to a page or to the web. Other links are not reported.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Link {
    pub rect: PageRect,
    pub target: LinkTarget,
    /// The text under the link on one line. It can be empty.
    pub text: String,
}

/// Stands for a hyphen that splits a word between two lines.
pub const SOFT_HYPHEN: char = '\u{ad}';

/// One character of a page, in reading order.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct Glyph {
    /// White space is one `' '`.
    pub char: char,
    pub line: u32,
    /// `None` for a character that is not displayed.
    pub rect: Option<PageRect>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Match {
    /// One rectangle per line the match covers.
    pub rects: Vec<PageRect>,
    /// Text around the match on one line.
    pub before: String,
    pub text: String,
    pub after: String,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum OpenError {
    PasswordRequired,
    WrongPassword,
    /// The desktop sets this. The document stopped the worker again and again.
    Crashed,
    Unreadable(String),
    Malformed(String),
}

impl OpenError {
    pub fn needs_password(&self) -> bool {
        matches!(self, Self::PasswordRequired | Self::WrongPassword)
    }
}

pub fn write_message<T: Serialize>(out: &mut impl Write, message: &T) -> io::Result<()> {
    let payload = postcard::to_stdvec(message).map_err(io::Error::other)?;
    if payload.len() > MAX_FRAME {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "frame too large",
        ));
    }
    out.write_all(&(payload.len() as u32).to_le_bytes())?;
    out.write_all(&payload)?;
    out.flush()
}

/// Returns `None` when the other side closed the pipe between frames.
pub fn read_message<T: DeserializeOwned>(input: &mut impl Read) -> io::Result<Option<T>> {
    let mut length = [0u8; 4];
    loop {
        match input.read(&mut length[..1]) {
            Ok(0) => return Ok(None),
            Ok(_) => break,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => {}
            Err(e) => return Err(e),
        }
    }
    input.read_exact(&mut length[1..])?;
    let length = u32::from_le_bytes(length) as usize;
    if length > MAX_FRAME {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "frame too large",
        ));
    }
    let mut payload = vec![0; length];
    input.read_exact(&mut payload)?;
    postcard::from_bytes(&payload)
        .map(Some)
        .map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tile() -> TileKey {
        TileKey {
            document: DocumentId(1),
            revision: Revision(2),
            page: 3,
            rotation: Rotation::default(),
            colors: Colors::Original,
            scale_milli: 1500,
            x: 0,
            y: 512,
            width: 2,
            height: 1,
        }
    }

    #[test]
    fn messages_round_trip_in_order() {
        let first = FromWorker::Rendered {
            request: RequestId(9),
            tile: tile(),
            rgba: vec![255; 8],
        };
        let second = FromWorker::Dropped {
            request: RequestId(10),
        };
        let mut pipe = Vec::new();
        write_message(&mut pipe, &first).unwrap();
        write_message(&mut pipe, &second).unwrap();
        let mut input = pipe.as_slice();
        assert_eq!(read_message(&mut input).unwrap(), Some(first));
        assert_eq!(read_message(&mut input).unwrap(), Some(second));
        assert_eq!(read_message::<FromWorker>(&mut input).unwrap(), None);
    }

    #[test]
    fn truncated_and_oversized_frames_are_errors() {
        let mut pipe = Vec::new();
        write_message(
            &mut pipe,
            &ToWorker::Close {
                document: DocumentId(1),
            },
        )
        .unwrap();
        pipe.pop();
        assert!(read_message::<ToWorker>(&mut pipe.as_slice()).is_err());
        assert!(read_message::<ToWorker>(&mut [1u8, 0].as_slice()).is_err());
        assert!(read_message::<ToWorker>(&mut [255u8; 8].as_slice()).is_err());
    }

    #[test]
    fn only_addresses_of_the_web_are_accepted() {
        for good in ["https://example.com/a?b=1&c=%20#d", "HTTP://example.com"] {
            assert_eq!(web_address(&format!(" {good}\n")), Some(good));
        }
        for bad in [
            "",
            "https://",
            "example.com",
            "file:///etc/passwd",
            "javascript://%0aalert(1)",
            "mailto:a@example.com",
            "-https://example.com",
            "https://example.com/a b",
            "https://example.com/\"&calc",
            "https://example.com/\u{7}",
        ] {
            assert_eq!(web_address(bad), None, "{bad}");
        }
        assert_eq!(web_address(&format!("https://{}", "a".repeat(3000))), None);
    }
}
