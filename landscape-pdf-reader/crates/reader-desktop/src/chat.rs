//! Conversations about documents. Nothing is sent before `State::send_question`,
//! and it sends exactly what the panel showed.

use std::collections::{BTreeMap, BTreeSet, HashMap, VecDeque};
use std::fs;
use std::ops::Range;
use std::path::PathBuf;
use std::sync::mpsc::{Sender, channel};
use std::thread;

use reader_core::chat::{
    CUSTOM, LOCAL_LIMIT, Message, PROVIDERS, PageText, Pages, Provider, REMOTE_LIMIT, Role,
    base_url, cited, custom_account, find_passages, is_local, rules, sources, split,
};
use reader_core::protocol::{Glyph, ToWorker};
use reader_core::selection::{self, Selection};
use reader_core::services::{
    Account, ApiKey, End, Endpoint, FromServices, KeyStatus, RequestId, ToServices,
};
use reader_core::workspace::Effect;
use reader_core::{DocumentId, Revision, SubtabId, ViewerId};
use reader_services::UnboundedSender;
use serde::{Deserialize, Serialize};

use crate::state::{Field, State, page_label};

/// Pages asked for at a time, so that a selection does not wait for a book.
const READING: usize = 4;
/// Characters of earlier questions and answers in one request.
const HISTORY: usize = 40_000;
/// The translator counts its requests from 1.
const FIRST_REQUEST: u64 = 1 << 32;
pub const SUMMARY: &str = "Summarize this document.";

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Scope {
    Selection,
    Page,
    #[default]
    Document,
}

/// The text that a question was about.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Covers {
    Selection(SubtabId, Selection),
    Page(u32),
    Document,
}

impl Covers {
    fn holds(self, other: Covers) -> bool {
        match (self, other) {
            (Covers::Document, _) => true,
            (Covers::Page(page), Covers::Selection(_, selected)) => {
                selected.pages() == (page..=page)
            }
            _ => self == other,
        }
    }
}

/// A selected text that **Ask AI** captured.
#[derive(Clone, Debug, PartialEq)]
pub struct Focus {
    pub subtab: SubtabId,
    pub selection: Selection,
    pub text: String,
}

#[derive(Debug, PartialEq)]
pub enum Progress {
    Running(RequestId),
    Done(End),
    Stopped,
    Failed(String),
}

pub struct Exchange {
    pub question: String,
    covers: Covers,
    /// The pages that the model knows from this request.
    pub pages: BTreeSet<u32>,
    pub endpoint: Endpoint,
    pub answer: String,
    pub progress: Progress,
    /// Requests that are not answered yet. The first one is open or failed.
    waiting: VecDeque<Vec<Message>>,
    /// Summaries of the parts, while a long document is summarized.
    partial: Vec<String>,
    pub parts: usize,
}

impl Exchange {
    /// The number of the part being summarized.
    pub fn part(&self) -> Option<usize> {
        let part = self.partial.len() + 1;
        (self.parts > 0 && part <= self.parts).then_some(part)
    }
}

/// What a click on Send sends.
#[derive(Clone, Debug, PartialEq)]
pub struct Outgoing {
    question: String,
    covers: Covers,
    pub endpoint: Endpoint,
    pub requests: Vec<Vec<Message>>,
    /// The pages whose text goes along.
    pub pages: BTreeSet<u32>,
    /// The pages that earlier answers cite.
    known: BTreeSet<u32>,
    /// A summary of these many parts. Another request joins them.
    pub parts: usize,
    /// Earlier questions that go along, and those outside the scope that do not.
    pub earlier: usize,
    pub left_out: usize,
    /// Only the best passages fit.
    pub passages: bool,
    pub without_text: Vec<u32>,
}

impl Outgoing {
    pub fn selection_only(&self) -> bool {
        matches!(self.covers, Covers::Selection(..))
    }

    pub fn characters(&self) -> usize {
        let all = self.requests.iter().flatten();
        all.map(|message| message.text.chars().count()).sum()
    }
}

/// Everything that `Outgoing` depends on.
#[derive(Clone, PartialEq)]
struct Inputs {
    question: String,
    covers: Option<Covers>,
    focus: Option<(SubtabId, Selection)>,
    endpoint: Result<Endpoint, String>,
    read: usize,
    finished: usize,
    include_all: bool,
    summary: bool,
}

