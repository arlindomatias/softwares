//! Buffer, revision and edit contracts. See docs/ARCHITECTURE.md.

mod document;
mod finding;
mod offsets;

pub use document::{
    Change, Document, DocumentId, EditError, Generation, Proposal, Protection, Revision, Snapshot,
    Transaction,
};
pub use finding::{Category, Confidence, Finding};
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
