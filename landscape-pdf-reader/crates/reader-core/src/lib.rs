//! Reading state and worker contracts. No GUI, PDFium or OS-specific code.

pub mod layout;
pub mod protocol;
pub mod workspace;

use serde::{Deserialize, Serialize};

macro_rules! id {
    ($($name:ident),*) => {$(
        #[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord, Serialize, Deserialize)]
        pub struct $name(pub u64);
    )*};
}

id!(DocumentId, SubtabId, ViewerId, RequestId);

/// Changes each time a document's file is loaded again.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct Revision(pub u64);

/// Page size in PDF points, after the page's own rotation.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct PageSize {
    pub width: f32,
    pub height: f32,
}
