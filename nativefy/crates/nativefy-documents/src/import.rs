//! Quick Import: the prose of a file as plain text. The source is only read.
//! See docs/DOCUMENT_HANDLING.md.

mod docx;
mod markdown;
mod odt;
mod package;
mod tex;

use std::collections::BTreeMap;
use std::error::Error;
use std::fmt;
use std::fs::File;
use std::io;
use std::path::{Path, PathBuf};

use crate::save::resolve;
use crate::{Kind, MAX_BYTES, OpenError, SaveError, SaveFailure, is_fuse, is_separator};

/// What the text does not show.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum LeftOut {
    Images,
    /// Charts, drawings and embedded files.
    Objects,
    Comments,
    /// Tracked deletions.
    Deletions,
    HiddenText,
    HeadersAndFooters,
    Symbols,
    Code,
    /// Linked files that are missing, outside the folder or refused.
    Files,
    /// Commands whose text is not known without running TeX.
    Commands,
    /// Shown as `[math]`.
    Formulas,
    /// Shown as `[cite]`.
    Citations,
    /// Shown as `[ref]`.
    References,
}

impl LeftOut {
    fn name(self) -> &'static str {
        match self {
            Self::Images => "images",
            Self::Objects => "drawings or objects",
            Self::Comments => "comments",
            Self::Deletions => "tracked deletions",
            Self::HiddenText => "hidden passages",
            Self::HeadersAndFooters => "headers or footers",
            Self::Symbols => "symbols",
            Self::Code => "code passages",
            Self::Files => "linked files",
            Self::Commands => "TeX commands",
            Self::Formulas => "formulas shown as [math]",
            Self::Citations => "citations shown as [cite]",
            Self::References => "references shown as [ref]",
        }
    }
}

#[derive(Clone, Debug)]
pub struct Import {
    pub text: String,
    pub origin: Origin,
    pub left_out: BTreeMap<LeftOut, usize>,
    /// Tracked insertions are in the text as if accepted.
    pub insertions: bool,
}

impl Import {
    /// What the user should know, in one line for each fact.
    pub fn summary(&self) -> String {
        let mut lines = vec![
            "Imported as plain text, without formatting. The original stays as it is.".to_owned(),
        ];
        if !self.left_out.is_empty() {
            let parts: Vec<String> = self
                .left_out
                .iter()
                .map(|(what, count)| format!("{}: {count}", what.name()))
                .collect();
            lines.push(format!("Left out: {}.", parts.join("; ")));
        }
        if self.insertions {
            lines.push("Tracked insertions are shown as if accepted.".into());
        }
        lines.join("\n")
    }
}

/// The files that were read. The imported text is never written to them.
#[derive(Clone, Debug)]
pub struct Origin {
    /// Links are resolved. The first is the chosen one.
    files: Vec<(PathBuf, Option<(u64, u64)>)>,
}

impl Origin {
    fn new(path: PathBuf, file: &File) -> io::Result<Self> {
        let files = vec![(path, identity(file)?)];
        Ok(Self { files })
    }

    pub fn path(&self) -> &Path {
        &self.files[0].0
    }

    /// Refuses a target that is one of the files, by any name.
    pub fn protect(&self, target: &Path) -> Result<(), SaveError> {
        let target = resolve(target)?;
        let found = match crate::open_regular(&target) {
            Ok((file, _)) => identity(&file).ok().flatten(),
            Err(_) => None,
        };
        let same = self
            .files
            .iter()
            .any(|(path, id)| *path == target || (id.is_some() && *id == found));
        if same {
            return Err(SaveFailure::Original.into());
        }
        Ok(())
    }
}

/// Device and inode, as in `Disk`.
fn identity(file: &File) -> io::Result<Option<(u64, u64)>> {
    use std::os::unix::fs::MetadataExt;
    let metadata = file.metadata()?;
    Ok((!is_fuse(file)).then(|| (metadata.dev(), metadata.ino())))
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ImportError {
    Open(OpenError),
    /// An encrypted package, or a format before 2007.
    Encrypted,
    /// Not a package, or a part is missing or malformed.
    Damaged,
    /// Beyond a limit of size, count or nesting.
    TooLarge,
    /// Nothing to check in it.
    Empty,
}

impl fmt::Display for ImportError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Open(error) => error.fmt(f),
            Self::Encrypted => f.write_str(
                "The document has a password or an old format, such as .doc. \
                 Save it as .docx without a password in another program.",
            ),
            Self::Damaged => f.write_str(
                "The document cannot be read. It is damaged or not what its name says. \
                 Nothing was changed.",
            ),
            Self::TooLarge => f.write_str("The document is too large for Nativefy."),
            Self::Empty => f.write_str("The document has no text to check."),
        }
    }
}

impl Error for ImportError {}

