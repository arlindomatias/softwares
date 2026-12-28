//! Projection of `word/document.xml`. Anything not listed here is blocked.

use crate::package::Package;
use crate::xml::{self, is};
use crate::{Patch, Projection, Segment};
use roxmltree::Node;

pub const BODY: &str = "word/document.xml";
const W: &str = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
const M: &str = "http://schemas.openxmlformats.org/officeDocument/2006/math";

struct Walk<'a> {
    source: &'a str,
    segments: Vec<Segment>,
    group: usize,
    boundary: Option<&'static str>,
    style: &'a str,
    /// Open complex fields. They may span paragraphs.
    fields: usize,
    comments: usize,
}

impl<'a> Walk<'a> {
    fn barrier(&mut self, why: &'static str) {
        self.boundary = Some(why);
    }

    fn push(&mut self, src: std::ops::Range<usize>, text: &str, mut blocked: Option<&'static str>) {
        if self.boundary.is_some() || self.segments.is_empty() {
            self.group += 1;
        }
        let boundary = self.boundary.take().unwrap_or("crosses a segment boundary");
        if blocked.is_none() && xml::source_offsets(&self.source[src.clone()], text).is_none() {
            blocked = Some("source is not reversible");
        }
        self.segments.push(Segment {
            part: BODY.into(),
            src,
            text: text.into(),
            blocked,
            group: self.group,
            boundary,
        });
    }

    fn synthetic(&mut self, text: &str, why: &'static str) {
        self.barrier(why);
        self.push(0..0, text, Some(why));
        self.barrier(why);
    }

    /// Show the text of a structure that must stay untouched.
    fn opaque(&mut self, node: Node, why: &'static str) {
        self.barrier(why);
        for t in node.descendants().filter(|n| n.tag_name().name() == "t") {
            for text in t.children().filter(Node::is_text) {
                self.push(text.range(), text.text().unwrap_or(""), Some(why));
            }
        }
        self.barrier(why);
    }

    fn inline(&mut self, parent: Node<'a, 'a>, context: Option<&'static str>) {
        for node in parent.children().filter(Node::is_element) {
            if is(node, W, "r") {
                self.run(node, context);
            } else if is(node, W, "pPr") || is(node, W, "proofErr") {
            } else if is(node, W, "ins") {
                self.barrier("unresolved tracked insertion");
                self.inline(node, Some("unresolved tracked insertion"));
                self.barrier("unresolved tracked insertion");
            } else if is(node, W, "del") {
                self.barrier("unresolved tracked deletion");
            } else if is(node, W, "commentRangeStart") {
                self.comments += 1;
                self.barrier("commented text");
            } else if is(node, W, "commentRangeEnd") {
                self.comments = self.comments.saturating_sub(1);
                self.barrier("commented text");
            } else if is(node, W, "bookmarkStart") || is(node, W, "bookmarkEnd") {
                self.barrier("bookmark");
            } else if is(node, W, "hyperlink") {
                self.barrier("hyperlink");
                self.inline(node, Some("hyperlink"));
                self.barrier("hyperlink");
            } else if is(node, W, "fldSimple") {
                self.opaque(node, "field result");
            } else if is(node, M, "oMath") || is(node, M, "oMathPara") {
                self.opaque(node, "equation");
            } else {
                self.opaque(node, "unknown structure");
            }
        }
    }

    fn run(&mut self, run: Node<'a, 'a>, context: Option<&'static str>) {
        let properties = run.children().find(|n| is(*n, W, "rPr"));
        let style = properties.map_or("", |p| &self.source[p.range()]);
        if style != self.style {
            self.style = style;
            self.boundary.get_or_insert("different run styles");
        }
        let tracked = properties.is_some_and(|p| {
            p.descendants()
                .any(|n| ["rPrChange", "ins", "del"].contains(&n.tag_name().name()))
        });
        let context = context.or(tracked.then_some("tracked formatting change"));

        for node in run.children().filter(Node::is_element) {
            let blocked = context
                .or((self.fields > 0).then_some("field result"))
                .or((self.comments > 0).then_some("commented text"));
            if is(node, W, "rPr") {
            } else if is(node, W, "t") && !node.children().any(|n| n.is_element()) {
                for text in node.children().filter(Node::is_text) {
                    self.push(text.range(), text.text().unwrap_or(""), blocked);
                }
            } else if is(node, W, "fldChar") {
                match node.attribute((W, "fldCharType")) {
                    Some("begin") => self.fields += 1,
                    Some("end") => self.fields = self.fields.saturating_sub(1),
                    _ => {}
                }
                self.barrier("field");
            } else if is(node, W, "instrText") {
                self.barrier("field instruction");
            } else if is(node, W, "tab") {
                self.synthetic("\t", "tab or break");
            } else if is(node, W, "br") {
                self.synthetic("\n", "tab or break");
            } else if is(node, W, "commentReference") {
                self.barrier("comment anchor");
            } else {
                self.opaque(node, "unknown structure");
            }
        }
    }
}

pub fn project(package: &Package) -> Result<Projection, String> {
    let source = package.part(BODY)?;
    let doc = xml::parse(source)?;
    let body = doc
        .root_element()
        .children()
        .find(|n| is(*n, W, "body"))
        .ok_or("no document body")?;
    let mut walk = Walk {
        source,
        segments: Vec::new(),
        group: 0,
        boundary: None,
        style: "",
        fields: 0,
        comments: 0,
    };
    for node in body.children().filter(Node::is_element) {
        if is(node, W, "p") {
            walk.inline(node, None);
        } else if is(node, W, "sectPr") {
            continue;
        } else {
            // Tables, content controls and the rest are not verified yet.
            walk.opaque(node, "unknown structure");
        }
        walk.synthetic("\n", "synthetic paragraph separator");
    }
    Ok(Projection {
        segments: walk.segments,
        parts: [(BODY.to_owned(), source.to_owned())].into(),
    })
}

/// A new package with the patches applied. The input is not changed.
pub fn apply(
    package: &Package,
    projection: &Projection,
    patches: &[Patch],
) -> Result<Vec<u8>, String> {
    let edited = crate::splice(&projection.parts[BODY], BODY, patches, xml::escape);
    if unprotected_spaces(&edited)? > unprotected_spaces(&projection.parts[BODY])? {
        return Err("replacement needs xml:space".into());
    }
    package.with_part(BODY, edited.as_bytes())
}

/// Word drops outer spaces of a `w:t` without `xml:space="preserve"`.
fn unprotected_spaces(source: &str) -> Result<usize, String> {
    let space = ("http://www.w3.org/XML/1998/namespace", "space");
    Ok(xml::parse(source)?
        .descendants()
        .filter(|n| {
            is(*n, W, "t")
                && n.attribute(space) != Some("preserve")
                && n.text().is_some_and(|t| t.trim() != t)
        })
        .count())
}
