//! Read-only scan of a linked TeX project. Nothing is executed.
//! Every byte of each loaded file belongs to one safe or blocked segment.

use crate::{Patch, Projection, Segment};
use std::fs;
use std::io::Read;
use std::path::{Component, Path, PathBuf};

const MAX_FILES: usize = 64;
const MAX_DEPTH: usize = 16;
const MAX_FILE: u64 = 1 << 20;
const MAX_TOTAL: usize = 4 << 20;

const TEXT_COMMANDS: &[&str] = &[
    "title",
    "chapter",
    "section",
    "subsection",
    "subsubsection",
    "paragraph",
    "caption",
    "emph",
    "textbf",
    "textit",
    "underline",
    "footnote",
];
const BARE_COMMANDS: &[&str] = &[
    "item",
    "maketitle",
    "tableofcontents",
    "noindent",
    "par",
    "newpage",
    "clearpage",
    "centering",
    "LaTeX",
    "TeX",
    "ldots",
];
const TEXT_ENVIRONMENTS: &[&str] = &[
    "document",
    "abstract",
    "itemize",
    "enumerate",
    "quote",
    "quotation",
    "center",
    "figure",
    "table",
];
const VERBATIM_ENVIRONMENTS: &[&str] = &["verbatim", "verbatim*", "lstlisting", "minted"];
const MATH_ENVIRONMENTS: &[&str] = &[
    "math",
    "displaymath",
    "equation",
    "equation*",
    "align",
    "align*",
    "gather",
    "gather*",
    "multline",
    "multline*",
];

#[derive(Debug)]
pub struct Project {
    pub projection: Projection,
    /// Loaded files relative to the root folder, in load order.
    pub files: Vec<String>,
    pub issues: Vec<String>,
}

struct Scan {
    root: PathBuf,
    out: Project,
    stack: Vec<PathBuf>,
    loaded: Vec<PathBuf>,
    total: usize,
    in_body: bool,
    ended: bool,
}

pub fn project(root: &Path, main: &str) -> Result<Project, String> {
    let root = root.canonicalize().map_err(|e| e.to_string())?;
    let mut scan = Scan {
        root,
        out: Project {
            projection: Projection::default(),
            files: Vec::new(),
            issues: Vec::new(),
        },
        stack: Vec::new(),
        loaded: Vec::new(),
        total: 0,
        in_body: false,
        ended: false,
    };
    scan.load(main);
    if scan.out.files.is_empty() {
        return Err(scan.out.issues.join(", "));
    }
    Ok(scan.out)
}

impl Scan {
    fn issue(&mut self, what: &str, name: &str) {
        self.out.issues.push(format!("{what}: {name}"));
    }

    fn load(&mut self, name: &str) {
        if name.contains(['\\', '#']) {
            return self.issue("dynamic path", name);
        }
        let mut relative = PathBuf::from(name);
        if relative.extension().is_none() {
            relative.set_extension("tex");
        }
        // Refused before touching the file system.
        if !relative
            .components()
            .all(|c| matches!(c, Component::Normal(_) | Component::CurDir))
        {
            return self.issue("outside root", name);
        }
        let Ok(path) = self.root.join(&relative).canonicalize() else {
            return self.issue("missing file", name);
        };
        // Symbolic links may still leave the root.
        if !path.starts_with(&self.root) {
            return self.issue("outside root", name);
        }
        if self.stack.contains(&path) {
            return self.issue("include cycle", name);
        }
        if self.loaded.contains(&path) {
            return self.issue("already included", name);
        }
        if self.loaded.len() >= MAX_FILES || self.stack.len() >= MAX_DEPTH {
            return self.issue("expansion limit", name);
        }
        if !path.is_file() {
            return self.issue("missing file", name);
        }
        let mut bytes = Vec::new();
        let read = fs::File::open(&path).and_then(|f| f.take(MAX_FILE + 1).read_to_end(&mut bytes));
        self.total += bytes.len();
        if read.is_err() || bytes.len() as u64 > MAX_FILE || self.total > MAX_TOTAL {
            return self.issue("unreadable or too large", name);
        }
        let Ok(source) = String::from_utf8(bytes) else {
            return self.issue("not UTF-8", name);
        };
        let part = path
            .strip_prefix(&self.root)
            .unwrap_or(&path)
            .to_string_lossy()
            .into_owned();
        self.out.files.push(part.clone());
        self.out
            .projection
            .parts
            .insert(part.clone(), source.clone());
        self.loaded.push(path.clone());
        self.stack.push(path);
        self.scan(&part, &source);
        self.stack.pop();
    }

