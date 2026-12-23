//! Messages between the desktop process and the PDF worker process.
//!
//! The desktop starts the worker as a child process. Messages travel over the
//! worker's stdin and stdout. Each frame is a little-endian u32 length followed
//! by a postcard payload. Worker logs go to stderr.

use std::io::{self, Read, Write};
use std::path::PathBuf;

use serde::{Deserialize, Serialize, de::DeserializeOwned};

use crate::{DocumentId, PageSize, RequestId, Revision};

pub const MAX_FRAME: usize = 64 * 1024 * 1024;

/// A pixel rectangle of a page rendered at `scale` pixels per point.
/// The origin is the top left corner of the page.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct TileKey {
    pub document: DocumentId,
    pub revision: Revision,
    pub page: u32,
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
    },
    Close {
        document: DocumentId,
    },
    /// Requests run in the order received.
    Render {
        request: RequestId,
        tile: TileKey,
    },
    /// Drop a queued request. The worker still answers with `Dropped`,
    /// or with `Rendered` if the work had already finished.
    Cancel {
        request: RequestId,
    },
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum FromWorker {
    Opened {
        document: DocumentId,
        revision: Revision,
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
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum OpenError {
    PasswordRequired,
    Unreadable(String),
    Malformed(String),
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
}
