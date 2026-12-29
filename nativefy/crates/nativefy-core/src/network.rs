//! The one gate for outbound access. Every online action asks it before DNS.
//! It opens no connection and cannot stop code that does not ask.

use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering::SeqCst};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Purpose {
    AiProvider,
    Catalog,
    PackageDownload,
    UpdateCheck,
}

/// Strict Offline Mode is on.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Refused(pub Purpose);

/// Clones share one state.
#[derive(Clone, Debug)]
pub struct NetworkPolicy {
    /// Counts the changes of mode. It is odd while strict.
    changes: Arc<AtomicU64>,
}

/// The default is strict.
impl Default for NetworkPolicy {
    fn default() -> Self {
        Self::new(true)
    }
}

impl NetworkPolicy {
    pub fn new(strict: bool) -> Self {
        Self {
            changes: Arc::new(AtomicU64::new(u64::from(strict))),
        }
    }

    pub fn strict(&self) -> bool {
        self.changes.load(SeqCst) % 2 == 1
    }

    pub fn set_strict(&self, strict: bool) {
        // An error means that the mode is already the wanted one.
        let _ = self.changes.try_update(SeqCst, SeqCst, |changes| {
            (changes % 2 != u64::from(strict)).then(|| changes + 1)
        });
    }

    pub fn permit(&self, purpose: Purpose) -> Result<Permit, Refused> {
        let granted = self.changes.load(SeqCst);
        if granted % 2 == 1 {
            return Err(Refused(purpose));
        }
        Ok(Permit {
            purpose,
            granted,
            policy: self.clone(),
        })
    }
}

/// Leave to use the network for one action. Its holder must ask `cancelled`
/// before DNS, before connecting and between transferred chunks.
#[derive(Debug)]
pub struct Permit {
    purpose: Purpose,
    granted: u64,
    policy: NetworkPolicy,
}

impl Permit {
    pub fn purpose(&self) -> Purpose {
        self.purpose
    }

    /// Once true it stays true.
    pub fn cancelled(&self) -> bool {
        self.policy.changes.load(SeqCst) != self.granted
    }
}

#[cfg(test)]
mod tests {
    use std::sync::mpsc;
    use std::thread;

    use super::*;

    const ALL: [Purpose; 4] = [
        Purpose::AiProvider,
        Purpose::Catalog,
        Purpose::PackageDownload,
        Purpose::UpdateCheck,
    ];

    #[test]
    fn strict_by_default_and_refuses_every_purpose() {
        let policy = NetworkPolicy::default();
        assert!(policy.strict());
        for purpose in ALL {
            assert_eq!(policy.permit(purpose).unwrap_err(), Refused(purpose));
        }
        policy.set_strict(false);
        for purpose in ALL {
            assert_eq!(policy.permit(purpose).unwrap().purpose(), purpose);
        }
    }

    #[test]
    fn strict_mode_cancels_permits_for_good() {
        let policy = NetworkPolicy::new(false);
        let permit = policy.permit(Purpose::Catalog).unwrap();
        policy.set_strict(false);
        assert!(!permit.cancelled());
        policy.clone().set_strict(true);
        assert!(permit.cancelled());
        policy.set_strict(true);
        policy.set_strict(false);
        assert!(permit.cancelled());
        assert!(!policy.permit(Purpose::Catalog).unwrap().cancelled());
    }

    #[test]
    fn a_permit_on_another_thread_is_cancelled() {
        let policy = NetworkPolicy::new(false);
        let permit = policy.permit(Purpose::PackageDownload).unwrap();
        let (held, holding) = mpsc::channel();
        let (blocked, block) = mpsc::channel();
        let worker = thread::spawn(move || {
            held.send(permit.cancelled()).unwrap();
            block.recv().unwrap();
            permit.cancelled()
        });
        assert!(!holding.recv().unwrap());
        policy.set_strict(true);
        blocked.send(()).unwrap();
        assert!(worker.join().unwrap());
    }
}
