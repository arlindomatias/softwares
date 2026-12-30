//! The prose of a LaTeX file and of the files it includes from its folder.
//! Nothing is executed or expanded.

use std::path::{Component, Path, PathBuf};

use icu_normalizer::properties::CanonicalCompositionBorrowed;

use super::{ImportError, LeftOut, Origin, Prose};

const MAX_FILES: usize = 64;
const MAX_INCLUDES: usize = 16;
const MAX_TOTAL: usize = 4 * 1024 * 1024;
/// Titles, notes and captions inside each other.
const MAX_DEPTH: usize = 40;

/// Their argument is a paragraph of its own.
const BLOCKS: &[&str] = &[
    "title",
    "part",
    "chapter",
    "section",
    "subsection",
    "subsubsection",
    "paragraph",
    "subparagraph",
    "caption",
    "frametitle",
];
/// Their argument is text within the line.
const INLINE: &[&str] = &[
    "emph",
    "textbf",
    "textit",
    "textsl",
    "textsc",
    "textsf",
    "texttt",
    "textrm",
    "textmd",
    "textup",
    "textnormal",
    "textsuperscript",
    "textsubscript",
    "underline",
    "uline",
    "mbox",
    "enquote",
    "url",
];
/// Layout without arguments. A group after them is text.
const BARE: &[&str] = &[
    "maketitle",
    "tableofcontents",
    "listoffigures",
    "listoftables",
    "noindent",
    "indent",
    "newpage",
    "clearpage",
    "cleardoublepage",
    "pagebreak",
    "centering",
    "raggedright",
    "raggedleft",
    "appendix",
    "hline",
    "toprule",
    "midrule",
    "bottomrule",
    "hfill",
    "vfill",
    "small",
    "footnotesize",
    "scriptsize",
    "tiny",
    "normalsize",
    "large",
    "Large",
    "LARGE",
    "huge",
    "Huge",
    "bfseries",
    "itshape",
    "bf",
    "it",
    "em",
    "sc",
    "sf",
    "sl",
    "tt",
    "rm",
    "sloppy",
    "protect",
    "relax",
    "fi",
    "else",
    "phantomsection",
];
/// Layout with arguments that are not text.
const LAYOUT: &[&str] = &[
    "label",
    "vspace",
    "hspace",
    "cline",
    "cmidrule",
    "pagestyle",
    "thispagestyle",
    "setlength",
    "addtolength",
    "setcounter",
    "bibliographystyle",
    "bibliography",
    "printbibliography",
    "nocite",
    "graphicspath",
];
const SYMBOLS: &[(&str, &str)] = &[
    ("LaTeX", "LaTeX"),
    ("TeX", "TeX"),
    ("ldots", "…"),
    ("dots", "…"),
    ("textellipsis", "…"),
    ("textendash", "–"),
    ("textemdash", "—"),
    ("textquoteleft", "‘"),
    ("textquoteright", "’"),
    ("textquotedblleft", "“"),
    ("textquotedblright", "”"),
    ("textbackslash", "\\"),
    ("textasciitilde", "~"),
    ("textmu", "µ"),
    ("textdegree", "°"),
    ("degree", "°"),
    ("textregistered", "®"),
    ("texttrademark", "™"),
    ("copyright", "©"),
    ("texteuro", "€"),
    ("pounds", "£"),
    ("ss", "ß"),
    ("o", "ø"),
    ("O", "Ø"),
    ("ae", "æ"),
    ("AE", "Æ"),
    ("oe", "œ"),
    ("OE", "Œ"),
    ("aa", "å"),
    ("AA", "Å"),
    ("l", "ł"),
    ("L", "Ł"),
    ("i", "ı"),
    ("j", "ȷ"),
    ("S", "§"),
    ("P", "¶"),
    ("quad", " "),
    ("qquad", " "),
    ("space", " "),
];
const CODE: &[&str] = &["verbatim", "verbatim*", "lstlisting", "minted", "Verbatim"];
const MATH: &[&str] = &[
    "math",
    "displaymath",
    "equation",
    "equation*",
    "align",
    "align*",
    "alignat",
    "alignat*",
    "flalign",
    "flalign*",
    "gather",
    "gather*",
    "multline",
    "multline*",
    "eqnarray",
    "eqnarray*",
];
/// Environments with arguments that are not text, and how many.
const SETUP: &[(&str, usize)] = &[
    ("tabular", 1),
    ("tabular*", 2),
    ("tabularx", 2),
    ("longtable", 1),
    ("multicols", 1),
    ("minipage", 1),
    ("adjustbox", 1),
    ("wrapfigure", 2),
    ("wraptable", 2),
];

