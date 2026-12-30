//! Markdown without its markup.

use pulldown_cmark::{Event, Tag, TagEnd};

use super::{LeftOut, Prose};
use crate::markdown::{normalized, parser};

pub fn read(text: &str, prose: &mut Prose) {
    // Inside code blocks, images and metadata.
    let mut closed = 0;
    for event in parser(&normalized(text)) {
        match event {
            Event::Start(tag) => match tag {
                Tag::CodeBlock(_) => {
                    prose.leave_out(LeftOut::Code);
                    closed += 1;
                }
                Tag::Image { .. } => {
                    prose.leave_out(LeftOut::Images);
                    closed += 1;
                }
                Tag::MetadataBlock(_) => closed += 1,
                Tag::Paragraph | Tag::Heading { .. } | Tag::Item | Tag::TableCell => {
                    prose.paragraph();
                }
                _ => {}
            },
            Event::End(tag) => match tag {
                TagEnd::CodeBlock | TagEnd::Image | TagEnd::MetadataBlock(_) => closed -= 1,
                TagEnd::Paragraph | TagEnd::Heading(_) | TagEnd::Item | TagEnd::TableCell => {
                    prose.paragraph();
                }
                _ => {}
            },
            _ if closed > 0 => {}
            Event::Text(text) | Event::Code(text) => prose.push(&text),
            Event::InlineMath(_) | Event::DisplayMath(_) => {
                prose.leave_out(LeftOut::Formulas);
                prose.push("[math]");
            }
            Event::SoftBreak | Event::HardBreak => prose.line(),
            _ => {}
        }
    }
}
