use super::study::{select_words, set};
use super::*;

use reader_core::chat::{CUSTOM, Role as Speaker};

use crate::chat::{Progress, Scope};

fn has(desk: &Desk, name: &str) -> bool {
    desk.control(PANEL, name).is_some()
}

fn says(desk: &Desk, text: &str) -> bool {
    desk.labels.iter().any(|label| label.contains(text))
}

fn open_chat(desk: &mut Desk) {
    desk.sizes.insert(PANEL, vec2(440.0, 2400.0));
    desk.settle();
    desk.click(PANEL, "Chat");
    desk.wait(|state| state.chat.key().is_some());
    desk.settle();
}

fn enter_key(desk: &mut Desk, key: &str) {
    desk.click(PANEL, "Chat API key");
    desk.text(PANEL, key);
    desk.click(PANEL, "Save Chat Key");
    desk.wait(|state| state.chat.has_key());
    desk.settle();
}

/// A panel with a key and an open chat.
fn ready(path: &str) -> (Desk, ViewerId, DocumentId) {
    let (mut desk, viewer) = Desk::open(path);
    open_chat(&mut desk);
    enter_key(&mut desk, "good");
    let document = desk.document(viewer);
    (desk, viewer, document)
}

fn write(desk: &mut Desk, question: &str) {
    desk.click(PANEL, "Question");
    desk.text(PANEL, question);
    let document = desk.document(desk.target());
    desk.wait(|state| matches!(state.prepared(document), Some(Ok(_))));
    desk.settle();
}

fn scope(desk: &mut Desk, from: &str, to: &str) {
    desk.click(PANEL, &format!("Scope: {from}"));
    desk.click(PANEL, to);
}

fn answered(desk: &mut Desk, document: DocumentId) {
    desk.wait(|state| !state.chat.conversations[&document].running());
    desk.settle();
}

/// The messages of the question that was sent as number `index`.
fn sent(desk: &Desk, index: usize) -> Vec<(Speaker, String)> {
    let questions = desk.sent.questions.lock().unwrap();
    let messages = questions[index].1.iter();
    messages.map(|m| (m.role, m.text.clone())).collect()
}

fn count(desk: &Desk) -> usize {
    desk.sent.questions.lock().unwrap().len()
}

fn last(desk: &Desk, document: DocumentId) -> String {
    desk.state(|state| {
        let exchanges = &state.chat.conversations[&document].exchanges;
        exchanges.last().unwrap().answer.clone()
    })
}

#[test]
fn a_question_about_a_selection_sends_what_the_panel_shows() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    desk.sizes.insert(PANEL, vec2(440.0, 2400.0));
    select_words(&mut desk, viewer);
    // Neither the selection nor the button asks for a key or sends anything.
    assert!(desk.state(|state| state.chat.keys.is_empty()));
    desk.click(PANEL, "Ask AI");
    desk.wait(|state| state.chat.key().is_some());
    desk.settle();
    // The keyboard is in the question.
    desk.text(PANEL, "Which samples?");
    desk.settle();
    assert!(says(&desk, "Gemini \u{B7} gemini-helium \u{B7} remote"));
    assert!(says(&desk, "Google uses the text to improve its products"));
    desk.click(PANEL, "Send to Gemini");
    assert_eq!(count(&desk), 0, "there is no key yet");
    enter_key(&mut desk, "good");
    assert_eq!(count(&desk), 0);

    let shown = desk.state(|state| {
        let outgoing = state.prepared(desk_document(state)).unwrap();
        outgoing.as_ref().unwrap().requests[0].clone()
    });
    desk.click(PANEL, "Send to Gemini");
    let document = desk.document(viewer);
    answered(&mut desk, document);
    let messages = sent(&desk, 0);
    let shown: Vec<_> = shown.into_iter().map(|m| (m.role, m.text)).collect();
    assert_eq!(messages, shown);
    assert_eq!(messages.len(), 2);
    let text = &messages[1].1;
    assert!(text.contains("<page number=\"1\" printed=\"i\">\nThe samples\n</page>"));
    assert!(text.ends_with("Question: Which samples?"));
    // Only the selected words go along.
    assert!(!text.contains("collected"));
    let questions = desk.sent.questions.lock().unwrap();
    assert_eq!(questions[0].0.model, "gemini-helium");
}