#[derive(Default)]
pub struct Conversation {
    pub scope: Scope,
    pub focus: Option<Focus>,
    pub question: String,
    /// The question asks for a summary of all the text.
    pub summary: bool,
    /// Sends earlier questions outside the scope too.
    pub include_all: bool,
    pub exchanges: Vec<Exchange>,
    prepared: Option<(Inputs, Result<Outgoing, String>)>,
}

impl Conversation {
    pub fn running(&self) -> bool {
        let last = self.exchanges.last();
        last.is_some_and(|last| matches!(last.progress, Progress::Running(_)))
    }
}

/// The text of a document, as far as it was read.
#[derive(Default)]
struct Texts {
    revision: Option<Revision>,
    pages: BTreeMap<u32, PageText>,
    open: BTreeSet<u32>,
    /// The pages that the question needs.
    wanted: Range<u32>,
}

#[derive(Clone, Default, Serialize, Deserialize)]
#[serde(default)]
struct Settings {
    provider: String,
    /// The model for each provider.
    models: BTreeMap<String, String>,
    /// The address of the custom provider.
    address: String,
}

#[derive(Debug, PartialEq)]
pub enum Check {
    Testing(RequestId),
    Listing(RequestId),
    Good(String),
    Failed(String),
}

pub struct Chat {
    sender: UnboundedSender<ToServices>,
    settings: Settings,
    /// Writes the settings on its own thread.
    writer: Option<Sender<String>>,
    pub keys: HashMap<Account, Option<KeyStatus>>,
    pub models: HashMap<String, Vec<String>>,
    pub check: Option<Check>,
    /// The form for the service is shown.
    pub editing: bool,
    /// The section must open.
    pub reveal: bool,
    pub conversations: BTreeMap<DocumentId, Conversation>,
    texts: HashMap<DocumentId, Texts>,
    requests: u64,
}

impl Chat {
    pub fn new(sender: UnboundedSender<ToServices>) -> Self {
        Self {
            sender,
            settings: Settings::default(),
            writer: None,
            keys: HashMap::new(),
            models: HashMap::new(),
            check: None,
            editing: false,
            reveal: false,
            conversations: BTreeMap::new(),
            texts: HashMap::new(),
            requests: FIRST_REQUEST,
        }
    }

    /// Reads the settings and keeps later changes there. They hold no key.
    pub fn keep_settings(&mut self, path: PathBuf) {
        if let Ok(text) = fs::read_to_string(&path) {
            self.settings = serde_json::from_str(&text).unwrap_or_default();
        }
        let (writer, changes) = channel::<String>();
        self.writer = Some(writer);
        thread::spawn(move || {
            for text in changes {
                let new = path.with_extension("new");
                let folder = path.parent().map_or(Ok(()), fs::create_dir_all);
                let written = folder.and_then(|()| fs::write(&new, text));
                if let Err(error) = written.and_then(|()| fs::rename(&new, &path)) {
                    eprintln!("The settings were not saved: {error}");
                }
            }
        });
    }

    fn save(&self) {
        if let (Some(writer), Ok(text)) =
            (&self.writer, serde_json::to_string_pretty(&self.settings))
        {
            let _ = writer.send(text);
        }
    }

    pub fn provider_index(&self) -> usize {
        let id = &self.settings.provider;
        PROVIDERS.iter().position(|p| p.id == id).unwrap_or(0)
    }

