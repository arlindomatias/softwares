//! The text of a Word document as Word would show it with all tracked
//! insertions accepted.

use std::fs::File;

use roxmltree::Node;

use super::package::{Package, attribute, parse};
use super::{ImportError, LeftOut, Prose};

/// The usual and the strict namespace.
const WORD: [&str; 2] = [
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
];
const MATH: [&str; 2] = [
    "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "http://purl.oclc.org/ooxml/officeDocument/math",
];

/// Targets of the relationships whose type ends in `/kind`.
fn related(rels: &str, folder: &str, kind: &str) -> Result<Vec<String>, ImportError> {
    let document = parse(rels)?;
    Ok(document
        .root_element()
        .children()
        .filter(|node| attribute(*node, "Type").is_some_and(|t| t.rsplit('/').next() == Some(kind)))
        .filter_map(|node| attribute(node, "Target"))
        .map(|target| match target.strip_prefix('/') {
            Some(absolute) => absolute.to_owned(),
            None => format!("{folder}{target}"),
        })
        .collect())
}

pub fn read(file: File, prose: &mut Prose) -> Result<(), ImportError> {
    let mut package = Package::open(file)?;
    let rels = package.part("_rels/.rels")?.ok_or(ImportError::Damaged)?;
    let main = related(&rels, "", "officeDocument")?
        .into_iter()
        .next()
        .ok_or(ImportError::Damaged)?;
    let source = package.part(&main)?.ok_or(ImportError::Damaged)?;
    let (folder, name) = main.split_at(main.rfind('/').map_or(0, |at| at + 1));
    let rels = package.part(&format!("{folder}_rels/{name}.rels"))?;

    let document = parse(&source)?;
    let root = document.root_element();
    if !is(root, "document") {
        return Err(ImportError::Damaged);
    }
    Walk::new(prose).children(root);

    let Some(rels) = rels else { return Ok(()) };
    for kind in ["footnotes", "endnotes"] {
        for part in related(&rels, folder, kind)? {
            let source = package.part(&part)?.ok_or(ImportError::Damaged)?;
            let notes = parse(&source)?;
            // Those with a type are separator lines.
            for note in notes.root_element().children().filter(|note| {
                note.is_element() && attribute(*note, "type").is_none_or(|t| t == "normal")
            }) {
                prose.note(|prose| Walk::new(prose).children(note));
            }
        }
    }
    for kind in ["header", "footer"] {
        for part in related(&rels, folder, kind)? {
            // Most are empty.
            let source = package.part(&part)?.unwrap_or_default();
            let text = |node: Node| is(node, "t") && node.text().is_some_and(|t| !t.is_empty());
            if parse(&source).is_ok_and(|document| document.descendants().any(text)) {
                prose.leave_out(LeftOut::HeadersAndFooters);
            }
        }
    }
    Ok(())
}

fn within(node: Node, spaces: &[&str]) -> bool {
    node.tag_name()
        .namespace()
        .is_some_and(|space| spaces.contains(&space))
}

fn is(node: Node, name: &str) -> bool {
    node.is_element() && node.tag_name().name() == name && within(node, &WORD)
}

struct Walk<'p, 'a> {
    prose: &'p mut Prose,
    /// Open complex fields, and whether their result has begun.
    fields: Vec<bool>,
    /// Text boxes wait for the end of the paragraph that holds them.
    boxes: Vec<Node<'a, 'a>>,
}

impl<'p, 'a> Walk<'p, 'a> {
    fn new(prose: &'p mut Prose) -> Self {
        Self {
            prose,
            fields: Vec::new(),
            boxes: Vec::new(),
        }
    }

    fn children(&mut self, parent: Node<'a, 'a>) {
        parent
            .children()
            .filter(Node::is_element)
            .for_each(|node| self.node(node));
    }

    /// The instruction of a field is not text.
    fn shown(&self) -> bool {
        self.fields.iter().all(|&result| result)
    }

    fn node(&mut self, node: Node<'a, 'a>) {
        let name = node.tag_name().name();
        if within(node, &MATH) {
            if self.shown() {
                self.prose.leave_out(LeftOut::Formulas);
                self.prose.push("[math]");
            }
            return;
        }
        if !within(node, &WORD) {
            return match name {
                // Both hold the same content for different programs.
                "AlternateContent" => {
                    if let Some(choice) = node.children().find(Node::is_element) {
                        self.children(choice);
                    }
                }
                _ => self.children(node),
            };
        }
        match name {
            "p" => {
                self.prose.paragraph();
                let outer = std::mem::take(&mut self.boxes);
                self.children(node);
                self.prose.paragraph();
                for text_box in std::mem::replace(&mut self.boxes, outer) {
                    self.children(text_box);
                }
            }
            "r" if hidden(node) => {
                if node.children().any(|child| is(child, "t")) {
                    self.prose.leave_out(LeftOut::HiddenText);
                }
            }
            "t" if self.shown() => self.prose.push(node.text().unwrap_or("")),
            "tab" | "ptab" if self.shown() => self.prose.push("\t"),
            "br" | "cr" if self.shown() => self.prose.line(),
            "noBreakHyphen" if self.shown() => self.prose.push("-"),
            "sym" if self.shown() => self.prose.leave_out(LeftOut::Symbols),
            "fldChar" => match attribute(node, "fldCharType") {
                Some("begin") => self.fields.push(false),
                Some("separate") => {
                    if let Some(result) = self.fields.last_mut() {
                        *result = true;
                    }
                }
                Some("end") => {
                    self.fields.pop();
                }
                _ => {}
            },
            "del" | "moveFrom" => {
                if node.descendants().any(|child| is(child, "r")) {
                    self.prose.leave_out(LeftOut::Deletions);
                }
            }
            "ins" | "moveTo" => {
                self.prose.insertions = true;
                self.children(node);
            }
            "commentReference" => self.prose.leave_out(LeftOut::Comments),
            "drawing" | "pict" | "object" => self.drawing(node),
            // The reading aid above a word.
            "rt" => {}
            // Text that is not shown, and settings.
            "t" | "tab" | "ptab" | "br" | "cr" | "noBreakHyphen" | "sym" | "delText"
            | "instrText" | "delInstrText" => {}
            name if name.ends_with("Pr") || name == "tblGrid" => {}
            _ => self.children(node),
        }
    }

    fn drawing(&mut self, node: Node<'a, 'a>) {
        let boxes = self.boxes.len();
        // An inner box is reached through the outer one.
        self.boxes.extend(node.descendants().filter(|child| {
            is(*child, "txbxContent")
                && !child
                    .ancestors()
                    .skip(1)
                    .take_while(|above| *above != node)
                    .any(|above| is(above, "txbxContent") || above.tag_name().name() == "Fallback")
        }));
        if self.boxes.len() == boxes {
            let image = |child: Node| ["blip", "imagedata"].contains(&child.tag_name().name());
            self.prose.leave_out(if node.descendants().any(image) {
                LeftOut::Images
            } else {
                LeftOut::Objects
            });
        }
    }
}

fn hidden(run: Node) -> bool {
    run.children()
        .filter(|child| is(*child, "rPr"))
        .flat_map(|properties| properties.children())
        .any(|property| {
            is(property, "vanish")
                && !matches!(attribute(property, "val"), Some("0" | "false" | "off"))
        })
}