fn desk_document(state: &State) -> DocumentId {
    let viewer = state.workspace.target().unwrap();
    state.workspace.view(viewer).unwrap().0.document
}

#[test]
fn an_answer_stays_with_its_document() {
    let (mut desk, first, second) = Desk::two_viewers();
    desk.run(Command::FocusViewer(first));
    open_chat(&mut desk);
    enter_key(&mut desk, "good");
    let (a, b) = (desk.document(first), desk.document(second));
    write(&mut desk, "What about chapter 3?");
    set(&desk.sent.hold, true);
    desk.click(PANEL, "Send to Gemini");
    desk.wait(|state| !state.chat.conversations[&a].exchanges[0].answer.is_empty());
    desk.settle();
    assert!(says(&desk, "Waiting for Gemini"));

    // The reader goes to another document in the middle of the answer.
    desk.run(Command::FocusViewer(second));
    desk.settle();
    assert!(!says(&desk, "What about chapter 3?"));
    set(&desk.sent.hold, false);
    answered(&mut desk, a);
    assert_eq!(last(&desk, a), "It is so [p. 5].");
    assert!(desk.state(|state| state.chat.conversations[&b].exchanges.is_empty()));
    assert!(!has(&desk, "Copy Answer"));

    desk.run(Command::FocusViewer(first));
    desk.settle();
    // The document goes from the first page to the last, and the citation leads there.
    let text = &sent(&desk, 0)[1].1;
    assert!(text.contains("<page number=\"1\"") && text.contains("<page number=\"12\""));
    desk.click(PANEL, "[p. 3]");
    assert_eq!(desk.place(first).0, 5);
    let subtabs = desk.state(|state| state.workspace.subtabs.len());
    desk.menu(PANEL, "[p. 3]", "Open in New Subtab");
    assert_eq!(
        desk.state(|state| state.workspace.subtabs.len()),
        subtabs + 1
    );
}

#[test]
fn a_smaller_scope_leaves_earlier_questions_out() {
    let (mut desk, _, document) = ready("/a.pdf");
    write(&mut desk, "First question");
    desk.click(PANEL, "Send to Gemini");
    answered(&mut desk, document);
    // The same scope sends the history.
    write(&mut desk, "Second question");
    assert!(says(&desk, "1 earlier question"));
    desk.click(PANEL, "Send to Gemini");
    answered(&mut desk, document);
    let messages = sent(&desk, 1);
    assert_eq!(messages.len(), 4);
    assert_eq!(messages[1], (Speaker::User, "First question".into()));
    assert_eq!(messages[2].0, Speaker::Assistant);

    scope(&mut desk, "Document", "Current page");
    write(&mut desk, "Third question");
    assert!(!says(&desk, "earlier question with"));
    desk.click(PANEL, "Send to Gemini");
    answered(&mut desk, document);
    let messages = sent(&desk, 2);
    assert_eq!(messages.len(), 2);
    assert_eq!(messages[1].1.matches("<page ").count(), 1);

    write(&mut desk, "Fourth question");
    desk.click(PANEL, "Also send earlier questions outside this scope");
    desk.click(PANEL, "Send to Gemini");
    answered(&mut desk, document);
    assert_eq!(sent(&desk, 3).len(), 8);
}

#[test]
fn answers_without_support_are_marked() {
    let (mut desk, _, document) = ready("/a.pdf");
    for (answer, note) in [
        ("I just think so.", "cites no page"),
        ("Yes [p. 5], and [p. 400].", "pages that were not sent: 400"),
    ] {
        *desk.sent.answer.lock().unwrap() = answer.into();
        write(&mut desk, "Why?");
        desk.click(PANEL, "Send to Gemini");
        answered(&mut desk, document);
        assert!(says(&desk, note), "{note}");
    }
    assert!(!has(&desk, "[p. 398]"));
    // The scanned page is named, because the answer cannot know it.
    write(&mut desk, "Why?");
    assert!(says(&desk, "Pages without text are not sent: 9."));
}

