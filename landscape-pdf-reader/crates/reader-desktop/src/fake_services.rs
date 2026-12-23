//! Services without a network or a password store, for tests, live checks and
//! benchmarks. The key "wrong" is refused.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::channel;
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

use reader_core::services::{FromServices, KeyStatus, ToServices};
use reader_services::{Services, unbounded_channel};

#[derive(Default)]
pub struct Sent {
    /// Every text with its target language.
    pub texts: Mutex<Vec<(String, String)>>,
    /// The requests that were canceled.
    pub canceled: Mutex<Vec<u64>>,
    /// Translations are not answered while this is set.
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
        let mut key = None;
        let mut status = KeyStatus::Missing;
        while let Some(message) = requests.blocking_recv() {
            let answer = match message {
                ToServices::CheckKey if seen.locked.load(Ordering::Relaxed) => {
                    FromServices::Key(KeyStatus::Unavailable("locked".into()))
                }
                ToServices::CheckKey => FromServices::Key(status.clone()),
                ToServices::SetKey { key: new, remember } => {
                    key = Some(new.0);
                    status = match remember {
                        true => KeyStatus::Saved,
                        false => KeyStatus::SessionOnly(None),
                    };
                    FromServices::Key(status.clone())
                }
                ToServices::RemoveKey => {
                    key = None;
                    status = KeyStatus::Missing;
                    FromServices::Key(status.clone())
                }
                ToServices::Translate { request, text, to } => {
                    seen.texts.lock().unwrap().push((text.clone(), to.clone()));
                    while seen.hold.load(Ordering::Relaxed) {
                        thread::sleep(Duration::from_millis(1));
                    }
                    match key.as_deref() {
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