fn accent(name: &str) -> Option<char> {
    Some(match name {
        "`" => '\u{300}',
        "'" => '\u{301}',
        "^" => '\u{302}',
        "~" => '\u{303}',
        "=" => '\u{304}',
        "u" => '\u{306}',
        "." => '\u{307}',
        "\"" => '\u{308}',
        "r" => '\u{30A}',
        "H" => '\u{30B}',
        "v" => '\u{30C}',
        "d" => '\u{323}',
        "c" => '\u{327}',
        "k" => '\u{328}',
        "b" => '\u{331}',
        _ => return None,
    })
}

pub fn read(path: &Path, origin: &mut Origin, prose: &mut Prose) -> Result<(), ImportError> {
    let source = crate::open(path)?.1;
    let mut tex = Tex {
        root: path.parent().unwrap_or(path),
        origin,
        open: vec![path.to_owned()],
        total: source.len(),
        depth: 0,
        tables: 0,
    };
    tex.file(&source, prose);
    Ok(())
}

struct Tex<'a> {
    root: &'a Path,
    origin: &'a mut Origin,
    /// The chain of includes.
    open: Vec<PathBuf>,
    total: usize,
    depth: usize,
    /// Open tables. Their rows are apart like paragraphs.
    tables: usize,
}

impl Tex<'_> {
    /// A whole document, or a part of one without its preamble.
    fn file(&mut self, source: &str, prose: &mut Prose) {
        let source = source.replace("\r\n", "\n").replace('\r', "\n");
        let mut body = source.as_str();
        const BEGIN: &str = "\\begin{document}";
        if let Some(at) = find(body, BEGIN) {
            let preamble = &body[..at];
            if let Some(title) = find(preamble, "\\title") {
                let from = optional(preamble, title + "\\title".len());
                if let Some(to) = argument(preamble, from, '{') {
                    prose.paragraph();
                    self.inside(&preamble[from..to], prose);
                    prose.paragraph();
                }
            }
            body = &body[at + BEGIN.len()..];
        }
        if let Some(at) = find(body, "\\end{document}") {
            body = &body[..at];
        }
        self.scan(body, prose);
    }

    fn include(&mut self, name: &str, prose: &mut Prose) {
        let Some(path) = self.included(name) else {
            return prose.leave_out(LeftOut::Files);
        };
        // The same file twice is read twice, but never within itself.
        let files = self.origin.files.len();
        if self.open.contains(&path) || self.open.len() >= MAX_INCLUDES || files >= MAX_FILES {
            return prose.leave_out(LeftOut::Files);
        }
        let Ok((file, source)) = crate::open(&path) else {
            return prose.leave_out(LeftOut::Files);
        };
        self.total += source.len();
        if self.total > MAX_TOTAL {
            return prose.leave_out(LeftOut::Files);
        }
        self.origin.files.push((path.clone(), file.disk.identity));
        self.open.push(path);
        self.file(&source, prose);
        self.open.pop();
    }

    /// The real path, only if it is in the folder of the first file.
    fn included(&self, name: &str) -> Option<PathBuf> {
        let mut relative = PathBuf::from(name);
        // Refused before touching the file system.
        if !relative
            .components()
            .all(|c| matches!(c, Component::Normal(_) | Component::CurDir))
        {
            return None;
        }
        if !relative.extension().is_some_and(|e| e == "tex") {
            relative.as_mut_os_string().push(".tex");
        }
        let path = self.root.join(relative).canonicalize().ok()?;
        path.starts_with(self.root).then_some(path)
    }

    fn inside(&mut self, source: &str, prose: &mut Prose) {
        if self.depth >= MAX_DEPTH {
            return prose.leave_out(LeftOut::Commands);
        }
        self.depth += 1;
        self.scan(source, prose);
        self.depth -= 1;
    }

    fn scan(&mut self, source: &str, prose: &mut Prose) {
        let last_fi = source.rfind("\\fi").unwrap_or(0);
        let mut at = 0;
        while let Some(c) = source[at..].chars().next() {
            let rest = &source[at..];
            let starts = |text| rest.starts_with(text);
            match c {
                '\\' => {
                    at = self.command(source, at, last_fi, prose);
                    continue;
                }
                // The end of the line and the next indentation go too.
                '%' => {
                    let line = rest.find('\n').map_or(rest.len(), |n| n + 1);
                    let next = &rest[line..];
                    at += line + next.len() - next.trim_start_matches([' ', '\t']).len();
                    if source[at..].starts_with('\n') {
                        prose.paragraph();
                    }
                    continue;
                }
                '$' => {
                    let fence = if starts("$$") { "$$" } else { "$" };
                    at = close(source, at + fence.len(), fence);
                    math(prose);
                    continue;
                }
                ' ' | '\t' | '\n' => {
                    let blanks = rest.len() - rest.trim_start_matches([' ', '\t', '\n']).len();
                    if rest[..blanks].matches('\n').count() > 1 {
                        prose.paragraph();
                    } else {
                        prose.push_collapsed(" ");
                    }
                    at += blanks;
                    continue;
                }
                '{' | '}' => {}
                '~' => prose.push_collapsed(" "),
                '&' => prose.paragraph(),
                _ => {
                    let (from, to) = [
                        ("---", "—"),
                        ("--", "–"),
                        ("``", "“"),
                        ("''", "”"),
                        ("`", "‘"),
                    ]
                    .into_iter()
                    .find(|(from, _)| starts(from))
                    .unwrap_or((&rest[..c.len_utf8()], &rest[..c.len_utf8()]));
                    prose.push(to);
                    at += from.len();
                    continue;
                }
            }
            at += c.len_utf8();
        }
    }

    /// Handles the command at `at` and returns the position after it.
    fn command(&mut self, source: &str, at: usize, last_fi: usize, prose: &mut Prose) -> usize {
        let after = &source[at + 1..];
        let letters = after
            .find(|c: char| !c.is_ascii_alphabetic())
            .unwrap_or(after.len());
        let Some(first) = after.chars().next() else {
            return source.len();
        };
        let name = &after[..letters.max(first.len_utf8())];
        let mut end = at + 1 + name.len();
        if let Some(mark) = accent(name) {
            return accented(source, end, mark, prose);
        }
        if letters == 0 {
            match first {
                '[' | '(' => {
                    math(prose);
                    end = close(source, end, if first == '[' { "\\]" } else { "\\)" });
                }
                '\\' => {
                    if self.tables > 0 {
                        prose.paragraph();
                    } else {
                        prose.line();
                    }
                    // `\\[2pt]` takes a length, on the same line.
                    if source[end..].starts_with('[') {
                        end = optional(source, end);
                    }
                }
                '%' | '&' | '_' | '#' | '$' | '{' | '}' => prose.push(name),
                ' ' | '\n' | ',' | ';' | ':' => prose.push_collapsed(" "),
                _ => {}
            }
            return end;
        }
        if name == "verb" {
            let end = end + usize::from(source[end..].starts_with('*'));
            let Some(fence) = source[end..].chars().next() else {
                return end;
            };
            let from = end + fence.len_utf8();
            let line = source[from..].find('\n').map_or(source.len(), |n| from + n);
            let to = source[from..line].find(fence).map(|n| from + n);
            prose.push(&source[from..to.unwrap_or(line)]);
            return to.map_or(line, |to| to + fence.len_utf8());
        }
        if source[end..].starts_with('*') {
            end += 1;
        }
        if let Some((_, symbol)) = SYMBOLS.iter().find(|(known, _)| *known == name) {
            if *symbol == " " {
                prose.push_collapsed(" ");
            } else {
                prose.push(symbol);
            }
            return blanks(source, end);
        }
        if INLINE.contains(&name) || BARE.contains(&name) {
            return blanks(source, end);
        }
        if BLOCKS.contains(&name) {
            let from = optional(source, end);
            let to = argument(source, from, '{').unwrap_or(from);
            prose.paragraph();
            self.inside(&source[from..to], prose);
            prose.paragraph();
            return to;
        }
        match name {
            "par" | "and" => {
                prose.paragraph();
                return end;
            }
            "item" => {
                prose.paragraph();
                // The term of a description is text.
                let to = optional(source, end);
                if to > end {
                    let term = source[end..to].trim();
                    self.inside(term[1..].trim_end_matches(']'), prose);
                    prose.push_collapsed(" ");
                }
                return to;
            }
            "newline" | "linebreak" => {
                prose.line();
                return optional(source, end);
            }
            "footnote" | "footnotetext" | "thanks" | "endnote" => {
                let from = optional(source, end);
                let to = argument(source, from, '{').unwrap_or(from);
                prose.note(|prose| self.inside(&source[from..to], prose));
                return to;
            }
            // One argument to skip, and the text follows.
            "href" | "textcolor" | "colorbox" | "parbox" | "raisebox" => {
                let from = optional(source, end);
                return argument(source, from, '{').unwrap_or(from);
            }
            "multicolumn" | "multirow" => {
                let from = argument(source, end, '{').unwrap_or(end);
                return argument(source, from, '{').unwrap_or(from);
            }
            "begin" => return self.environment(source, end, prose),
            "end" => {
                prose.paragraph();
                let to = argument(source, end, '{').unwrap_or(end);
                if table(&source[end..to]) {
                    self.tables = self.tables.saturating_sub(1);
                }
                return to;
            }
            "input" | "include" | "subfile" => {
                let to = match argument(source, end, '{') {
                    Some(to) => to,
                    None => {
                        let from = blanks(source, end);
                        source[from..]
                            .find(char::is_whitespace)
                            .map_or(source.len(), |n| from + n)
                    }
                };
                let file = source[end..to].trim();
                self.include(file.trim_matches(['{', '}']).trim(), prose);
                return to;
            }
            // The definition is not text.
            "def" | "gdef" | "edef" => {
                let line = source[end..].find('\n').map_or(source.len(), |n| end + n);
                let from = source[end..line].find('{').map_or(line, |n| end + n);
                return argument(source, from, '{').unwrap_or(from);
            }
            _ => {}
        }
        // Which branch counts is not known.
        if name.starts_with("if") && name != "ifthenelse" && at < last_fi {
            prose.leave_out(LeftOut::Commands);
            return conditional(source, end);
        }
        let mut to = end;
        // `\cmidrule(lr){1-2}`
        if name == "cmidrule" && source[to..].starts_with('(') {
            to = source[to..].find(')').map_or(to, |n| to + n + 1);
        }
        // `\write18{command}`
        if name == "write" {
            let digits = source[to..].trim_start_matches(|c: char| c.is_ascii_digit());
            to = source.len() - digits.len();
        }
        // A blank may come before the first argument only.
        while let Some(next) = argument(source, to, '[').or_else(|| argument(source, to, '{')) {
            to = next;
            if !source[to..].starts_with(['[', '{']) {
                break;
            }
        }
        let lower = name.to_ascii_lowercase();
        match name {
            _ if LAYOUT.contains(&name) => {}
            "includegraphics" => prose.leave_out(LeftOut::Images),
            "ref" | "eqref" | "pageref" | "autoref" | "cref" | "Cref" | "nameref" => {
                prose.leave_out(LeftOut::References);
                prose.push("[ref]");
            }
            _ if lower.contains("cite") => {
                prose.leave_out(LeftOut::Citations);
                prose.push("[cite]");
            }
            "SI" | "si" | "SIrange" | "num" | "qty" | "unit" | "ang" | "ce" | "ensuremath" => {
                math(prose);
            }
            _ => prose.leave_out(LeftOut::Commands),
        }
        if to == end { blanks(source, to) } else { to }
    }

    fn environment(&mut self, source: &str, at: usize, prose: &mut Prose) -> usize {
        let Some(end) = argument(source, at, '{') else {
            return at;
        };
        let name = source[at..end].trim().trim_matches(['{', '}']);
        if MATH.contains(&name) {
            math(prose);
            return environment_end(source, end, name);
        }
        if CODE.contains(&name) {
            prose.paragraph();
            prose.leave_out(LeftOut::Code);
            return environment_end(source, end, name);
        }
        match name {
            "comment" => return environment_end(source, end, name),
            "tikzpicture" | "pgfpicture" | "picture" => {
                prose.leave_out(LeftOut::Objects);
                return environment_end(source, end, name);
            }
            "thebibliography" | "filecontents" | "filecontents*" => {
                prose.leave_out(LeftOut::Commands);
                return environment_end(source, end, name);
            }
            _ => {}
        }
        prose.paragraph();
        self.tables += usize::from(table(name));
        let mut to = optional(source, end);
        let setup = SETUP.iter().find(|(known, _)| *known == name);
        for _ in 0..setup.map_or(0, |(_, count)| *count) {
            to = argument(source, to, '{').unwrap_or(to);
        }
        to
    }
}

