//! Optional language packs: a signed catalog and the packs installed from it.
//! No GUI, no language analysis. See docs/RESOURCES.md.

mod catalog;
mod fetch;
mod store;

use std::fmt;
use std::io;

pub use catalog::{App, Catalog, Entry, Version};
pub use fetch::{OFFICIAL, Source};
pub use minisign_verify::PublicKey;
pub use store::{Installed, Store};

/// Fixed messages. No path and no content of a file enters them.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    /// No bundled key made this signature, or the bytes were changed.
    Untrusted,
    /// Signed, but against the format.
    BadCatalog,
    /// Written for a later Nativefy.
    NewerCatalog,
    /// An older catalog than one accepted before.
    OldCatalog,
    /// This Nativefy cannot use the pack.
    Incompatible,
    /// Not the size that the catalog names. Usually an interrupted download.
    WrongSize,
    WrongDigest,
    BadPack,
    /// The installed version is newer.
    Older,
    NotInstalled,
    NoPrevious,
    /// The list of installed packs is damaged. It was not changed.
    StateDamaged,
    /// A later Nativefy wrote the list of installed packs.
    StateNewer,
    Io(io::ErrorKind),
    /// Strict Offline Mode was turned on meanwhile.
    Cancelled,
    /// The source is not an `https` address.
    BadSource,
    /// No connection, or it broke.
    NoConnection,
    /// The server refused, with its status code.
    Server(u16),
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::Untrusted => "The signature is not from Nativefy. Nothing was changed.",
            Self::BadCatalog => "The catalog cannot be read. Nothing was changed.",
            Self::NewerCatalog => "The catalog needs a newer Nativefy.",
            Self::OldCatalog => "The catalog is older than the last one. It was refused.",
            Self::Incompatible => "This pack needs another version of Nativefy.",
            Self::WrongSize => "The pack is incomplete. Nothing was changed. Try again.",
            Self::WrongDigest => "The pack does not match the catalog. Nothing was changed.",
            Self::BadPack => "The pack cannot be read. Nothing was changed.",
            Self::Older => "A newer version of this pack is installed.",
            Self::NotInstalled => "This pack is not installed.",
            Self::NoPrevious => "No earlier version of this pack is kept.",
            Self::StateDamaged => {
                "The list of installed packs is damaged and was not changed. \
                 Move the packs folder in the Nativefy data folder away, then restart."
            }
            Self::StateNewer => "A newer Nativefy manages these packs. Update Nativefy.",
            Self::Cancelled => "Stopped. Nothing was changed.",
            Self::BadSource => "The catalog source must be an https address.",
            Self::NoConnection => "The server cannot be reached. Nothing was changed.",
            Self::Server(404) => "The server has no such file. Nothing was changed.",
            Self::Server(code) => {
                return write!(
                    f,
                    "The server answered with error {code}. Nothing was changed."
                );
            }
            Self::Io(kind) => return write!(f, "The packs folder cannot be used: {kind}."),
        })
    }
}

impl std::error::Error for Error {}

impl From<io::Error> for Error {
    fn from(error: io::Error) -> Self {
        Self::Io(error.kind())
    }
}
