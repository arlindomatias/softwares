//! The text of an OpenDocument text file as LibreOffice shows it.

use std::fs::File;

use roxmltree::Node;

use super::package::{Package, attribute, parse};
use super::{ImportError, LeftOut, Prose};

/// A run of encoded blanks says how long it is. More is not text.
const MAX_BLANKS: usize = 100;

pub fn read(file: File, prose: &mut Prose) -> Result<(), ImportError> {
    let mut package = Package::open(std::io::BufReader::new(file))?;
    let manifest = package.part("META-INF/manifest.xml")?;
    let manifest = manifest.unwrap_or_default();
    if manifest.contains("encryption-data") {
        return Err(ImportError::Encrypted);
    }
    let formulas = parse(&manifest).map_or_else(
        |_| Vec::new(),
        |manifest| {
            manifest
                .descendants()
                .filter(|node| {
                    attribute(*node, "media-type").is_some_and(|t| t.ends_with(".formula"))
                })
                .filter_map(|node| attribute(node, "full-path"))
                .map(|path| path.trim_end_matches('/').to_owned())
                .collect()
        },
    );
    let source = package.part("content.xml")?.ok_or(ImportError::Damaged)?;
    let document = parse(&source)?;
    let body = document
        .root_element()
        .children()
        .find(|node| is(*node, "office", "body"))
        .and_then(|body| body.children().find(|node| is(*node, "office", "text")))
        .ok_or(ImportError::Damaged)?;
    let mut walk = Walk {
        prose,
        formulas: &formulas,
        boxes: Vec::new(),
    };
    walk.children(body);
    walk.boxes();

    let styles = package.part("styles.xml")?.unwrap_or_default();
    if let Ok(styles) = parse(&styles) {
        for node in styles.descendants() {
            let edge = ["header", "footer"]
                .iter()
                .any(|name| is(node, "style", name));
            if edge && node.descendants().any(|n| n.is_text() && !blank(n)) {
                prose.leave_out(LeftOut::HeadersAndFooters);
            }
        }
    }
    Ok(())
}

fn blank(node: Node) -> bool {
    node.text().is_none_or(|text| text.trim().is_empty())
}

/// `space` as in `urn:oasis:names:tc:opendocument:xmlns:SPACE:1.0`.
fn space<'a>(node: Node<'a, '_>) -> &'a str {
    node.tag_name()
        .namespace()
        .and_then(|name| name.strip_prefix("urn:oasis:names:tc:opendocument:xmlns:"))
        .and_then(|name| name.split(':').next())
        .unwrap_or("")
}

fn is(node: Node, namespace: &str, name: &str) -> bool {
    node.is_element() && node.tag_name().name() == name && space(node) == namespace
}

struct Walk<'p, 'a> {
    prose: &'p mut Prose,
    /// The folders of objects that are formulas.
    formulas: &'p [String],
    /// Text boxes wait for the end of the paragraph that holds them.
    boxes: Vec<Node<'a, 'a>>,
}

impl<'a> Walk<'_, 'a> {
    fn children(&mut self, parent: Node<'a, 'a>) {
        for node in parent.children() {
            if node.is_element() {
                self.node(node);
            } else if node.is_text() && space(parent) != "office" && space(parent) != "table" {
                self.prose.push_collapsed(node.text().unwrap_or(""));
            }
        }
    }

    fn boxes(&mut self) {
        for text_box in std::mem::take(&mut self.boxes) {
            self.children(text_box);
        }
    }

    fn is_formula(&self, object: Node) -> bool {
        let path = attribute(object, "href").unwrap_or("");
        let path = path.trim_start_matches("./").trim_end_matches('/');
        self.formulas.iter().any(|formula| formula == path)
    }

    fn node(&mut self, node: Node<'a, 'a>) {
        match (space(node), node.tag_name().name()) {
            ("text", "p" | "h") => {
                self.prose.paragraph();
                let outer = std::mem::take(&mut self.boxes);
                self.children(node);
                self.prose.paragraph();
                self.boxes();
                self.boxes = outer;
            }
            ("text", "s") => {
                let count = attribute(node, "c").and_then(|c| c.parse().ok());
                let count = count.unwrap_or(1usize).min(MAX_BLANKS);
                self.prose.push(&" ".repeat(count));
            }
            ("text", "tab") => self.prose.push("\t"),
            ("text", "line-break") => self.prose.line(),
            ("text", "note") => {
                let body = node.children().find(|n| is(*n, "text", "note-body"));
                if let Some(body) = body {
                    let formulas = self.formulas;
                    self.prose.note(|prose| {
                        let mut walk = Walk {
                            prose,
                            formulas,
                            boxes: Vec::new(),
                        };
                        walk.children(body);
                        walk.boxes();
                    });
                }
            }
            // Deleted text is kept here.
            ("text", "tracked-changes") => {
                for change in node.descendants() {
                    if is(change, "text", "deletion") {
                        self.prose.leave_out(LeftOut::Deletions);
                    }
                    self.prose.insertions |= is(change, "text", "insertion");
                }
            }
            ("text", "hidden-text" | "hidden-paragraph") => {
                self.prose.leave_out(LeftOut::HiddenText);
            }
            ("office", "annotation") => self.prose.leave_out(LeftOut::Comments),
            ("drawing", "text-box") => self.boxes.push(node),
            ("drawing", "image") => self.prose.leave_out(LeftOut::Images),
            ("drawing", "object") if self.is_formula(node) => {
                self.prose.leave_out(LeftOut::Formulas);
                self.prose.push("[math]");
            }
            ("drawing", "object" | "object-ole" | "plugin" | "applet") => {
                self.prose.leave_out(LeftOut::Objects);
            }
            // An object comes with a picture of itself.
            ("drawing", "frame") => {
                let held = |name| node.children().find(|n| is(*n, "drawing", name));
                match held("object").or(held("object-ole")) {
                    Some(object) => self.node(object),
                    None => self.children(node),
                }
            }
            // Descriptions, scripts and the templates of an index.
            ("svg-compatible" | "script" | "form", _) | ("office", "forms" | "event-listeners") => {
            }
            ("text", "ruby-text") => {}
            ("text", name) if name.ends_with("-source") || name.ends_with("-decls") => {}
            _ => self.children(node),
        }
    }
}