    pub fn provider(&self) -> &'static Provider {
        &PROVIDERS[self.provider_index()]
    }

    pub fn model(&self) -> &str {
        let provider = self.provider();
        let model = self.settings.models.get(provider.id);
        model.map_or(provider.model, String::as_str)
    }

    pub fn address(&self) -> &str {
        match self.provider().base {
            "" => &self.settings.address,
            base => base,
        }
    }

    pub fn set_provider(&mut self, index: usize) {
        self.settings.provider = PROVIDERS[index].id.into();
        self.check = None;
        self.save();
    }

    pub fn set_model(&mut self, model: &str) {
        let id = self.provider().id.to_owned();
        self.settings.models.insert(id, model.trim().into());
        self.check = None;
        self.save();
    }

    pub fn set_address(&mut self, address: &str) {
        self.settings.address = address.trim().into();
        self.check = None;
        self.save();
    }

    /// Where questions go. The error says what is missing. A list of models needs
    /// no model yet.
    fn service(&self) -> Result<Endpoint, String> {
        let provider = self.provider();
        let base = base_url(self.address()).map_err(|error| match self.address() {
            "" => "Enter the address of the service.".to_owned(),
            _ => error.to_owned(),
        })?;
        let custom = self.provider_index() == CUSTOM;
        Ok(Endpoint {
            name: match base.split_once("://") {
                Some((_, rest)) if custom => rest.split('/').next().unwrap_or(rest).into(),
                _ => provider.name.into(),
            },
            account: Account(match custom {
                true => custom_account(&base),
                false => provider.id.into(),
            }),
            base,
            model: self.model().into(),
            needs_key: provider.needs_key,
        })
    }

    pub fn endpoint(&self) -> Result<Endpoint, String> {
        let endpoint = self.service()?;
        if endpoint.model.is_empty() {
            return Err(format!("Choose a model of {}.", endpoint.name));
        }
        Ok(endpoint)
    }

    pub fn account(&self) -> Option<Account> {
        Some(self.service().ok()?.account)
    }

    /// `None` while the password store is asked.
    pub fn key(&self) -> Option<&KeyStatus> {
        self.keys.get(&self.account()?)?.as_ref()
    }

    pub fn has_key(&self) -> bool {
        matches!(
            self.key(),
            Some(KeyStatus::Saved | KeyStatus::SessionOnly(_))
        )
    }

    /// Asks the password store once for the key of the current service.
    pub fn look_for_key(&mut self) {
        if let Some(account) = self.account()
            && !self.keys.contains_key(&account)
        {
            self.keys.insert(account.clone(), None);
            let _ = self.sender.send(ToServices::CheckKey(account));
        }
    }

    /// Asks again after the password store was locked.
    pub fn look_again(&mut self) {
        if let Some(account) = self.account() {
            self.keys.remove(&account);
        }
    }

    pub fn set_key(&mut self, account: Account, key: ApiKey, remember: bool) {
        self.keys.insert(account.clone(), None);
        self.check = None;
        let _ = self.sender.send(ToServices::SetKey {
            account,
            key,
            remember,
        });
    }

    pub fn remove_key(&mut self, account: Account) {
        self.keys.insert(account.clone(), None);
        let _ = self.sender.send(ToServices::RemoveKey(account));
    }

    fn next_request(&mut self) -> RequestId {
        self.requests += 1;
        RequestId(self.requests)
    }

    /// Asks for a word. No text of a document goes along.
    pub fn test(&mut self) {
        let endpoint = match self.endpoint() {
            Ok(endpoint) => endpoint,
            Err(error) => {
                self.check = Some(Check::Failed(error));
                return;
            }
        };
        let request = self.next_request();
        self.check = Some(Check::Testing(request));
        let _ = self.sender.send(ToServices::Chat {
            request,
            endpoint,
            messages: vec![Message {
                role: Role::User,
                text: "Answer with the word OK.".into(),
            }],
        });
    }

    pub fn list_models(&mut self) {
        match self.service() {
            Ok(endpoint) => {
                let request = self.next_request();
                self.check = Some(Check::Listing(request));
                let _ = self.sender.send(ToServices::Models { request, endpoint });
            }
            Err(error) => self.check = Some(Check::Failed(error)),
        }
    }

    pub fn close(&mut self, document: DocumentId) {
        self.stop(document);
        self.conversations.remove(&document);
        self.texts.remove(&document);
    }

    pub fn stop(&mut self, document: DocumentId) {
        let Some(conversation) = self.conversations.get_mut(&document) else {
            return;
        };
        if let Some(last) = conversation.exchanges.last_mut()
            && let Progress::Running(request) = last.progress
        {
            last.progress = Progress::Stopped;
            let _ = self.sender.send(ToServices::Cancel(request));
        }
    }

    /// Sends the first waiting request of the last question.
    fn ask_next(&mut self, document: DocumentId) {
        let request = self.next_request();
        let Some(last) = self
            .conversations
            .get_mut(&document)
            .and_then(|conversation| conversation.exchanges.last_mut())
        else {
            return;
        };
        let Some(messages) = last.waiting.front().cloned() else {
            return;
        };
        last.answer.clear();
        let sent = self.sender.send(ToServices::Chat {
            request,
            endpoint: last.endpoint.clone(),
            messages,
        });
        last.progress = match sent {
            Ok(()) => Progress::Running(request),
            Err(_) => Progress::Failed("The chat stopped working. Restart the reader.".into()),
        };
    }

    pub fn send(&mut self, document: DocumentId) {
        let Some(conversation) = self.conversations.get_mut(&document) else {
            return;
        };
        if conversation.running() {
            return;
        }
        let Some((_, Ok(outgoing))) = conversation.prepared.take() else {
            return;
        };
        conversation.question.clear();
        conversation.summary = false;
        conversation.exchanges.push(Exchange {
            question: outgoing.question,
            covers: outgoing.covers,
            pages: &outgoing.pages | &outgoing.known,
            endpoint: outgoing.endpoint,
            answer: String::new(),
            progress: Progress::Stopped,
            waiting: outgoing.requests.into(),
            partial: Vec::new(),
            parts: outgoing.parts,
        });
        self.ask_next(document);
    }

    /// Sends the last question again, to the same service. A summary goes on with
    /// the part that failed.
    pub fn retry(&mut self, document: DocumentId) {
        let conversation = self.conversations.get(&document);
        if conversation.is_some_and(|conversation| !conversation.running()) {
            self.ask_next(document);
        }
    }

    /// Returns whether the answer was for a chat.
    pub fn receive(&mut self, message: FromServices) -> bool {
        let request = match &message {
            FromServices::Key(account, status) => {
                self.keys.insert(account.clone(), Some(status.clone()));
                return true;
            }
            FromServices::ChatText { request, .. }
            | FromServices::ChatDone { request, .. }
            | FromServices::ChatFailed { request, .. }
            | FromServices::Models { request, .. } => *request,
            _ => return false,
        };
        if let Some(Check::Testing(open) | Check::Listing(open)) = &self.check
            && *open == request
        {
            self.checked(message);
            return true;
        }
        let running = |conversation: &&mut Conversation| {
            let last = conversation.exchanges.last();
            last.is_some_and(|last| last.progress == Progress::Running(request))
        };
        let mut conversations = self.conversations.iter_mut();
        let found = conversations.find(|(_, conversation)| running(conversation));
        // Answers that were on the way when the reader stopped them are dropped.
        let Some((document, conversation)) = found else {
            return true;
        };
        let document = *document;
        let Some(last) = conversation.exchanges.last_mut() else {
            return true;
        };
        match message {
            FromServices::ChatText { text, .. } => last.answer += &text,
            FromServices::ChatFailed {
                message, needs_key, ..
            } => {
                last.progress = Progress::Failed(message);
                self.editing |= needs_key;
            }
            FromServices::ChatDone { end, .. } => {
                if last.answer.trim().is_empty() {
                    let name = &last.endpoint.name;
                    last.progress = Progress::Failed(format!("{name} sent an empty answer."));
                    return true;
                }
                last.waiting.pop_front();
                if last.parts > last.partial.len() {
                    last.partial.push(std::mem::take(&mut last.answer));
                    if last.waiting.is_empty() {
                        let join = joined(&last.question, &last.partial);
                        last.waiting.push_back(join);
                    }
                    self.ask_next(document);
                } else {
                    last.progress = Progress::Done(end);
                    last.partial.clear();
                    last.parts = 0;
                }
            }
            _ => {}
        }
        true
    }

    fn checked(&mut self, message: FromServices) {
        self.check = match message {
            FromServices::ChatText { .. } => return,
            FromServices::ChatDone { .. } => Some(Check::Good("The connection works.".into())),
            FromServices::ChatFailed { message, .. } => Some(Check::Failed(message)),
            FromServices::Models { models, .. } => {
                let text = match models.len() {
                    0 => "The service lists no model.".into(),
                    count => format!("{count} models. Choose one from the list."),
                };
                self.models.insert(self.provider().id.into(), models);
                Some(Check::Good(text))
            }
            _ => return,
        };
    }
}

