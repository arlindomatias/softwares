//! The text of a Word document as Word would show it with all tracked
//! insertions accepted.

use std::io::{Read, Seek};

use roxmltree::Node;

use super::package::{Package, attribute, parse};
use super::{ImportError, LeftOut, Prose};
use crate::is_separator;
use crate::word::{Part, Span, offsets};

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

/// What an editor of the file must know.
#[derive(Default)]
pub struct Found {
    /// The parts that `Span::part` counts.
    pub parts: Vec<Part>,
    pub signed: bool,
    /// Its author allows no or only some changes.
    pub restricted: bool,
    /// Its author wants every change tracked.
    pub tracked: bool,
}

pub fn read(file: impl Read + Seek, prose: &mut Prose) -> Result<Found, ImportError> {
    let mut package = Package::open(file)?;
    let mut found = Found {
        signed: package.is_signed(),
        ..Found::default()
    };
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
    Walk::new(prose, 0).children(root);
    drop(document);
    found.parts.push(Part {
        name: main.clone(),
        source,
    });

    let Some(rels) = rels else { return Ok(found) };
    for kind in ["footnotes", "endnotes"] {
        for part in related(&rels, folder, kind)? {
            let source = package.part(&part)?.ok_or(ImportError::Damaged)?;
            let notes = parse(&source)?;
            // Those with a type are separator lines.
            for note in notes.root_element().children().filter(|note| {
                note.is_element() && attribute(*note, "type").is_none_or(|t| t == "normal")
            }) {
                prose.note(|prose| Walk::new(prose, found.parts.len()).children(note));
            }
            drop(notes);
            found.parts.push(Part { name: part, source });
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
    for part in related(&rels, folder, "settings")? {
        let source = package.part(&part)?.unwrap_or_default();
        let settings = parse(&source)?;
        let on = |name, value| {
            settings.descendants().any(|node| {
                is(node, name) && !matches!(attribute(node, value), Some("0" | "false" | "off"))
            })
        };
        found.restricted |= settings
            .descendants()
            .any(|node| is(node, "documentProtection") && attribute(node, "enforcement").is_some())
            && on("documentProtection", "enforcement");
        found.tracked |= on("trackRevisions", "val");
    }
    Ok(found)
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
    part: usize,
    /// Above zero inside anything that an edit could break.
    locks: usize,
    /// Open complex fields, and whether their result has begun.
    fields: Vec<bool>,
    /// Text boxes wait for the end of the paragraph that holds them.
    boxes: Vec<Node<'a, 'a>>,
}

impl<'p, 'a> Walk<'p, 'a> {
    fn new(prose: &'p mut Prose, part: usize) -> Self {
        Self {
            prose,
            part,
            locks: 0,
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

    fn locked(&mut self, parent: Node<'a, 'a>) {
        self.locks += 1;
        self.children(parent);
        self.locks -= 1;
    }

    /// The text of a run, with its source if it may be edited.
    fn text(&mut self, node: Node<'a, 'a>) {
        let texts: String = node.children().filter_map(|child| child.text()).collect();
        let span = (self.locks == 0 && self.fields.is_empty())
            .then(|| editable(node, &texts))
            .flatten();
        let at = self.prose.text.len();
        self.prose.push(&texts);
        if let Some((raw, space)) = span {
            self.prose.spans.push(Span {
                at,
                skip: 0,
                len: texts.len(),
                part: self.part,
                raw,
                space,
            });
        }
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
                        self.locked(choice);
                    }
                }
                _ => self.locked(node),
            };
        }
        match name {
            "p" => {
                self.prose.paragraph();
                let outer = std::mem::take(&mut self.boxes);
                self.children(node);
                self.prose.paragraph();
                for text_box in std::mem::replace(&mut self.boxes, outer) {
                    self.locked(text_box);
                }
            }
            "r" if hidden(node) => {
                if node.children().any(|child| is(child, "t")) {
                    self.prose.leave_out(LeftOut::HiddenText);
                }
            }
            "t" if self.shown() => self.text(node),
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
                self.locked(node);
            }
            "commentReference" => self.prose.leave_out(LeftOut::Comments),
            "drawing" | "pict" | "object" => self.drawing(node),
            // The reading aid above a word.
            "rt" => {}
            // Text that is not shown, and settings.
            "t" | "tab" | "ptab" | "br" | "cr" | "noBreakHyphen" | "sym" | "delText"
            | "instrText" | "delInstrText" => {}
            name if name.ends_with("Pr") || name == "tblGrid" => {}
            // Two versions of it may exist.
            "r" if tracked(node) => self.locked(node),
            // Nothing in these depends on the words.
            "body" | "tbl" | "tr" | "tc" | "r" | "hyperlink" => self.children(node),
            // Such as the controls that citation programs fill in.
            _ => self.locked(node),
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

/// Where the text of a `w:t` stands in the source, and where to put the
/// attribute that keeps its outer blanks.
fn editable(node: Node, text: &str) -> Option<(std::ops::Range<usize>, Option<usize>)> {
    let mut children = node.children();
    let (Some(child), None) = (children.next(), children.next()) else {
        return None;
    };
    let source = node.document().input_text();
    offsets(&source[child.range()], text)?;
    if text.contains(|c: char| c.is_control() || is_separator(c)) {
        return None;
    }
    let space = match node.attribute(("http://www.w3.org/XML/1998/namespace", "space")) {
        Some("preserve") => None,
        // Word does not show these blanks. An edit must not reveal them.
        None if text.trim() == text => {
            let start = node.range().start;
            let name = source[start..].find(|c: char| c.is_whitespace() || c == '>')?;
            Some(start + name)
        }
        _ => return None,
    };
    Some((child.range(), space))
}

fn tracked(run: Node) -> bool {
    run.children()
        .filter(|child| is(*child, "rPr"))
        .flat_map(|properties| properties.children())
        .any(|property| {
            ["rPrChange", "ins", "del", "moveFrom", "moveTo"].contains(&property.tag_name().name())
        })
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
