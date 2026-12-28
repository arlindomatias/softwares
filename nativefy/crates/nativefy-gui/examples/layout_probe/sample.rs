//! Synthetic text and findings for the prototype.
use std::ops::Range;

pub const SOURCE: &str = concat!(
    "The results indicates a change in the measured response, and this long paragraph ",
    "keeps running so that it wraps several times in a narrow window before the data was ",
    "shows to be consistent across every repeated measurement of the cohort.\r\n",
    "Family 👨‍👩‍👧‍👦 and flag 🇧🇷 come before teh typo, then a cafe\u{301} naive\u{308}ty check.\n",
    "\r",
    "A classic Mac line has an error here.\r",
    "The final line uses 👩🏽‍🔬 an researcher and has no line ending",
);

const NEEDLES: [&str; 8] = [
    "indicates",
    // Long enough to wrap at narrow widths.
    "data was shows to be consistent",
    "👨‍👩‍👧‍👦",
    "teh",
    "cafe\u{301}",
    "naive\u{308}ty",
    "an error",
    "an researcher",
];

/// Half-open UTF-8 byte ranges into [`SOURCE`], in text order.
pub fn findings() -> Vec<Range<usize>> {
    NEEDLES
        .iter()
        .map(|needle| {
            let start = SOURCE.find(needle).expect("needle in sample");
            start..start + needle.len()
        })
        .collect()
}
