//! What the reader keeps between two runs. It holds no text of a document.

use std::path::PathBuf;

use serde::{Deserialize, Serialize};

use crate::Rotation;
use crate::layout::{Anchor, PageMode};
use crate::workspace::{NightMode, Tool, Zoom};

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Session {
    pub night: NightMode,
    /// The size of the Control Panel in logical pixels.
    pub panel: Option<[f32; 2]>,
    pub documents: Vec<SavedDocument>,
    pub viewers: Vec<SavedViewer>,
    /// The index of the target in `viewers`.
    pub target: usize,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct SavedDocument {
    pub path: PathBuf,
    pub subtabs: Vec<SavedSubtab>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct SavedSubtab {
    pub name: Option<String>,
    pub anchor: Anchor,
    pub zoom: Zoom,
    pub tool: Tool,
    pub mode: PageMode,
    pub rotation: Rotation,
    /// Larger means used later.
    pub used: u64,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct SavedViewer {
    /// The indexes of the document and of its subtab.
    pub subtab: Option<(usize, usize)>,
    pub size: Option<[f32; 2]>,
}
