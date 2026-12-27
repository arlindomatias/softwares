//! The Chat section: the conversation about the target's document, what the next
//! question sends, and the service that answers.

use eframe::egui::{
    self, Button, CollapsingHeader, Id, Key, Label, RichText, ScrollArea, TextEdit, TextStyle,
};
use reader_core::chat::{CUSTOM, PROVIDERS, Part, is_local, parts};
use reader_core::services::{ApiKey, End, KeyStatus};
use reader_core::workspace::{Command, Effect};
use reader_core::{Destination, DocumentId, SubtabId};

use crate::chat::{Check, Exchange, Outgoing, Progress, SUMMARY, Scope};
use crate::list::context_menu;
use crate::notes::pages_label;
use crate::panel::{Cx, choice, open_button, set_name};
use crate::study::read_only;

const QUOTE: f32 = 60.0;
const PREVIEW: f32 = 180.0;

/// The fields of the service, while they are typed.
#[derive(Default)]
pub struct ChatPane {
    key: String,
    session_only: bool,
    model: String,
    address: String,
}

pub fn question_field() -> Id {
    Id::unique("question")
}

/// Shown in the header of the section.
pub fn summary(cx: &Cx) -> Option<String> {
    let chats = cx.state.chat.conversations.values();
    let running = chats.filter(|chat| chat.running()).count();
    (running > 0).then(|| "answering...".into())
}

impl ChatPane {
    pub fn show(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        cx.state.chat.look_for_key();
        ScrollArea::vertical()
            .id_salt("chat")
            .auto_shrink(false)
            .stick_to_bottom(true)
            .show(ui, |ui| {
                let view = cx.target.and_then(|viewer| {
                    let subtab = cx.state.workspace.viewers.get(&viewer)?.subtab?;
                    Some((subtab, cx.state.workspace.view(viewer)?.0.document))
                });
                if let Some((subtab, document)) = view {
                    exchanges(ui, cx, subtab, document);
                }
                self.service(ui, cx);
                match view {
                    Some((_, document)) => composer(ui, cx, document),
                    None => {
                        ui.weak("Open a PDF to ask about it.");
                        if cx.state.workspace.documents.is_empty() {
                            open_button(ui, cx);
                        }
                    }
                }
            });
    }

    /// Which service and model answer, and the form to change them.
    fn service(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        let chat = &mut cx.state.chat;
        let provider = chat.provider();
        let status = chat.key().cloned();
        let missing = provider.needs_key
            && matches!(status, Some(KeyStatus::Missing | KeyStatus::Unavailable(_)));
        let place = match chat.endpoint() {
            Ok(endpoint) if is_local(&endpoint.base) => {
                format!(
                    "{} \u{B7} {} \u{B7} this computer",
                    endpoint.name, endpoint.model
                )
            }
            Ok(endpoint) => format!("{} \u{B7} {} \u{B7} remote", endpoint.name, endpoint.model),
            Err(error) => error,
        };
        let editing = chat.editing || missing || chat.endpoint().is_err();
        ui.horizontal_wrapped(|ui| {
            ui.label(place);
            if !editing && ui.button("Change Service").clicked() {
                chat.editing = true;
            }
        });
        if !editing {
            // A key that was not saved does not stay.
            self.key.clear();
            return;
        }
        ui.group(|ui| {
            let current = chat.provider_index();
            ui.horizontal_wrapped(|ui| {
                let names: Vec<_> = (PROVIDERS.iter().enumerate())
                    .map(|(index, provider)| (index, provider.name))
                    .collect();
                ui.label("Service");
                if let Some(index) = choice(ui, "Service", &names, current) {
                    chat.set_provider(index);
                    self.key.clear();
                }
            });
            if current == CUSTOM {
                let hint = "https://example.com/v1";
                if let Some(address) = field(
                    ui,
                    "Service address",
                    hint,
                    chat.address(),
                    &mut self.address,
                ) {
                    chat.set_address(&address);
                }
            }
            if let Some(model) = field(
                ui,
                "Model",
                "Name of the model",
                chat.model(),
                &mut self.model,
            ) {
                chat.set_model(&model);
            }
            let known = chat.models.get(provider.id).cloned().unwrap_or_default();
            ui.horizontal_wrapped(|ui| {
                if !known.is_empty() {
                    let names = known.iter().map(|name| (name.as_str(), name.as_str()));
                    let names: Vec<_> = names.collect();
                    let model = chat.model().to_owned();
                    if let Some(name) = choice(ui, "Models", &names, model.as_str()) {
                        chat.set_model(name);
                    }
                }
                let ready = chat.has_key() || !provider.needs_key;
                if ui.add_enabled(ready, Button::new("List Models")).clicked() {
                    chat.list_models();
                }
                let test = ui.add_enabled(ready, Button::new("Test Connection"));
                if test
                    .on_hover_text("This sends the words \"Answer with the word OK.\"")
                    .clicked()
                {
                    chat.test();
                }
            });
            match &chat.check {
                Some(Check::Testing(_) | Check::Listing(_)) => {
                    ui.weak("Waiting for the service...");
                }
                Some(Check::Good(text)) => {
                    ui.label(text);
                }
                Some(Check::Failed(text)) => {
                    ui.colored_label(ui.visuals().error_fg_color, text);
                }
                None => {}
            }
        });
        let custom = provider.id == PROVIDERS[CUSTOM].id;
        if (provider.needs_key || custom) && cx.state.chat.account().is_some() {
            self.key(ui, cx, status.as_ref());
        }
        if !missing && cx.state.chat.endpoint().is_ok() && ui.button("Done").clicked() {
            cx.state.chat.editing = false;
        }
    }

