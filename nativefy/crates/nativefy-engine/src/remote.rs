//! The analyzer in a child process of the same program. Harper keeps its
//! dictionary until its process ends, so only an exit gives the memory back.
//!
//! The two talk over the child's stdin and stdout. Each message is a length
//! and that many bytes. The child gets no environment and opens nothing.

use std::io::{self, BufReader, Read, Write};
use std::ops::Range;
use std::process::{Child, ChildStdout, Command, Stdio};

use nativefy_core::{Category, Confidence, Document, Finding, Snapshot};

use crate::schedule::Config;
use crate::{Analyzer, Dialect, Rigor, Substitution};

/// The only argument of the child.
pub const ENGINE_ARGUMENT: &str = "--nativefy-engine";

/// Far above any block or list. A longer message means a broken peer.
const MAX_MESSAGE: usize = 256 * 1024 * 1024;

const CONFIGURE: u8 = 0;
const ANALYZE: u8 = 1;

const DIALECTS: [Dialect; 2] = [Dialect::American, Dialect::British];
const RIGORS: [Rigor; 3] = [Rigor::Conservative, Rigor::Balanced, Rigor::Strict];
const CATEGORIES: [Category; 6] = [
    Category::Mechanics,
    Category::Agreement,
    Category::VerbAndPhrase,
    Category::LexicalContext,
    Category::SentenceReview,
    Category::RegionalConsistency,
];
const CONFIDENCES: [Confidence; 3] = [
    Confidence::Tentative,
    Confidence::Probable,
    Confidence::High,
];

fn broken() -> io::Error {
    io::ErrorKind::InvalidData.into()
}

#[derive(Default)]
struct Writer(Vec<u8>);

impl Writer {
    fn number(&mut self, value: usize) {
        self.0.extend((value as u64).to_le_bytes());
    }

    fn text(&mut self, value: &str) {
        self.number(value.len());
        self.0.extend(value.as_bytes());
    }

    fn member<T: PartialEq>(&mut self, all: &[T], value: &T) {
        let at = all.iter().position(|one| one == value);
        self.0.push(at.expect("the tables are complete") as u8);
    }

    fn texts(&mut self, values: &[String]) {
        self.number(values.len());
        values.iter().for_each(|value| self.text(value));
    }

    fn range(&mut self, range: &Range<usize>) {
        self.number(range.start);
        self.number(range.end);
    }

    fn send(self, output: &mut impl Write) -> io::Result<()> {
        output.write_all(&(self.0.len() as u64).to_le_bytes())?;
        output.write_all(&self.0)?;
        output.flush()
    }
}

struct Reader<'a>(&'a [u8]);

impl<'a> Reader<'a> {
    fn bytes(&mut self, count: usize) -> io::Result<&'a [u8]> {
        let (taken, rest) = self.0.split_at_checked(count).ok_or_else(broken)?;
        self.0 = rest;
        Ok(taken)
    }

    fn byte(&mut self) -> io::Result<u8> {
        Ok(self.bytes(1)?[0])
    }

    fn number(&mut self) -> io::Result<usize> {
        let bytes = self.bytes(8)?.try_into().map_err(|_| broken())?;
        u64::from_le_bytes(bytes).try_into().map_err(|_| broken())
    }

    fn text(&mut self) -> io::Result<String> {
        let count = self.number()?;
        String::from_utf8(self.bytes(count)?.to_vec()).map_err(|_| broken())
    }

    fn member<T: Copy>(&mut self, all: &[T]) -> io::Result<T> {
        all.get(usize::from(self.byte()?))
            .copied()
            .ok_or_else(broken)
    }

    /// Nothing is reserved, since the count is not trusted.
    fn list<T>(&mut self, mut one: impl FnMut(&mut Self) -> io::Result<T>) -> io::Result<Vec<T>> {
        let count = self.number()?;
        let mut all = Vec::new();
        for _ in 0..count {
            all.push(one(self)?);
        }
        Ok(all)
    }

    fn range(&mut self) -> io::Result<Range<usize>> {
        Ok(self.number()?..self.number()?)
    }
}

/// `None` when the peer is gone.
fn receive(input: &mut impl Read) -> io::Result<Option<Vec<u8>>> {
    let mut size = [0; 8];
    match input.read_exact(&mut size) {
        Err(error) if error.kind() == io::ErrorKind::UnexpectedEof => return Ok(None),
        result => result?,
    }
    let size = usize::try_from(u64::from_le_bytes(size)).map_err(|_| broken())?;
    if size > MAX_MESSAGE {
        return Err(broken());
    }
    let mut message = vec![0; size];
    input.read_exact(&mut message)?;
    Ok(Some(message))
}

/// The child's whole life. It ends when the parent closes the pipe or exits.
pub fn serve(mut input: impl Read, mut output: impl Write) -> io::Result<()> {
    let mut analyzer = Analyzer::new(Dialect::default());
    while let Some(message) = receive(&mut input)? {
        let mut message = Reader(&message);
        match message.byte()? {
            CONFIGURE => read_config(&mut message)?.apply(&mut analyzer),
            ANALYZE => {
                let text = message.text()?;
                let prose = message.list(Reader::range)?;
                let snapshot = Document::new(text).snapshot();
                let found = analyzer.analyze(&snapshot, &prose);
                let mut answer = Writer::default();
                answer.number(found.len());
                found
                    .iter()
                    .for_each(|finding| write_finding(&mut answer, finding));
                answer.send(&mut output)?;
            }
            _ => return Err(broken()),
        }
    }
    Ok(())
}

