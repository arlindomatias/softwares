//! The API keys in the password store of the system.

use keyring::Error;
use reader_core::services::ApiKey;

/// Calls may block while the system asks the user to unlock the store.
pub trait Vault: Send + Sync {
    fn load(&self, account: &str) -> Result<Option<ApiKey>, String>;
    fn save(&self, account: &str, key: &ApiKey) -> Result<(), String>;
    fn remove(&self, account: &str) -> Result<(), String>;
}

pub struct SystemVault;

fn entry(account: &str) -> Result<keyring::Entry, String> {
    keyring::Entry::new("landscape-pdf-reader", account).map_err(reason)
}

fn reason(error: Error) -> String {
    match error {
        Error::NoStorageAccess(_) => "The system password store is locked.",
        _ => "The system password store is not available.",
    }
    .into()
}

impl Vault for SystemVault {
    fn load(&self, account: &str) -> Result<Option<ApiKey>, String> {
        match entry(account)?.get_password() {
            Ok(key) => Ok(Some(ApiKey(key))),
            Err(Error::NoEntry) => Ok(None),
            Err(error) => Err(reason(error)),
        }
    }

    fn save(&self, account: &str, key: &ApiKey) -> Result<(), String> {
        entry(account)?.set_password(&key.0).map_err(reason)
    }

    fn remove(&self, account: &str) -> Result<(), String> {
        match entry(account)?.delete_credential() {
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
        assert_eq!(SystemVault.load("test"), Ok(None));
        SystemVault.save("test", &key).unwrap();
        assert_eq!(SystemVault.load("test"), Ok(Some(key)));
        assert_eq!(SystemVault.load("other"), Ok(None));
        SystemVault.remove("test").unwrap();
        assert_eq!(SystemVault.load("test"), Ok(None));
        SystemVault.remove("test").unwrap();
    }
}