/// The last request of a summary.
fn joined(question: &str, partial: &[String]) -> Vec<Message> {
    let mut text = String::from(
        "These are summaries of consecutive parts of one PDF, with citations of its pages.\n\n",
    );
    for (index, part) in partial.iter().enumerate() {
        text += &format!("Part {}:\n{}\n\n", index + 1, part.trim());
    }
    text += &format!(
        "Join them into one answer to this request. Keep the citations [p. N].\n\n{question}"
    );
    vec![
        rules(),
        Message {
            role: Role::User,
            text,
        },
    ]
}

impl State {
    /// The document and subtab that the panel talks about.
    fn chat_view(&self, viewer: Option<ViewerId>) -> Option<(DocumentId, u32)> {
        let (subtab, _) = self.workspace.view(viewer?)?;
        Some((subtab.document, subtab.anchor.page))
    }

    /// Puts the selected text into the composer.
    pub fn ask_ai(&mut self) -> Vec<Effect> {
        let Some(excerpt) = self.excerpt.as_ref().filter(|excerpt| excerpt.complete) else {
            return Vec::new();
        };
        let conversation = self.chat.conversations.entry(excerpt.document).or_default();
        conversation.focus = Some(Focus {
            subtab: excerpt.subtab,
            selection: excerpt.selection,
            text: excerpt.text.clone(),
        });
        conversation.scope = Scope::Selection;
        conversation.summary = false;
        self.chat.reveal = true;
        self.focus_field = Some(Field::Question);
        vec![Effect::RepaintPanel]
    }