fn write_config(config: &Config) -> Writer {
    let mut message = Writer(vec![CONFIGURE]);
    message.member(&DIALECTS, &config.dialect);
    message.member(&RIGORS, &config.rigor);
    message.texts(&config.terms);
    message.texts(&config.disabled);
    message.number(config.substitutions.len());
    for Substitution { from, to } in config.substitutions.iter() {
        message.text(from);
        message.text(to);
    }
    message.number(config.packs.len());
    config.packs.iter().for_each(|pack| message.text(pack));
    message
}

fn read_config(message: &mut Reader) -> io::Result<Config> {
    Ok(Config {
        dialect: message.member(&DIALECTS)?,
        rigor: message.member(&RIGORS)?,
        terms: message.list(Reader::text)?.into(),
        disabled: message.list(Reader::text)?.into(),
        substitutions: message
            .list(|message| {
                Ok(Substitution {
                    from: message.text()?,
                    to: message.text()?,
                })
            })?
            .into(),
        packs: message
            .list(|message| message.text().map(Into::into))?
            .into(),
    })
}

/// Without the document, since IDs mean nothing in another process.
fn write_finding(message: &mut Writer, finding: &Finding) {
    message.text(&finding.rule);
    message.text(&finding.rule_version);
    message.member(&CATEGORIES, &finding.category);
    message.member(&CONFIDENCES, &finding.confidence);
    message.text(&finding.explanation);
    message.range(&finding.range);
    message.texts(&finding.replacements);
    message.0.push(finding.manual_only.into());
}

/// `base` is where the text of the child starts in the snapshot. `None` for a
/// range that splits a character of the whole text.
fn read_finding(
    message: &mut Reader,
    snapshot: &Snapshot,
    base: usize,
) -> io::Result<Option<Finding>> {
    let rule = message.text()?;
    let rule_version = message.text()?;
    let category = message.member(&CATEGORIES)?;
    let confidence = message.member(&CONFIDENCES)?;
    let explanation = message.text()?;
    let range = message.range()?;
    let replacements = message.list(Reader::text)?;
    let manual_only = message.byte()? != 0;
    let moved = |offset: usize| offset.checked_add(base).ok_or_else(broken);
    let checked = snapshot.propose(moved(range.start)?..moved(range.end)?, "");
    Ok(checked.ok().map(|proposal| Finding {
        document: snapshot.document(),
        revision: snapshot.revision(),
        generation: snapshot.generation(),
        rule,
        rule_version,
        category,
        confidence,
        explanation,
        range: proposal.range,
        expected: proposal.expected,
        replacements,
        manual_only,
    }))
}

/// The parent's end. Dropping it ends the child.
pub(crate) struct Remote {
    child: Child,
    answers: BufReader<ChildStdout>,
}

impl Remote {
    pub fn start(mut command: Command, config: &Config) -> io::Result<Self> {
        let mut child = command
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()?;
        let answers = BufReader::new(child.stdout.take().expect("it is piped"));
        let mut remote = Self { child, answers };
        remote.send(write_config(config))?;
        Ok(remote)
    }

    fn send(&mut self, message: Writer) -> io::Result<()> {
        message.send(self.child.stdin.as_mut().expect("it is piped"))
    }

    pub fn configure(&mut self, config: &Config) -> io::Result<()> {
        self.send(write_config(config))
    }

    pub fn analyze(
        &mut self,
        snapshot: &Snapshot,
        prose: &[Range<usize>],
    ) -> io::Result<Vec<Finding>> {
        let (Some(first), Some(last)) = (prose.first(), prose.last()) else {
            return Ok(Vec::new());
        };
        let base = first.start;
        let mut message = Writer(vec![ANALYZE]);
        message.text(&snapshot.text()[base..last.end]);
        message.number(prose.len());
        for part in prose {
            message.range(&(part.start - base..part.end - base));
        }
        self.send(message)?;
        let answer = receive(&mut self.answers)?.ok_or(io::ErrorKind::UnexpectedEof)?;
        let mut answer = Reader(&answer);
        let found = answer.list(|answer| read_finding(answer, snapshot, base))?;
        Ok(found.into_iter().flatten().collect())
    }
}

impl Drop for Remote {
    /// It holds nothing worth saving, and it may hang.
    fn drop(&mut self) {
        _ = self.child.kill();
        _ = self.child.wait();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn config() -> Config {
        Config {
            dialect: Dialect::British,
            terms: ["pH".to_owned(), "β-catenin".into()].into(),
            rigor: Rigor::Strict,
            disabled: ["AnA".to_owned()].into(),
            substitutions: [Substitution {
                from: "wt".into(),
                to: String::new(),
            }]
            .into(),
            packs: ["kinase\nplasmid\n".into(), "taxon\n".into()].into(),
        }
    }

    #[test]
    fn a_config_survives_the_trip() {
        let sent = write_config(&config());
        let mut message = Reader(&sent.0[1..]);
        assert_eq!(read_config(&mut message).unwrap(), config());
        assert!(message.0.is_empty());
    }

    #[test]
    fn a_cut_or_oversized_message_is_an_error() {
        let sent = write_config(&config());
        for end in 1..sent.0.len() {
            assert!(read_config(&mut Reader(&sent.0[1..end])).is_err(), "{end}");
        }
        let endless = [u64::MAX.to_le_bytes(), u64::MAX.to_le_bytes()].concat();
        assert!(receive(&mut endless.as_slice()).is_err());
        assert!(Reader(&endless).list(Reader::text).is_err());
        assert!(
            serve(
                [1u64.to_le_bytes().as_slice(), &[9]].concat().as_slice(),
                Vec::new()
            )
            .is_err()
        );
        assert!(serve(io::empty(), Vec::new()).is_ok());
    }
}
