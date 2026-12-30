//! The signed list of packs. The signature covers its exact bytes, and it
//! names the size and digest of each pack.

use std::collections::HashSet;
use std::fmt;

use minisign_verify::{PublicKey, Signature};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::Error;

const SCHEMA: u32 = 1;
/// The only kind so far: one word per line.
const WORDS: &str = "words";
const FORMAT: u32 = 1;

pub(crate) const MAX_CATALOG: usize = 1024 * 1024;
pub(crate) const MAX_SIGNATURE: usize = 64 * 1024;
const MAX_PACK: u64 = 32 * 1024 * 1024;
const MAX_WORDS: usize = 1_000_000;
const MAX_WORD: usize = 128;

/// Three numbers, as in `0.3.0`.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Deserialize, Serialize)]
#[serde(try_from = "String", into = "String")]
pub struct Version([u32; 3]);

impl TryFrom<String> for Version {
    type Error = &'static str;

    fn try_from(text: String) -> Result<Self, Self::Error> {
        let parts: Result<Vec<u32>, _> = text.split('.').map(str::parse).collect();
        parts
            .ok()
            .and_then(|parts| parts.try_into().ok())
            .map(Self)
            .ok_or("not a version")
    }
}

impl From<Version> for String {
    fn from(version: Version) -> Self {
        version.to_string()
    }
}

impl fmt::Display for Version {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let [major, minor, patch] = self.0;
        write!(f, "{major}.{minor}.{patch}")
    }
}

/// The newest release of Nativefy itself. The user installs it by hand.
#[derive(Clone, Debug, PartialEq, Eq, Deserialize)]
pub struct App {
    pub version: Version,
    pub notes: String,
}

#[derive(Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
pub struct Entry {
    /// Lower case letters, digits and hyphens. It names a folder.
    pub id: String,
    pub version: u32,
    pub title: String,
    pub purpose: String,
    pub source: String,
    pub license: String,
    /// The notice that the license asks for.
    pub attribution: String,
    pub kind: String,
    pub format: u32,
    pub min_app: Version,
    /// The name of the file next to the catalog.
    pub file: String,
    pub size: u64,
    pub sha256: String,
}

#[derive(Clone, Debug, PartialEq, Eq, Deserialize)]
pub struct Catalog {
    /// Grows with each catalog, so an old one cannot come back.
    pub serial: u64,
    pub published: String,
    pub app: Option<App>,
    #[serde(default)]
    pub packs: Vec<Entry>,
}

#[derive(Deserialize)]
struct Schema {
    schema: u32,
}

impl Catalog {
    /// Reads nothing before one of `keys` confirms the bytes.
    pub fn verify(bytes: &[u8], signature: &str, keys: &[PublicKey]) -> Result<Self, Error> {
        if bytes.len() > MAX_CATALOG || signature.len() > MAX_SIGNATURE {
            return Err(Error::Untrusted);
        }
        let signature = Signature::decode(signature).map_err(|_| Error::Untrusted)?;
        if !keys
            .iter()
            .any(|key| key.verify(bytes, &signature, false).is_ok())
        {
            return Err(Error::Untrusted);
        }
        let text = std::str::from_utf8(bytes).map_err(|_| Error::BadCatalog)?;
        let Schema { schema } = toml::from_str(text).map_err(|_| Error::BadCatalog)?;
        if schema > SCHEMA {
            return Err(Error::NewerCatalog);
        }
        let catalog: Self = toml::from_str(text).map_err(|_| Error::BadCatalog)?;
        let mut ids = HashSet::new();
        let sound = catalog
            .packs
            .iter()
            .all(|pack| pack.sound() && ids.insert(&pack.id));
        if sound {
            Ok(catalog)
        } else {
            Err(Error::BadCatalog)
        }
    }
}

fn plain(name: &str, extra: &[u8]) -> bool {
    (1..=64).contains(&name.len())
        && name.as_bytes()[0].is_ascii_alphanumeric()
        && name
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || extra.contains(&b))
}

impl Entry {
    /// Safe as names of files.
    pub(crate) fn sound(&self) -> bool {
        plain(&self.id, b"-")
            && plain(&self.file, b"-.")
            && self.version > 0
            && self.size <= MAX_PACK
    }

    pub fn compatible(&self, app: Version) -> bool {
        self.kind == WORDS && self.format == FORMAT && self.min_app <= app
    }

    /// The words, once the bytes are those that were signed for.
    pub(crate) fn words(&self, bytes: Vec<u8>) -> Result<String, Error> {
        if bytes.len() as u64 != self.size {
            return Err(Error::WrongSize);
        }
        if format!("{:x}", Sha256::digest(&bytes)) != self.sha256 {
            return Err(Error::WrongDigest);
        }
        let text = String::from_utf8(bytes).map_err(|_| Error::BadPack)?;
        let mut last = "";
        let mut count = 0;
        for word in text.lines() {
            // In order and without repeats, so equal words give equal files.
            let good = word > last
                && word.len() <= MAX_WORD
                && !word.contains(|c: char| c.is_whitespace() || c.is_control());
            count += 1;
            if !good || count > MAX_WORDS {
                return Err(Error::BadPack);
            }
            last = word;
        }
        if count == 0 {
            return Err(Error::BadPack);
        }
        Ok(text)
    }
}