    fn push(
        &mut self,
        part: &str,
        source: &str,
        range: (usize, usize),
        blocked: Option<&'static str>,
    ) {
        let (start, end) = range;
        if start >= end {
            return;
        }
        let blocked = if self.ended {
            Some("after end of document")
        } else {
            blocked.or((!self.in_body).then_some("preamble"))
        };
        let segments = &mut self.out.projection.segments;
        if let Some(last) = segments.last_mut()
            && last.part == part
            && last.src.end == start
            && last.blocked == blocked
        {
            last.src.end = end;
            last.text.push_str(&source[start..end]);
            return;
        }
        let group = segments.len();
        segments.push(Segment {
            part: part.into(),
            src: start..end,
            text: source[start..end].into(),
            blocked,
            group,
            boundary: "crosses markup",
        });
    }

    fn scan(&mut self, part: &str, source: &str) {
        let mut at = 0;
        while let Some(c) = source[at..].chars().next() {
            let rest = &source[at..];
            let (end, blocked) = match c {
                '%' => (at + rest.find('\n').unwrap_or(rest.len()), Some("comment")),
                '$' => {
                    let fence = if rest.starts_with("$$") { "$$" } else { "$" };
                    (close(source, at + fence.len(), fence), Some("math"))
                }
                '{' | '}' | '~' | '^' | '_' | '&' | '#' => (at + 1, Some("markup")),
                '\\' => {
                    at = self.command(part, source, at);
                    continue;
                }
                _ => (at + c.len_utf8(), None),
            };
            self.push(part, source, (at, end), blocked);
            at = end;
        }
    }

    /// Handle the command at `at` and return the position after it.
    fn command(&mut self, part: &str, source: &str, at: usize) -> usize {
        let after = &source[at + 1..];
        let letters = after
            .find(|c: char| !c.is_ascii_alphabetic())
            .unwrap_or(after.len());
        if letters == 0 {
            let symbol = after.chars().next();
            let (end, why) = match symbol {
                Some('[') => (close(source, at + 2, "\\]"), "math"),
                Some('(') => (close(source, at + 2, "\\)"), "math"),
                // `\\[2pt]` takes a length.
                Some('\\') => (optional(source, at + 2), "markup"),
                _ => (at + 1 + symbol.map_or(0, char::len_utf8), "markup"),
            };
            self.push(part, source, (at, end), Some(why));
            return end;
        }
        let name = &after[..letters];
        let mut end = at + 1 + letters;
        if source[end..].starts_with('*') {
            end += 1;
        }
        let whole = |scan: &mut Self, to: usize, why| {
            scan.push(part, source, (at, to), Some(why));
            to
        };

        if name == "verb" {
            let Some(delimiter) = source[end..].chars().next() else {
                return whole(self, end, "verbatim");
            };
            let from = end + delimiter.len_utf8();
            let to = source[from..]
                .find(delimiter)
                .map_or(source.len(), |n| from + n + delimiter.len_utf8());
            return whole(self, to, "verbatim");
        }
        if name == "begin" || name == "end" {
            let Some((environment, to)) = braced(source, end) else {
                return whole(self, source.len(), "unknown environment");
            };
            if name == "end" {
                whole(self, to, "markup");
                self.ended |= environment == "document";
                return to;
            }
            if TEXT_ENVIRONMENTS.contains(&environment) {
                let to = optional(source, to);
                whole(self, to, "markup");
                self.in_body |= environment == "document";
                return to;
            }
            let (why, comments) = if VERBATIM_ENVIRONMENTS.contains(&environment) {
                ("verbatim", false)
            } else if MATH_ENVIRONMENTS.contains(&environment) {
                ("math", true)
            } else {
                ("unknown environment", true)
            };
            let to = environment_end(source, to, environment, comments);
            return whole(self, to, why);
        }
        if (name == "input" || name == "include")
            && let Some((file, to)) = braced(source, end)
        {
            whole(self, to, "include command");
            if !self.ended {
                self.load(file.trim());
            }
            return to;
        }
        if TEXT_COMMANDS.contains(&name) {
            return whole(self, optional(source, end), "markup");
        }
        if BARE_COMMANDS.contains(&name) {
            return whole(self, end, "markup");
        }
        if name.starts_with("if") {
            return whole(self, source.len(), "conditional");
        }
        let why = match name {
            "cite" | "citep" | "citet" | "parencite" | "textcite" | "autocite" => "citation key",
            "label" | "ref" | "eqref" | "pageref" => "label or reference",
            "url" | "href" | "usepackage" | "documentclass" | "includegraphics"
            | "bibliography" | "bibliographystyle" => "command argument",
            _ => "unknown macro",
        };
        let mut to = end;
        while let Some(next) = argument(source, to) {
            to = next;
        }
        // Without visible arguments, the rest of the group or paragraph may belong to it.
        if to == end && why == "unknown macro" {
            to = group_end(source, end);
        }
        whole(self, to, why)
    }
}

