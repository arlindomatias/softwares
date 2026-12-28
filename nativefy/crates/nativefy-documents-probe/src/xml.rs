use roxmltree::{Document, Node, ParsingOptions};

const MAX_NODES: u32 = 200_000;
const MAX_DEPTH: usize = 64;

/// DTDs are refused, so no internal or external entity is ever expanded.
pub(crate) fn parse(source: &str) -> Result<Document<'_>, String> {
    let options = ParsingOptions {
        allow_dtd: false,
        nodes_limit: MAX_NODES,
        ..Default::default()
    };
    let doc = Document::parse_with_options(source, options).map_err(|e| format!("XML: {e}"))?;
    // Bound nesting before the recursive walks. Nodes come in document order.
    let mut open = Vec::new();
    for node in doc.descendants() {
        while open.last().copied() != node.parent().map(|p| p.id()) {
            open.pop();
        }
        open.push(node.id());
        if open.len() > MAX_DEPTH {
            return Err("XML: nesting too deep".into());
        }
    }
    Ok(doc)
}

pub(crate) fn is(node: Node, ns: &str, name: &str) -> bool {
    node.is_element() && node.tag_name().namespace() == Some(ns) && node.tag_name().name() == name
}

/// Map an offset in the decoded `text` to an offset in the raw XML slice.
/// Returns `None` when decoding the slice does not reproduce the text.
/// Text without markup, such as TeX source, maps to itself.
pub(crate) fn source_offsets<'a>(
    raw: &'a str,
    text: &'a str,
) -> Option<impl Fn(usize) -> usize + 'a> {
    let mut map = Vec::new();
    let mut at = 0;
    if raw != text {
        let mut decoded = String::new();
        while at < raw.len() {
            let rest = &raw[at..];
            let (c, len) = if rest.starts_with('&') {
                let end = rest.find(';')?;
                let c = match &rest[1..end] {
                    "amp" => '&',
                    "lt" => '<',
                    "gt" => '>',
                    "quot" => '"',
                    "apos" => '\'',
                    n => char::from_u32(match n.strip_prefix("#x") {
                        Some(hex) => u32::from_str_radix(hex, 16).ok()?,
                        None => n.strip_prefix('#')?.parse().ok()?,
                    })?,
                };
                (c, end + 1)
            } else {
                let c = rest.chars().next()?;
                (c, c.len_utf8())
            };
            map.resize(decoded.len() + c.len_utf8(), at);
            decoded.push(c);
            at += len;
        }
        if decoded != text {
            return None;
        }
        map.push(at);
    }
    Some(move |offset| map.get(offset).copied().unwrap_or(offset))
}

pub(crate) fn escape(text: &str) -> String {
    text.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
}