    pub fn chat_page_label(&self, document: DocumentId, page: u32) -> String {
        let shown = self.workspace.documents.get(&document);
        shown.map_or_else(String::new, |shown| page_label(shown, page))
    }

    /// Prepares what Send would send, and asks for the text that is missing.
    pub fn prepare_question(&mut self, viewer: Option<ViewerId>) {
        let Some((id, current)) = self.chat_view(viewer) else {
            return;
        };
        let Some(document) = self.workspace.documents.get(&id) else {
            return;
        };
        let (revision, count) = (document.revision, document.pages.len() as u32);
        let texts = self.chat.texts.entry(id).or_default();
        if texts.revision != Some(revision) {
            *texts = Texts {
                revision: Some(revision),
                ..Texts::default()
            };
        }
        let conversation = self.chat.conversations.entry(id).or_default();
        let wanted = match conversation.scope {
            Scope::Selection => 0..0,
            Scope::Page => current..(current + 1).min(count),
            Scope::Document => 0..count,
        };
        // Only while the reader writes, because reading a book takes a while.
        texts.wanted = match conversation.question.trim() {
            "" => 0..0,
            _ => wanted.clone(),
        };
        self.read_more(id);
        let endpoint = self.chat.endpoint();
        let Some(conversation) = self.chat.conversations.get(&id) else {
            return;
        };
        let texts = &self.chat.texts[&id];
        let focus = conversation.focus.as_ref();
        let inputs = Inputs {
            question: conversation.question.clone(),
            covers: match conversation.scope {
                Scope::Selection => focus.map(|f| Covers::Selection(f.subtab, f.selection)),
                Scope::Page => Some(Covers::Page(current)),
                Scope::Document => Some(Covers::Document),
            },
            focus: focus.map(|focus| (focus.subtab, focus.selection)),
            endpoint,
            read: wanted
                .clone()
                .filter(|p| texts.pages.contains_key(p))
                .count(),
            finished: conversation.exchanges.len() + usize::from(conversation.running()),
            include_all: conversation.include_all,
            summary: conversation.summary,
        };
        let same = |(before, _): &(Inputs, _)| *before == inputs;
        if conversation.prepared.as_ref().is_some_and(same) {
            return;
        }
        let complete = inputs.read == wanted.len();
        let result = if complete || inputs.question.trim().is_empty() {
            self.outgoing(id, conversation, &texts.pages, &inputs, wanted)
        } else {
            Err(format!("Reading page {} of {count}...", inputs.read + 1))
        };
        if let Some(conversation) = self.chat.conversations.get_mut(&id) {
            conversation.prepared = Some((inputs, result));
        }
    }

    /// What Send would send. The error says why it cannot.
    pub fn prepared(&self, document: DocumentId) -> Option<&Result<Outgoing, String>> {
        let conversation = self.chat.conversations.get(&document)?;
        Some(&conversation.prepared.as_ref()?.1)
    }