    fn key(&mut self, ui: &mut egui::Ui, cx: &mut Cx, status: Option<&KeyStatus>) {
        let provider = cx.state.chat.provider();
        let has_key = cx.state.chat.has_key();
        let text = match status {
            None => "Looking for the key...".into(),
            Some(KeyStatus::Missing) if provider.needs_key => {
                format!("Enter your {} API key.", provider.name)
            }
            Some(KeyStatus::Missing) => "Enter an API key if the service needs one.".into(),
            Some(KeyStatus::Saved) => "The key is in the password store.".into(),
            Some(KeyStatus::SessionOnly(None)) => "The key is kept only until you quit.".into(),
            Some(KeyStatus::SessionOnly(Some(reason))) => {
                format!("{reason} The key is kept only until you quit.")
            }
            Some(KeyStatus::Unavailable(reason)) => reason.clone(),
        };
        ui.label(text);
        let edit = TextEdit::singleline(&mut self.key)
            .id(Id::unique("chat key"))
            .password(true)
            .hint_text("API key")
            .desired_width(f32::INFINITY);
        let response = ui.add(edit);
        set_name(&response, "Chat API key");
        let mut save = response.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));
        ui.checkbox(
            &mut self.session_only,
            "Keep the chat key only until I quit",
        );
        let some = !self.key.trim().is_empty();
        let account = cx.state.chat.account();
        ui.horizontal_wrapped(|ui| {
            save |= (ui.add_enabled(some, Button::new("Save Chat Key"))).clicked();
            if has_key
                && ui.button("Remove Chat Key").clicked()
                && let Some(account) = account.clone()
            {
                self.key.clear();
                cx.state.chat.remove_key(account);
            }
            if matches!(status, Some(KeyStatus::Unavailable(_))) && ui.button("Try Again").clicked()
            {
                cx.state.chat.look_again();
            }
            if !provider.key_page.is_empty() {
                let get = ui.button("Get a Key");
                if get.on_hover_text(provider.key_page).clicked() {
                    cx.jobs.push(Box::new(|shared, ctx| {
                        shared.browse(ctx, provider.key_page.into());
                    }));
                }
            }
        });
        if save
            && some
            && let Some(account) = account
        {
            let key = ApiKey(std::mem::take(&mut self.key));
            cx.state.chat.set_key(account, key, !self.session_only);
        }
    }
}

/// A line of text that counts when the keyboard leaves it.
fn field(
    ui: &mut egui::Ui,
    name: &str,
    hint: &str,
    current: &str,
    text: &mut String,
) -> Option<String> {
    let id = Id::unique(("chat", name));
    if !ui.memory(|memory| memory.has_focus(id)) {
        current.clone_into(text);
    }
    let edit = TextEdit::singleline(text)
        .id(id)
        .hint_text(hint)
        .desired_width(f32::INFINITY);
    ui.label(name);
    let response = ui.add(edit);
    set_name(&response, name);
    let changed = response.lost_focus() && text.trim() != current;
    changed.then(|| text.clone())
}

/// The questions and answers so far.
fn exchanges(ui: &mut egui::Ui, cx: &mut Cx, subtab: SubtabId, document: DocumentId) {
    let Some(conversation) = cx.state.chat.conversations.get(&document) else {
        return;
    };
    let count = conversation.exchanges.len();
    let mut jobs = Vec::new();
    for (index, exchange) in conversation.exchanges.iter().enumerate() {
        ui.push_id(index, |ui| {
            ui.add(Label::new(RichText::new(&exchange.question).strong()).wrap());
            if let Some(part) = exchange.part() {
                ui.weak(format!("Summary of part {part} of {}", exchange.parts));
            }
            jobs.extend(answer(ui, cx, exchange, (subtab, document)));
            progress(ui, exchange, index + 1 == count, &mut jobs);
            ui.separator();
        });
    }
    if count > 0 && ui.button("New Conversation").clicked() {
        jobs.push(Job::Clear);
    }
    for job in jobs {
        match job {
            Job::Clear => {
                cx.state.chat.stop(document);
                if let Some(chat) = cx.state.chat.conversations.get_mut(&document) {
                    chat.exchanges.clear();
                }
            }
            Job::Stop => cx.state.chat.stop(document),
            Job::Retry => cx.state.chat.retry(document),
            Job::Run(command) => cx.run(command),
        }
    }
}

