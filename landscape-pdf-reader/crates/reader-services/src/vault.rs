//! The DeepL key in the password store of the system.

use keyring::Error;
use reader_core::services::ApiKey;

/// Calls may block while the system asks the user to unlock the store.
pub trait Vault: Send + Sync {
    fn load(&self) -> Result<Option<ApiKey>, String>;
    fn save(&self, key: &ApiKey) -> Result<(), String>;
    fn remove(&self) -> Result<(), String>;
}

pub struct SystemVault;

fn entry() -> Result<keyring::Entry, String> {
    keyring::Entry::new("landscape-pdf-reader", "deepl").map_err(reason)
}

fn reason(error: Error) -> String {
    match error {
        Error::NoStorageAccess(_) => "The system password store is locked.",
        _ => "The system password store is not available.",
    }
    .into()
}

impl Vault for SystemVault {
    fn load(&self) -> Result<Option<ApiKey>, String> {
        match entry()?.get_password() {
            Ok(key) => Ok(Some(ApiKey(key))),
            Err(Error::NoEntry) => Ok(None),
            Err(error) => Err(reason(error)),
        }
    }

    fn save(&self, key: &ApiKey) -> Result<(), String> {
        entry()?.set_password(&key.0).map_err(reason)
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
        let key = ApiKey("test-key".into());
        assert_eq!(SystemVault.load(), Ok(None));
        SystemVault.save(&key).unwrap();
        assert_eq!(SystemVault.load(), Ok(Some(key)));
        SystemVault.remove().unwrap();
        assert_eq!(SystemVault.load(), Ok(None));
        SystemVault.remove().unwrap();
    }
}
