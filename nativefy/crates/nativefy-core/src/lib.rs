//! Buffer, revision and edit contracts and application policies.
//! See docs/ARCHITECTURE.md.

mod diagnostics;
mod document;
mod finding;
mod network;
mod offsets;

pub use diagnostics::{Code, Diagnostics, Version};
pub use document::{
    Change, Document, DocumentId, EditError, Generation, Proposal, Protection, Revision, Snapshot,
    Transaction,
};
pub use finding::{Category, Confidence, Finding};
pub use network::{NetworkPolicy, Permit, Purpose, Refused};
pub use offsets::OffsetIndex;

/// Names under which the application presents itself to the desktop.
pub struct AppIdentity {
    pub name: &'static str,
    pub id: &'static str,
}

pub const IDENTITY: AppIdentity = AppIdentity {
    name: "Nativefy",
    id: "nativefy",
};

#[cfg(test)]
mod tests {
    use super::IDENTITY;

    // Desktop files and Wayland app IDs match on this value.
    #[test]
    fn id_is_the_lowercase_name() {
        assert_eq!(IDENTITY.id, IDENTITY.name.to_ascii_lowercase());
    }
}