enum Job {
    Clear,
    Stop,
    Retry,
    Run(Command),
}

fn progress(ui: &mut egui::Ui, exchange: &Exchange, last: bool, jobs: &mut Vec<Job>) {
    let name = &exchange.endpoint.name;
    let warning = ui.visuals().warn_fg_color;
    match &exchange.progress {
        Progress::Running(_) => {
            ui.weak(format!("Waiting for {name}..."));
        }
        Progress::Done(end) => {
            match end {
                End::Complete => {}
                End::Cut => {
                    ui.colored_label(warning, "The answer reached the limit of the model.");
                }
                End::Filtered => {
                    ui.colored_label(warning, format!("{name} withheld the rest."));
                }
            }
            let cited = reader_core::chat::cited(&exchange.answer);
            let unknown: Vec<_> = cited.difference(&exchange.pages).collect();
            if cited.is_empty() {
                ui.colored_label(
                    warning,
                    "This answer cites no page. Nothing here shows that the document says so.",
                );
            } else if !unknown.is_empty() {
                let pages: Vec<_> = unknown
                    .iter()
                    .map(|page| (**page + 1).to_string())
                    .collect();
                let pages = pages.join(", ");
                let text = format!("This answer cites pages that were not sent: {pages}.");
                ui.colored_label(warning, text);
            }
        }
        Progress::Stopped => {
            ui.weak("Stopped.");
        }
        Progress::Failed(message) => {
            ui.colored_label(ui.visuals().error_fg_color, message);
        }
    }
    ui.horizontal_wrapped(|ui| {
        ui.weak(format!("{name} \u{B7} {}", exchange.endpoint.model));
        match &exchange.progress {
            Progress::Running(_) => {
                if ui.button("Stop").clicked() {
                    jobs.push(Job::Stop);
                }
            }
            Progress::Failed(_) | Progress::Stopped if last => {
                // It sends the same text to the same service again.
                if ui.button(format!("Send Again to {name}")).clicked() {
                    jobs.push(Job::Retry);
                }
            }
            _ => {}
        }
        if !exchange.answer.is_empty() && ui.button("Copy Answer").clicked() {
            ui.ctx().copy_text(exchange.answer.clone());
        }
    });
}

/// The answer, with its citations as links.
fn answer(
    ui: &mut egui::Ui,
    cx: &Cx,
    exchange: &Exchange,
    (subtab, document): (SubtabId, DocumentId),
) -> Vec<Job> {
    let mut jobs = Vec::new();
    let Some(shown) = cx.state.workspace.documents.get(&document) else {
        return jobs;
    };
    let count = shown.pages.len() as u32;
    ui.horizontal_wrapped(|ui| {
        ui.spacing_mut().item_spacing.x = 0.0;
        for part in parts(&exchange.answer) {
            let page = match part {
                Part::Text(text) => {
                    ui.label(text);
                    continue;
                }
                Part::Page(page) => page,
            };
            if page >= count || !exchange.pages.contains(&page) {
                ui.weak(format!("[page {}, not sent]", page + 1));
                continue;
            }
            let label = pages_label(shown, page, page);
            let link = ui.link(format!("[{label}]"));
            let destination = Destination { page, top: None };
            if link.clicked()
                && let Some(viewer) = cx.target
            {
                jobs.push(Job::Run(Command::GoTo {
                    viewer,
                    destination,
                }));
            }
            context_menu(&link, |ui| {
                if ui.button("Open in New Subtab").clicked()
                    && let Some(viewer) = cx.target
                {
                    jobs.push(Job::Run(Command::NewSubtab {
                        viewer,
                        from: subtab,
                        destination: Some(destination),
                        name: None,
                    }));
                } else if ui.button("Open in New Viewer").clicked() {
                    jobs.push(Job::Run(Command::OpenInNewViewer {
                        subtab,
                        destination: Some(destination),
                        name: None,
                    }));
                }
            });
        }
    });
    jobs
}