impl From<OpenError> for ImportError {
    fn from(error: OpenError) -> Self {
        Self::Open(error)
    }
}

impl From<io::Error> for ImportError {
    fn from(error: io::Error) -> Self {
        Self::Open(error.into())
    }
}

enum Format {
    Text,
    Markdown,
    Docx,
    Odt,
    Tex,
}

fn format(path: &Path) -> Format {
    let extension = path.extension().and_then(|e| e.to_str()).unwrap_or("");
    match extension.to_ascii_lowercase().as_str() {
        // An old or renamed file gets a clear answer from the DOCX reader.
        "docx" | "docm" | "dotx" | "dotm" | "doc" => Format::Docx,
        "odt" | "ott" => Format::Odt,
        "tex" | "latex" => Format::Tex,
        _ if Kind::of(path) == Kind::Markdown => Format::Markdown,
        _ => Format::Text,
    }
}

/// Files that can be imported but not edited in place.
pub fn is_import_only(path: &Path) -> bool {
    matches!(format(path), Format::Docx | Format::Odt)
}

/// Reads the prose of a file. A link is followed once, here.
pub fn import(path: &Path) -> Result<Import, ImportError> {
    let path = path.canonicalize()?;
    // Checked first, so that no device or pipe is ever opened.
    if !path.symlink_metadata()?.is_file() {
        return Err(OpenError::NotAFile.into());
    }
    let (file, metadata) = crate::open_regular(&path)?;
    if !metadata.is_file() {
        return Err(OpenError::NotAFile.into());
    }
    let mut origin = Origin::new(path.clone(), &file)?;
    let mut prose = Prose::default();
    match format(&path) {
        Format::Docx => docx::read(file, &mut prose)?,
        Format::Odt => odt::read(file, &mut prose)?,
        Format::Tex => tex::read(&path, &mut origin, &mut prose)?,
        Format::Markdown => markdown::read(&crate::open(&path)?.1, &mut prose),
        Format::Text => {}
    }
    // A text file is kept as it is.
    let text = match format(&path) {
        Format::Text => crate::open(&path)?.1,
        _ => prose.finish(),
    };
    if text.len() > MAX_BYTES {
        return Err(ImportError::TooLarge);
    }
    if text.trim().is_empty() {
        return Err(ImportError::Empty);
    }
    Ok(Import {
        text,
        origin,
        left_out: prose.left_out,
        insertions: prose.insertions,
    })
}

/// The text on its way. Paragraphs are apart by a blank line, so no check
/// reads across them.
#[derive(Default)]
struct Prose {
    text: String,
    /// Footnotes and endnotes. They follow the text.
    notes: String,
    left_out: BTreeMap<LeftOut, usize>,
    insertions: bool,
}

impl Prose {
    fn leave_out(&mut self, what: LeftOut) {
        *self.left_out.entry(what).or_default() += 1;
    }

    /// As it is, except what the editor cannot hold.
    fn push(&mut self, text: &str) {
        self.text.extend(text.chars().map(|c| match c {
            '\r' => '\n',
            c if is_separator(c) || c == '\0' => ' ',
            c => c,
        }));
    }

    /// With runs of white space as one blank, and none after a break.
    fn push_collapsed(&mut self, text: &str) {
        for c in text.chars() {
            if !matches!(c, ' ' | '\t' | '\n' | '\r') {
                self.push(c.encode_utf8(&mut [0; 4]));
            } else if !self.text.is_empty() && !self.text.ends_with([' ', '\n', '\t']) {
                self.text.push(' ');
            }
        }
    }

    fn trim(&mut self) {
        let end = self.text.trim_end_matches([' ', '\t']).len();
        self.text.truncate(end);
    }

    fn line(&mut self) {
        self.trim();
        if !self.text.is_empty() && !self.text.ends_with("\n\n") {
            self.text.push('\n');
        }
    }

    fn paragraph(&mut self) {
        let end = self.text.trim_end().len();
        self.text.truncate(end);
        if !self.text.is_empty() {
            self.text.push_str("\n\n");
        }
    }

    /// Sends what `write` adds to the notes.
    fn note(&mut self, write: impl FnOnce(&mut Self)) {
        std::mem::swap(&mut self.text, &mut self.notes);
        self.paragraph();
        let start = self.text.len();
        write(self);
        // Word puts a blank after the number.
        let blanks = self.text[start..].len() - self.text[start..].trim_start().len();
        self.text.drain(start..start + blanks);
        self.paragraph();
        std::mem::swap(&mut self.text, &mut self.notes);
    }

    fn finish(&mut self) -> String {
        if !self.notes.is_empty() {
            self.paragraph();
            let notes = std::mem::take(&mut self.notes);
            self.text.push_str(&notes);
        }
        let mut text = std::mem::take(&mut self.text);
        text.truncate(text.trim_end().len());
        text.push('\n');
        text
    }
}
