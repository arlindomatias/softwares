//! The Azure key in the password store of the system.

use keyring::Error;
use reader_core::services::ApiKey;

#[derive(Clone, Debug, PartialEq)]
pub struct Credentials {
    pub key: ApiKey,
    pub region: String,
}

/// Calls may block while the system asks the user to unlock the store.
pub trait Vault: Send + Sync {
    fn load(&self) -> Result<Option<Credentials>, String>;
    fn save(&self, credentials: &Credentials) -> Result<(), String>;
    fn remove(&self) -> Result<(), String>;
}

pub struct SystemVault;

fn entry() -> Result<keyring::Entry, String> {
    keyring::Entry::new("landscape-pdf-reader", "azure-translator").map_err(reason)
}

fn reason(error: Error) -> String {
    match error {
        Error::NoStorageAccess(_) => "The system password store is locked.",
        _ => "The system password store is not available.",
    }
    .into()
}

impl Vault for SystemVault {
    fn load(&self) -> Result<Option<Credentials>, String> {
        match entry()?.get_password() {
            // The region comes first. It cannot hold a line break.
            Ok(secret) => Ok(secret.split_once('\n').map(|(region, key)| Credentials {
                key: ApiKey(key.into()),
                region: region.into(),
            })),
            Err(Error::NoEntry) => Ok(None),
            Err(error) => Err(reason(error)),
        }
    }

    fn save(&self, credentials: &Credentials) -> Result<(), String> {
        let secret = format!("{}\n{}", credentials.region, credentials.key.0);
        entry()?.set_password(&secret).map_err(reason)
    }

    fn remove(&self) -> Result<(), String> {
        match entry()?.delete_credential() {
            Ok(()) | Err(Error::NoEntry) => Ok(()),
            Err(error) => Err(reason(error)),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// `scripts/test-vault.sh` runs it with a password store of its own.
    #[test]
    #[ignore = "needs a private password store"]
    fn the_system_store_keeps_and_forgets_the_key() {
        assert!(std::env::var_os("READER_PRIVATE_VAULT").is_some());
        let credentials = Credentials {
            key: ApiKey("test-key".into()),
            region: "brazilsouth".into(),
        };
        assert_eq!(SystemVault.load(), Ok(None));
        SystemVault.save(&credentials).unwrap();
        assert_eq!(SystemVault.load(), Ok(Some(credentials)));
        SystemVault.remove().unwrap();
        assert_eq!(SystemVault.load(), Ok(None));
        SystemVault.remove().unwrap();
    }
}