#[test]
fn a_question_can_be_stopped_and_sent_again() {
    let (mut desk, _, document) = ready("/a.pdf");
    write(&mut desk, "Why?");
    set(&desk.sent.hold, true);
    desk.click(PANEL, "Send to Gemini");
    desk.wait(|state| {
        !state.chat.conversations[&document].exchanges[0]
            .answer
            .is_empty()
    });
    desk.settle();
    desk.click(PANEL, "Stop");
    let stopped = last(&desk, document);
    set(&desk.sent.hold, false);
    let canceled = || desk.sent.canceled.lock().unwrap().len();
    let start = Instant::now();
    while canceled() == 0 {
        assert!(start.elapsed() < Duration::from_secs(10));
        std::thread::sleep(Duration::from_millis(1));
    }
    desk.settle();
    assert_eq!(last(&desk, document), stopped, "late pieces are dropped");
    desk.click(PANEL, "Send Again to Gemini");
    answered(&mut desk, document);
    assert_eq!(last(&desk, document), "It is so [p. 5].");
    assert_eq!(sent(&desk, 0), sent(&desk, 1));
    // Closing the document forgets the conversation.
    desk.run(Command::CloseDocument(document));
    assert!(desk.state(|state| state.chat.conversations.is_empty()));
}

#[test]
fn a_refused_key_opens_the_form_again() {
    let (mut desk, _) = Desk::open("/a.pdf");
    open_chat(&mut desk);
    enter_key(&mut desk, "wrong");
    let document = desk.document(desk.target());
    write(&mut desk, "Why?");
    desk.click(PANEL, "Send to Gemini");
    answered(&mut desk, document);
    assert!(says(&desk, "Gemini refused the key"));
    enter_key(&mut desk, "good");
    desk.click(PANEL, "Send Again to Gemini");
    answered(&mut desk, document);
    assert_eq!(last(&desk, document), "It is so [p. 5].");
    desk.click(PANEL, "Remove Chat Key");
    desk.wait(|state| state.chat.key() == Some(&reader_core::services::KeyStatus::Missing));
}

#[test]
fn another_service_and_model_can_be_chosen() {
    let (mut desk, _, document) = ready("/a.pdf");
    desk.click(PANEL, "Change Service");
    desk.click(PANEL, "List Models");
    desk.wait(|state| !state.chat.models.is_empty());
    desk.settle();
    desk.click(PANEL, "Models: ");
    desk.click(PANEL, "small");
    desk.click(PANEL, "Test Connection");
    desk.settle();
    desk.wait(|state| matches!(state.chat.check, Some(crate::chat::Check::Good(_))));
    desk.settle();
    assert!(says(&desk, "The connection works"));
    let test = sent(&desk, 0);
    assert_eq!(test, [(Speaker::User, "Answer with the word OK.".into())]);

    // Another service has its own key and model.
    desk.click(PANEL, "Service: Gemini");
    desk.click(PANEL, "Claude");
    desk.wait(|state| state.chat.key().is_some());
    desk.settle();
    assert!(says(&desk, "Claude \u{B7} claude-haiku-5-5"));
    assert!(desk.state(|state| !state.chat.has_key()));

    // A program on this computer needs no key.
    desk.click(PANEL, "Service: Claude");
    desk.click(PANEL, "Ollama");
    desk.click(PANEL, "Model");
    desk.text(PANEL, "llama");
    desk.key(PANEL, Key::Enter, NONE);
    desk.click(PANEL, "Done");
    assert!(says(&desk, "Ollama \u{B7} llama \u{B7} this computer"));
    write(&mut desk, "Which samples were collected?");
    desk.click(PANEL, "Send to Ollama");
    answered(&mut desk, document);
    let questions = desk.sent.questions.lock().unwrap();
    assert_eq!(questions[1].0.base, "http://localhost:11434/v1");
    drop(questions);

    // The model of Gemini is kept for the next time.
    desk.click(PANEL, "Change Service");
    desk.click(PANEL, "Service: Ollama");
    desk.click(PANEL, "Gemini");
    assert!(says(&desk, "Gemini \u{B7} small \u{B7} remote"));
}