fn table(name: &str) -> bool {
    name.contains("tabular") || name.contains("longtable")
}

fn math(prose: &mut Prose) {
    prose.leave_out(LeftOut::Formulas);
    prose.push("[math]");
}

/// The letter after an accent command, as one character where there is one.
fn accented(source: &str, at: usize, mark: char, prose: &mut Prose) -> usize {
    let mut at = blanks(source, at);
    let group = source[at..].starts_with('{');
    if group {
        at += 1;
    }
    let rest = &source[at..];
    // The dotless letters get their dot back.
    let (letter, length) = if rest.starts_with("\\i") {
        ('i', 2)
    } else if rest.starts_with("\\j") {
        ('j', 2)
    } else {
        match rest.chars().next() {
            Some(c) if c.is_alphabetic() => (c, c.len_utf8()),
            _ => return at,
        }
    };
    match CanonicalCompositionBorrowed::new().compose(letter, mark) {
        Some(c) => prose.push(c.encode_utf8(&mut [0; 4])),
        None => prose.push(&String::from_iter([letter, mark])),
    }
    at += length;
    if length == 2 && rest.starts_with('\\') {
        at = blanks(source, at);
    }
    if group && source[at..].starts_with('}') {
        at += 1;
    }
    at
}

/// The first `text` that is not in a comment.
fn find(source: &str, text: &str) -> Option<usize> {
    let mut start = 0;
    for line in source.split_inclusive('\n') {
        let mut code = line;
        let mut escaped = false;
        for (at, c) in line.char_indices() {
            if c == '%' && !escaped {
                code = &line[..at];
                break;
            }
            escaped = c == '\\' && !escaped;
        }
        if let Some(at) = code.find(text) {
            return Some(start + at);
        }
        start += line.len();
    }
    None
}

