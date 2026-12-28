//! Projection of `content.xml`. Anything not listed here is blocked.

use crate::package::Package;
use crate::xml::{self, is};
use crate::{Patch, Projection, Segment};
use roxmltree::Node;

pub const BODY: &str = "content.xml";
const OFFICE: &str = "urn:oasis:names:tc:opendocument:xmlns:office:1.0";
const TEXT: &str = "urn:oasis:names:tc:opendocument:xmlns:text:1.0";
const TABLE: &str = "urn:oasis:names:tc:opendocument:xmlns:table:1.0";

struct Walk<'a> {
    source: &'a str,
    segments: Vec<Segment>,
    group: usize,
    boundary: Option<&'static str>,
    /// Span style names of the previous segment.
    style: Vec<&'a str>,
    /// Named annotations whose end has not been seen.
    comments: Vec<&'a str>,
    ranged: Vec<&'a str>,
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

    fn opaque(&mut self, node: Node, why: &'static str) {
        self.barrier(why);
        for text in node.descendants().filter(Node::is_text) {
            if text.text().is_some_and(|t| !t.trim().is_empty()) {
                self.push(text.range(), text.text().unwrap_or(""), Some(why));
            }
        }
        self.barrier(why);
    }

    fn blocks(&mut self, parent: Node<'a, 'a>, context: Option<&'static str>) {
        for node in parent.children().filter(Node::is_element) {
            if is(node, TEXT, "p") || is(node, TEXT, "h") {
                self.inline(node, &mut Vec::new(), context);
                self.synthetic("\n", "synthetic paragraph separator");
            } else if is(node, TABLE, "table-cell") && node.has_attribute((TABLE, "formula")) {
                self.blocks(node, Some("table formula result"));
            } else if [
                "table",
                "table-header-rows",
                "table-row-group",
                "table-rows",
                "table-row",
                "table-cell",
            ]
            .iter()
            .any(|n| is(node, TABLE, n))
                || ["list", "list-item", "list-header"]
                    .iter()
                    .any(|n| is(node, TEXT, n))
            {
                self.blocks(node, context);
            } else if is(node, TABLE, "table-column") || is(node, TEXT, "sequence-decls") {
            } else {
                self.opaque(node, "unknown structure");
            }
        }
    }

    fn inline(
        &mut self,
        parent: Node<'a, 'a>,
        style: &mut Vec<&'a str>,
        context: Option<&'static str>,
    ) {
        for node in parent.children() {
            let blocked = context.or((!self.comments.is_empty()).then_some("commented text"));
            if node.is_text() {
                let text = node.text().unwrap_or("");
                if *style != self.style {
                    self.style = style.clone();
                    self.boundary.get_or_insert("different span styles");
                }
                // ODF collapses these, so the XML differs from what is shown.
                let collapsed = text.contains("  ") || text.contains(['\t', '\n', '\r']);
                let blocked = blocked.or(collapsed.then_some("collapsible white space"));
                self.push(node.range(), text, blocked);
            } else if !node.is_element() {
                self.barrier("unknown structure");
            } else if is(node, TEXT, "span")
                && node
                    .attributes()
                    .all(|a| a.namespace() == Some(TEXT) && a.name() == "style-name")
            {
                style.push(node.attribute((TEXT, "style-name")).unwrap_or(""));
                self.inline(node, style, context);
                style.pop();
            } else if is(node, TEXT, "s") {
                self.synthetic(" ", "encoded space");
            } else if is(node, TEXT, "tab") {
                self.synthetic("\t", "tab or break");
            } else if is(node, TEXT, "line-break") {
                self.synthetic("\n", "tab or break");
            } else if is(node, OFFICE, "annotation") {
                self.barrier("annotation anchor");
                if let Some(name) = node.attribute((OFFICE, "name"))
                    && self.ranged.contains(&name)
                {
                    self.comments.push(name);
                }
            } else if is(node, OFFICE, "annotation-end") {
                let name = node.attribute((OFFICE, "name"));
                self.comments.retain(|c| Some(*c) != name);
                self.barrier("annotation anchor");
            } else if is(node, TEXT, "a") {
                self.barrier("hyperlink");
                self.inline(node, style, Some("hyperlink"));
                self.barrier("hyperlink");
            } else {
                self.opaque(node, "field or unknown element");
            }
        }
    }
}

pub fn project(package: &Package) -> Result<Projection, String> {
    if package
        .part("META-INF/manifest.xml")?
        .contains("encryption-data")
    {
        return Err("encrypted package".into());
    }
    let source = package.part(BODY)?;
    let doc = xml::parse(source)?;
    let body = doc
        .root_element()
        .children()
        .find(|n| is(*n, OFFICE, "body"))
        .and_then(|b| b.children().find(|n| is(*n, OFFICE, "text")))
        .ok_or("no text body")?;
    let mut walk = Walk {
        source,
        segments: Vec::new(),
        group: 0,
        boundary: None,
        style: Vec::new(),
        comments: Vec::new(),
        ranged: doc
            .descendants()
            .filter(|n| is(*n, OFFICE, "annotation-end"))
            .filter_map(|n| n.attribute((OFFICE, "name")))
            .collect(),
    };
    let tracked = body.children().any(|n| is(n, TEXT, "tracked-changes"));
    walk.blocks(body, tracked.then_some("document has tracked changes"));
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
    if patches
        .iter()
        .any(|p| p.text.trim() != p.text || p.text.contains("  "))
    {
        return Err("replacement has collapsible white space".into());
    }
    let edited = crate::splice(&projection.parts[BODY], BODY, patches, xml::escape);
    xml::parse(&edited)?;
    package.with_part(BODY, edited.as_bytes())
}