#[test]
fn a_custom_address_must_be_safe() {
    let (mut desk, _, _) = ready("/a.pdf");
    desk.shared.lock().chat.set_provider(CUSTOM);
    desk.settle();
    assert!(says(&desk, "Enter the address of the service"));
    desk.click(PANEL, "Service address");
    desk.text(PANEL, "http://example.com/v1");
    desk.key(PANEL, Key::Enter, NONE);
    assert!(says(
        &desk,
        "Only an address on this computer may use http://"
    ));
    assert!(!has(&desk, "Chat API key"));
}

#[test]
fn a_long_document_is_sent_in_passages_or_in_parts() {
    let (mut desk, _, document) = ready("/long.pdf");
    // Nothing is read before the user writes.
    assert!(!says(&desk, "Reading page"));
    write(&mut desk, "What does the protocol say?");
    assert!(says(&desk, "match the question best"));
    desk.click(PANEL, "Send to Gemini");
    answered(&mut desk, document);
    let whole: usize = sent(&desk, 0).iter().map(|m| m.1.len()).sum();
    assert!(whole < 400_000, "{whole}");

    desk.click(PANEL, "Summarize Document");
    desk.wait(|state| matches!(state.prepared(document), Some(Ok(_))));
    desk.settle();
    let parts = desk.state(|state| {
        let outgoing = state.prepared(document).unwrap().as_ref().unwrap();
        outgoing.requests.len()
    });
    assert!(parts > 1);
    assert_eq!(count(&desk), 1, "nothing is sent before the button");
    desk.click(PANEL, &format!("Send {parts} Parts to Gemini"));
    answered(&mut desk, document);
    assert_eq!(count(&desk), 1 + parts + 1);
    let join = &sent(&desk, parts + 1)[1].1;
    assert!(join.contains(&format!("Part {parts}:")) && !join.contains("<page "));
    let progress = |state: &State| {
        let last = state.chat.conversations[&document].exchanges.last();
        matches!(last.unwrap().progress, Progress::Done(_))
    };
    assert!(desk.state(progress));
}

#[test]
fn a_scanned_document_sends_nothing() {
    let (mut desk, _) = Desk::open("/plain.pdf");
    open_chat(&mut desk);
    enter_key(&mut desk, "good");
    desk.click(PANEL, "Question");
    desk.text(PANEL, "Why?");
    desk.settle();
    let document = desk.document(desk.target());
    desk.wait(|state| {
        let prepared = state.prepared(document);
        matches!(prepared, Some(Err(reason)) if reason.contains("scanned"))
    });
    assert!(!has(&desk, "Send to Gemini"));
    assert_eq!(
        desk.state(|state| state.chat.conversations[&document].scope),
        Scope::Document
    );
}

#[test]
fn settings_are_kept_without_the_key() {
    let folder = std::env::temp_dir().join(format!("reader-chat-{}", std::process::id()));
    let path = folder.join("chat.json");
    let (sender, _receiver) = reader_services::unbounded_channel();
    let mut chat = crate::chat::Chat::new(sender.clone());
    chat.keep_settings(path.clone());
    assert_eq!(chat.provider().id, "gemini");
    chat.set_provider(2);
    chat.set_model("other");
    let account = chat.account().unwrap();
    let key = reader_core::services::ApiKey("secret".into());
    chat.set_key(account, key, true);
    let start = Instant::now();
    let read = || std::fs::read_to_string(&path).unwrap_or_default();
    while !read().contains("other") {
        assert!(start.elapsed() < Duration::from_secs(10));
        std::thread::sleep(Duration::from_millis(1));
    }
    assert!(!read().contains("secret"));
    let mut next = crate::chat::Chat::new(sender);
    next.keep_settings(path.clone());
    assert_eq!((next.provider().id, next.model()), ("claude", "other"));
    std::fs::remove_dir_all(folder).unwrap();
}