/// End of the next unescaped `fence`, or the end of the file.
fn close(source: &str, mut at: usize, fence: &str) -> usize {
    while let Some(c) = source[at..].chars().next() {
        if source[at..].starts_with(fence) {
            return at + fence.len();
        }
        at += c.len_utf8();
        if c == '\\' {
            at += source[at..].chars().next().map_or(0, char::len_utf8);
        }
    }
    source.len()
}

/// `{name}` right at `at`, with the position after it.
fn braced(source: &str, at: usize) -> Option<(&str, usize)> {
    let inner = source[at..].strip_prefix('{')?;
    let n = inner.find(['{', '}', '\n'])?;
    inner[n..]
        .starts_with('}')
        .then(|| (&inner[..n], at + n + 2))
}

/// Position after an optional `[..]` argument.
fn optional(source: &str, at: usize) -> usize {
    match argument(source, at) {
        Some(end) if source[at..end].trim_start().starts_with('[') => end,
        _ => at,
    }
}

/// End of a balanced `[..]` or `{..}` argument, allowing one line break before it.
fn argument(source: &str, at: usize) -> Option<usize> {
    let rest = &source[at..];
    let start = rest.len() - rest.trim_start().len();
    if rest[..start].matches('\n').count() > 1 {
        return None;
    }
    let close = match rest[start..].chars().next()? {
        '{' => '}',
        '[' => ']',
        _ => return None,
    };
    Some(balanced(source, at + start + 1, |c, depth, _| {
        c == close && depth == 0
    }))
}

/// End of the group or paragraph that contains `at`.
fn group_end(source: &str, at: usize) -> usize {
    balanced(source, at, |c, depth, rest| {
        depth == 0 && (c == '}' || rest.starts_with("\n\n") || rest.starts_with("\r\n\r\n"))
    })
}

/// Walk braces, skipping escapes and comments, until `stop` or the end.
/// The position is after a closing delimiter and before anything else.
fn balanced(source: &str, mut at: usize, stop: impl Fn(char, usize, &str) -> bool) -> usize {
    let mut depth = 0usize;
    while let Some(c) = source[at..].chars().next() {
        if stop(c, depth, &source[at..]) {
            return if matches!(c, '}' | ']') { at + 1 } else { at };
        }
        at += c.len_utf8();
        match c {
            '{' => depth += 1,
            '}' => depth = depth.saturating_sub(1),
            '\\' => at += source[at..].chars().next().map_or(0, char::len_utf8),
            '%' => at += source[at..].find('\n').unwrap_or(source.len() - at),
            _ => {}
        }
    }
    source.len()
}

fn environment_end(source: &str, mut at: usize, name: &str, comments: bool) -> usize {
    let (open, shut) = (format!("\\begin{{{name}}}"), format!("\\end{{{name}}}"));
    let mut depth = 0;
    while let Some(c) = source[at..].chars().next() {
        let rest = &source[at..];
        if rest.starts_with(&shut) {
            at += shut.len();
            if depth == 0 {
                return at;
            }
            depth -= 1;
            continue;
        }
        if comments && rest.starts_with(&open) {
            depth += 1;
            at += open.len();
            continue;
        }
        at += c.len_utf8();
        if comments && c == '\\' {
            at += source[at..].chars().next().map_or(0, char::len_utf8);
        } else if comments && c == '%' {
            at += source[at..].find('\n').unwrap_or(source.len() - at);
        }
    }
    source.len()
}

/// Write an edited copy of the loaded files into `dest`. Originals are only read.
pub fn apply_to_copy(project: &Project, patches: &[Patch], dest: &Path) -> Result<(), String> {
    if patches.iter().any(|p| {
        p.text
            .contains(['\\', '{', '}', '$', '%', '&', '#', '_', '^', '~'])
    }) {
        return Err("replacement has TeX special characters".into());
    }
    let err = |e: std::io::Error| e.to_string();
    for part in &project.files {
        let target = dest.join(part);
        if let Some(parent) = target.parent() {
            fs::create_dir_all(parent).map_err(err)?;
        }
        let edited = crate::splice(
            &project.projection.parts[part],
            part,
            patches,
            str::to_owned,
        );
        let mut file = fs::File::create_new(&target).map_err(err)?;
        std::io::Write::write_all(&mut file, edited.as_bytes()).map_err(err)?;
    }
    Ok(())
}
