//! Services without a network or a password store, for tests, live checks and
//! benchmarks. The key "wrong" is refused.

use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::channel;
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

use reader_core::chat::Message;
use reader_core::services::{Account, End, Endpoint, FromServices, KeyStatus, ToServices};
use reader_services::{Services, unbounded_channel};

#[derive(Default)]
pub struct Sent {
    /// Every text with its target language.
    pub texts: Mutex<Vec<(String, String)>>,
    /// The requests that were canceled.
    pub canceled: Mutex<Vec<u64>>,
    /// The services and messages of every question.
    pub questions: Mutex<Vec<(Endpoint, Vec<Message>)>>,
    /// The answer to the next questions, if it is not empty.
    pub answer: Mutex<String>,
    /// Translations are not answered, and chats stop after the first word,
    /// while this is set.
    pub hold: AtomicBool,
    /// The password store cannot be read.
    pub locked: AtomicBool,
}

pub fn start() -> (Services, Arc<Sent>) {
    let (sender, mut requests) = unbounded_channel();
    let (answers, receiver) = channel();
    let sent = Arc::new(Sent::default());
    let seen = Arc::clone(&sent);
    thread::spawn(move || {
        let mut keys: HashMap<Account, (String, KeyStatus)> = HashMap::new();
        let hold = || {
            while seen.hold.load(Ordering::Relaxed) {
                thread::sleep(Duration::from_millis(1));
            }
        };
        while let Some(message) = requests.blocking_recv() {
            let answer = match message {
                ToServices::CheckKey(account) => {
                    let status = match keys.get(&account) {
                        _ if seen.locked.load(Ordering::Relaxed) => {
                            KeyStatus::Unavailable("locked".into())
                        }
                        Some((_, status)) => status.clone(),
                        None => KeyStatus::Missing,
                    };
                    FromServices::Key(account, status)
                }
                ToServices::SetKey {
                    account,
                    key,
                    remember,
                } => {
                    let status = match remember {
                        true => KeyStatus::Saved,
                        false => KeyStatus::SessionOnly(None),
                    };
                    keys.insert(account.clone(), (key.0, status.clone()));
                    FromServices::Key(account, status)
                }
                ToServices::RemoveKey(account) => {
                    keys.remove(&account);
                    FromServices::Key(account, KeyStatus::Missing)
                }
                ToServices::Chat {
                    request,
                    endpoint,
                    messages,
                } => {
                    let key = keys.get(&endpoint.account).map(|(key, _)| key.as_str());
                    let refused = endpoint.needs_key && matches!(key, None | Some("wrong"));
                    let name = endpoint.name.clone();
                    (seen.questions.lock().unwrap()).push((endpoint, messages));
                    if refused {
                        FromServices::ChatFailed {
                            request,
                            message: format!("{name} refused the key."),
                            needs_key: true,
                        }
                    } else {
                        let mut text = seen.answer.lock().unwrap().clone();
                        if text.is_empty() {
                            text = "It is so [p. 5].".into();
                        }
                        for (index, piece) in text.split_inclusive(' ').enumerate() {
                            if index == 1 {
                                hold();
                            }
                            let text = piece.into();
                            let _ = answers.send(FromServices::ChatText { request, text });
                        }
                        let end = End::Complete;
                        FromServices::ChatDone { request, end }
                    }
                }
                ToServices::Models { request, .. } => FromServices::Models {
                    request,
                    models: vec!["big".into(), "small".into()],
                },
                ToServices::Translate { request, text, to } => {
                    seen.texts.lock().unwrap().push((text.clone(), to.clone()));
                    hold();
                    let key = keys.get(&Account::translator());
                    match key.map(|(key, _)| key.as_str()) {
                        None | Some("wrong") => FromServices::TranslationFailed {
                            request,
                            message: "DeepL refused the key.".into(),
                            needs_key: true,
                        },
                        Some(_) => FromServices::Translated {
                            request,
                            text: format!("[{to}] {text}"),
                            from: Some("EN".into()),
                        },
                    }
                }
                ToServices::Cancel(request) => {
                    seen.canceled.lock().unwrap().push(request.0);
                    continue;
                }
            };
            let _ = answers.send(answer);
        }
    });
    (Services { sender, receiver }, sent)
}
