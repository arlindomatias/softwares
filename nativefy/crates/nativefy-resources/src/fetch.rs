//! Downloads for one user action at a time. Each needs a permit, so Strict
//! Offline Mode refuses it before DNS and stops it between two reads.

use std::io::Read;
use std::time::Duration;

use minisign_verify::PublicKey;
use nativefy_core::Permit;
use ureq::Agent;

use crate::catalog::{MAX_CATALOG, MAX_SIGNATURE};
use crate::{Catalog, Entry, Error};

/// The files of one GitHub release.
pub const OFFICIAL: &str =
    "https://github.com/arlindomatias/softwares/releases/download/nativefy-packs";
const CATALOG: &str = "catalog.toml";
const SIGNATURE: &str = "catalog.toml.minisig";

/// GitHub sends a download on to another host.
const REDIRECTS: u32 = 5;
const CONNECT: Duration = Duration::from_secs(10);
/// A silent server ends the transfer. This also bounds a cancelled one.
const SILENCE: Duration = Duration::from_secs(10);
const TOTAL: Duration = Duration::from_secs(600);

pub struct Source {
    base: String,
    agent: Agent,
}

impl Source {
    /// `base` is the address of the folder with the catalog.
    pub fn new(base: &str) -> Result<Self, Error> {
        if !base.starts_with("https://") {
            return Err(Error::BadSource);
        }
        Ok(Self::with(base, true))
    }

    /// For tests. It reaches this computer only.
    #[doc(hidden)]
    pub fn loopback(port: u16) -> Self {
        Self::with(&format!("http://127.0.0.1:{port}"), false)
    }

    fn with(base: &str, https_only: bool) -> Self {
        let config = Agent::config_builder()
            .https_only(https_only)
            .max_redirects(REDIRECTS)
            .user_agent("nativefy")
            .timeout_resolve(Some(CONNECT))
            .timeout_connect(Some(CONNECT))
            .timeout_recv_response(Some(SILENCE))
            .timeout_per_read(Some(SILENCE))
            .timeout_global(Some(TOTAL))
            .build();
        Self {
            base: base.trim_end_matches('/').to_owned(),
            agent: config.new_agent(),
        }
    }

    /// Blocks. The catalog still needs `Store::accept`.
    pub fn catalog(&self, permit: &Permit, keys: &[PublicKey]) -> Result<Catalog, Error> {
        let bytes = self.get(CATALOG, MAX_CATALOG as u64, permit)?;
        let signature = self.get(SIGNATURE, MAX_SIGNATURE as u64, permit)?;
        let signature = String::from_utf8(signature).map_err(|_| Error::Untrusted)?;
        Catalog::verify(&bytes, &signature, keys)
    }

    /// Blocks. The bytes are unchecked until `Store::install`.
    pub fn pack(&self, entry: &Entry, permit: &Permit) -> Result<Vec<u8>, Error> {
        self.get(&entry.file, entry.size, permit)
    }

    fn get(&self, name: &str, limit: u64, permit: &Permit) -> Result<Vec<u8>, Error> {
        if permit.cancelled() {
            return Err(Error::Cancelled);
        }
        let failed = |error| {
            // A cancelled transfer may also end in an error.
            if permit.cancelled() {
                return Error::Cancelled;
            }
            match error {
                ureq::Error::StatusCode(code) => Error::Server(code),
                _ => Error::NoConnection,
            }
        };
        let url = format!("{}/{name}", self.base);
        let mut response = self.agent.get(url).call().map_err(failed)?;
        let mut body = response.body_mut().as_reader();
        let mut bytes = Vec::new();
        let mut part = [0; 16 * 1024];
        loop {
            if permit.cancelled() {
                return Err(Error::Cancelled);
            }
            let count = body.read(&mut part).map_err(|error| failed(error.into()))?;
            if count == 0 {
                return Ok(bytes);
            }
            bytes.extend_from_slice(&part[..count]);
            if bytes.len() as u64 > limit {
                return Err(Error::WrongSize);
            }
        }
    }
}