    fn outgoing(
        &self,
        id: DocumentId,
        conversation: &Conversation,
        texts: &BTreeMap<u32, PageText>,
        inputs: &Inputs,
        wanted: Range<u32>,
    ) -> Result<Outgoing, String> {
        let endpoint = inputs.endpoint.clone()?;
        let covers = inputs
            .covers
            .ok_or("Select text in the page and click Ask AI.")?;
        let question = inputs.question.trim();
        if question.is_empty() {
            return Err(String::new());
        }
        let limit = match is_local(&endpoint.base) {
            true => LOCAL_LIMIT,
            false => REMOTE_LIMIT,
        };
        let selected = conversation.focus.as_ref();
        let selected = selected.filter(|_| conversation.scope != Scope::Page);
        if selected.is_some_and(|focus| focus.text.chars().count() > limit) {
            return Err("The selected text is too long.".into());
        }

        let empty = |page: &u32| {
            texts
                .get(page)
                .is_none_or(|page| page.text.trim().is_empty())
        };
        let without_text: Vec<u32> = wanted.clone().filter(empty).collect();
        let characters: usize = texts
            .range(wanted.clone())
            .map(|(_, page)| page.text.chars().count())
            .sum();
        let too_long = characters > limit;
        let summary = conversation.summary && conversation.scope == Scope::Document;
        let selected_text = selected.map_or("", |focus| &focus.text);
        let mut pages = if too_long && !summary {
            find_passages(texts, &format!("{question} {selected_text}"), limit)
        } else {
            let pages = texts.range(wanted.clone());
            let pages = pages.map(|(page, text)| (*page, text.text.clone()));
            pages.collect()
        };
        pages.retain(|_, text| !text.trim().is_empty());
        if conversation.scope != Scope::Selection && without_text.len() == wanted.len() {
            return Err("There is no text here to send. It may be a scanned document.".into());
        }

        let user = |text| Message {
            role: Role::User,
            text,
        };
        let label = |page| self.chat_page_label(id, page);
        let mut outgoing = Outgoing {
            question: question.into(),
            covers,
            endpoint,
            requests: Vec::new(),
            pages: pages.keys().copied().collect(),
            known: BTreeSet::new(),
            parts: 0,
            earlier: 0,
            left_out: 0,
            passages: false,
            without_text,
        };
        if too_long && summary {
            let parts = split(&pages, limit);
            let count = parts.len();
            outgoing.parts = count;
            outgoing.requests = (1..)
                .zip(parts)
                .map(|(number, part)| {
                    let text = format!(
                        "{}\nThis is part {number} of {count} of the PDF. Summarize this part for \
                         the request below. Another step will join the parts.\n\n{question}",
                        sources(&part, label)
                    );
                    vec![rules(), user(text)]
                })
                .collect();
            return Ok(outgoing);
        }
        if too_long {
            outgoing.passages = true;
            if pages.is_empty() && selected.is_none() {
                return Err(
                    "No passage has the words of the question. Use words of the document, in its \
                     language."
                        .into(),
                );
            }
        }

        let mut text = sources(&pages, label);
        if let Some(focus) = selected {
            let range = focus.selection.pages();
            outgoing.pages.extend(range.clone());
            let shown = Pages::from([(*range.start(), focus.text.clone())]);
            if range.start() == range.end() {
                text += "The reader selected this passage:\n";
            } else {
                text += &format!(
                    "The reader selected this passage. It goes on to page number {}:\n",
                    range.end() + 1
                );
            }
            text += &sources(&shown, label);
        }
        text += &format!("\nQuestion: {question}");

        let mut messages = vec![rules()];
        let mut earlier = Vec::new();
        let mut free = HISTORY.min(limit);
        for exchange in conversation.exchanges.iter().rev() {
            if !matches!(exchange.progress, Progress::Done(_)) {
                continue;
            }
            if !conversation.include_all && !covers.holds(exchange.covers) {
                outgoing.left_out += 1;
                continue;
            }
            let size = exchange.question.chars().count() + exchange.answer.chars().count();
            if size > free {
                break;
            }
            free -= size;
            earlier.push(exchange);
        }
        outgoing.earlier = earlier.len();
        for exchange in earlier.into_iter().rev() {
            outgoing.known.extend(cited(&exchange.answer));
            messages.push(user(exchange.question.clone()));
            messages.push(Message {
                role: Role::Assistant,
                text: exchange.answer.clone(),
            });
        }
        messages.push(user(text));
        outgoing.requests = vec![messages];
        Ok(outgoing)
    }

    fn read_more(&mut self, document: DocumentId) {
        let Some(texts) = self.chat.texts.get_mut(&document) else {
            return;
        };
        let Some(revision) = texts.revision else {
            return;
        };
        let mut requests = Vec::new();
        for page in texts.wanted.clone() {
            if texts.open.len() == READING {
                break;
            }
            if !texts.pages.contains_key(&page) && texts.open.insert(page) {
                requests.push(ToWorker::Text {
                    document,
                    revision,
                    page,
                });
            }
        }
        self.send(requests);
    }

    /// Keeps the text of a page that a question needs, and asks for the next one.
    pub fn chat_text(
        &mut self,
        document: DocumentId,
        revision: Revision,
        page: u32,
        glyphs: &[Glyph],
    ) -> bool {
        let texts = self.chat.texts.get_mut(&document);
        let Some(texts) = texts.filter(|texts| texts.revision == Some(revision)) else {
            return false;
        };
        if !texts.open.remove(&page) {
            return false;
        }
        let text = selection::text(glyphs, 0..glyphs.len());
        texts.pages.insert(page, PageText::new(text));
        self.read_more(document);
        true
    }
}
