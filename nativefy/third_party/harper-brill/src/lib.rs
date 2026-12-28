//! Stand-in for harper-brill 3.2.0 without its trained models.
//!
//! Modified for Nativefy from harper-brill and harper-pos-utils 3.2.0,
//! Copyright 2024 Automattic Inc., Apache-2.0. See LICENSE.
//! It holds only what harper-core 3.2.0 uses. No word gets a tag and no noun
//! phrase is found, so harper-core falls back to its dictionary.

mod upos;

pub use upos::UPOS;

pub trait Tagger {
    fn tag_sentence(&self, sentence: &[String]) -> Vec<Option<UPOS>>;
}

pub trait Chunker {
    fn chunk_sentence(&self, sentence: &[String], tags: &[Option<UPOS>]) -> Vec<bool>;
}

pub struct NoModel;

impl Tagger for NoModel {
    fn tag_sentence(&self, sentence: &[String]) -> Vec<Option<UPOS>> {
        vec![None; sentence.len()]
    }
}

impl Chunker for NoModel {
    fn chunk_sentence(&self, sentence: &[String], _tags: &[Option<UPOS>]) -> Vec<bool> {
        vec![false; sentence.len()]
    }
}

pub fn brill_tagger() -> NoModel {
    NoModel
}

pub fn burn_chunker() -> NoModel {
    NoModel
}