/// The next question, and what it sends.
fn composer(ui: &mut egui::Ui, cx: &mut Cx, document: DocumentId) {
    let chat = &mut cx.state.chat;
    let running = chat
        .conversations
        .get(&document)
        .is_some_and(|c| c.running());
    let conversation = chat.conversations.entry(document).or_default();
    ui.horizontal_wrapped(|ui| {
        ui.label("Ask about");
        let scopes = [
            (Scope::Selection, "Selection"),
            (Scope::Page, "Current page"),
            (Scope::Document, "Document"),
        ];
        if let Some(scope) = choice(ui, "Scope", &scopes, conversation.scope) {
            conversation.scope = scope;
        }
        if ui.button("Summarize Document").clicked() {
            conversation.scope = Scope::Document;
            conversation.summary = true;
            conversation.focus = None;
            conversation.question = SUMMARY.into();
        }
    });
    if conversation.scope != Scope::Page
        && let Some(focus) = &conversation.focus
    {
        read_only(ui, "Text to ask about", &focus.text, QUOTE);
        if ui.button("Remove Selected Text").clicked() {
            conversation.focus = None;
        }
    }
    let edit = TextEdit::multiline(&mut conversation.question)
        .id(question_field())
        .hint_text("Ask a question")
        .desired_rows(2)
        .desired_width(f32::INFINITY);
    set_name(&ui.add(edit), "Question");
    conversation.summary &= !conversation.question.trim().is_empty();

    let ready = chat.has_key() || !chat.provider().needs_key;
    // From here on, the panel shows exactly what Send sends.
    cx.state.prepare_question(cx.target);
    let mut send = false;
    match cx.state.prepared(document) {
        Some(Ok(outgoing)) => {
            details(ui, cx, outgoing, document);
            let name = &outgoing.endpoint.name;
            let text = match outgoing.parts {
                0 => format!("Send to {name}"),
                parts => format!("Send {parts} Parts to {name}"),
            };
            send = (ui.add_enabled(ready && !running, Button::new(text))).clicked();
        }
        Some(Err(reason)) if !reason.is_empty() => {
            ui.weak(reason);
        }
        _ => {}
    }
    let conversation = cx.state.chat.conversations.get(&document);
    let left_out = match cx.state.prepared(document) {
        Some(Ok(outgoing)) => outgoing.left_out,
        _ => 0,
    };
    if let Some(conversation) = conversation
        && (left_out > 0 || conversation.include_all)
    {
        let mut include = conversation.include_all;
        let text = "Also send earlier questions outside this scope";
        if ui.checkbox(&mut include, text).changed()
            && let Some(conversation) = cx.state.chat.conversations.get_mut(&document)
        {
            conversation.include_all = include;
        }
    }
    if send {
        cx.update(move |state| {
            state.chat.send(document);
            vec![Effect::RepaintPanel]
        });
    }
}

fn details(ui: &mut egui::Ui, cx: &Cx, outgoing: &Outgoing, document: DocumentId) {
    let name = &outgoing.endpoint.name;
    let count = outgoing.characters();
    let pages = match outgoing.pages.len() {
        1 => "1 page".to_owned(),
        pages => format!("{pages} pages"),
    };
    let what = if outgoing.passages {
        format!("the passages of {pages} that match the question best")
    } else if outgoing.selection_only() {
        "the selected text".to_owned()
    } else {
        format!("text of {pages}")
    };
    let earlier = match outgoing.earlier {
        0 => String::new(),
        1 => " and 1 earlier question with its answer".to_owned(),
        count => format!(" and {count} earlier questions with their answers"),
    };
    ui.label(format!(
        "This sends {what}{earlier} to {name}: {count} characters. {}",
        cx.state.chat.provider().notice
    ));
    if outgoing.passages {
        ui.weak("The document is too long to send whole. The answer can miss other passages.");
    }
    if outgoing.parts > 0 {
        ui.label(format!(
            "The document is too long for one request. This sends {} requests, and one more \
             that joins the summaries.",
            outgoing.parts
        ));
    }
    if !outgoing.without_text.is_empty() {
        let labels = outgoing.without_text.iter().take(8);
        let labels: Vec<_> = labels
            .map(|page| cx.state.chat_page_label(document, *page))
            .collect();
        let more = outgoing.without_text.len() - labels.len();
        let more = match more {
            0 => String::new(),
            more => format!(" and {more} more"),
        };
        ui.colored_label(
            ui.visuals().warn_fg_color,
            format!(
                "Pages without text are not sent: {}{more}.",
                labels.join(", ")
            ),
        );
    }
    CollapsingHeader::new("Show the exact text")
        .id_salt("exact")
        .show(ui, |ui| {
            let texts = outgoing.requests.iter().flatten();
            let lines: Vec<&str> = texts.flat_map(|message| message.text.lines()).collect();
            let height = ui.text_style_height(&TextStyle::Body);
            ScrollArea::both()
                .id_salt("exact text")
                .max_height(PREVIEW)
                .auto_shrink([false, true])
                .show_rows(ui, height, lines.len(), |ui, rows| {
                    for line in &lines[rows] {
                        ui.add(Label::new(*line).extend());
                    }
                });
        });
}