/// After blanks and at most one line break.
fn blanks(source: &str, at: usize) -> usize {
    let rest = &source[at..];
    let blanks = rest.len() - rest.trim_start_matches([' ', '\t', '\n']).len();
    if rest[..blanks].matches('\n').count() > 1 {
        return at;
    }
    at + blanks
}

/// After the next `fence` that is not escaped, or the end of the paragraph.
fn close(source: &str, mut at: usize, fence: &str) -> usize {
    while let Some(c) = source[at..].chars().next() {
        if source[at..].starts_with(fence) {
            return at + fence.len();
        }
        if source[at..].starts_with("\n\n") {
            return at;
        }
        at += c.len_utf8();
        if c == '\\' {
            at += source[at..].chars().next().map_or(0, char::len_utf8);
        }
    }
    source.len()
}

fn optional(source: &str, at: usize) -> usize {
    argument(source, at, '[').unwrap_or(at)
}

/// The end of the argument that starts with `open`.
fn argument(source: &str, at: usize, open: char) -> Option<usize> {
    let mut at = blanks(source, at);
    if !source[at..].starts_with(open) {
        return None;
    }
    at += 1;
    let shut = if open == '{' { '}' } else { ']' };
    let mut depth = 0usize;
    while let Some(c) = source[at..].chars().next() {
        at += c.len_utf8();
        match c {
            _ if c == shut && depth == 0 => return Some(at),
            '{' => depth += 1,
            '}' => depth = depth.saturating_sub(1),
            '\\' => at += source[at..].chars().next().map_or(0, char::len_utf8),
            '%' => at += source[at..].find('\n').unwrap_or(source.len() - at),
            _ => {}
        }
    }
    Some(source.len())
}

/// After the `\fi` that belongs to an `\if` before `at`.
fn conditional(source: &str, mut at: usize) -> usize {
    let mut depth = 0;
    while let Some(next) = source[at..].find('\\') {
        at += next + 1;
        let rest = &source[at..];
        if rest.starts_with("fi") && !rest[2..].starts_with(|c: char| c.is_ascii_alphabetic()) {
            at += 2;
            if depth == 0 {
                return at;
            }
            depth -= 1;
        } else if rest.starts_with("if") && !rest.starts_with("ifthenelse") {
            depth += 1;
        } else {
            at += rest.chars().next().map_or(0, char::len_utf8);
        }
    }
    source.len()
}

fn environment_end(source: &str, at: usize, name: &str) -> usize {
    let shut = format!("\\end{{{name}}}");
    source[at..]
        .find(&shut)
        .map_or(source.len(), |n| at + n + shut.len())
}
