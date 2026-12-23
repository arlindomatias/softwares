//! Online services. Nothing is sent without a message that asks for it.

mod chat;
mod deepl;
#[cfg(test)]
mod tests;
mod vault;

use std::collections::HashMap;
use std::sync::Arc;
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread;
use std::time::Duration;

use reader_core::services::{
    Account, ApiKey, Endpoint, FromServices, KeyStatus, MAX_TRANSLATION, RequestId, ToServices,
    characters,
};
use reqwest::Client;
use tokio::sync::Mutex;
pub use tokio::sync::mpsc::{UnboundedReceiver, UnboundedSender, unbounded_channel};
use tokio::task::{AbortHandle, spawn_blocking};

use deepl::{Failure, failure};
use vault::{SystemVault, Vault};

/// The thread ends when the sender is dropped. Open requests end with it.
pub struct Services {
    pub sender: UnboundedSender<ToServices>,
    pub receiver: Receiver<FromServices>,
}

/// No connection opens at the start, and the password store is not touched.
pub fn start() -> Services {
    start_with(|| Service {
        endpoint: None,
        client: deepl::client(Duration::from_secs(30)),
        chat: chat::Clients::new(Duration::from_secs(180)),
        vault: Arc::new(SystemVault),
        keys: Mutex::default(),
    })
}

fn start_with(service: impl FnOnce() -> Service + Send + 'static) -> Services {
    let (sender, requests) = unbounded_channel();
    let (answers, receiver) = channel();
    thread::spawn(move || {
        let runtime = tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
            .expect("the runtime starts");
        runtime.block_on(run(Arc::new(service()), requests, answers));
        // A question of the password store may still be open.
        runtime.shutdown_background();
    });
    Services { sender, receiver }
}

struct Service {
    /// Replaces the address of DeepL in tests.
    endpoint: Option<String>,
    client: Client,
    chat: chat::Clients,
    vault: Arc<dyn Vault>,
    /// Those that were read. The lock is held during work in the vault, so that
    /// work stays in order.
    keys: Mutex<HashMap<Account, Key>>,
}

enum Key {
    Missing,
    Known(ApiKey, KeyStatus),
}

async fn run(
    service: Arc<Service>,
    mut requests: UnboundedReceiver<ToServices>,
    answers: Sender<FromServices>,
) {
    let mut open: HashMap<RequestId, AbortHandle> = HashMap::new();
    while let Some(message) = requests.recv().await {
        if let ToServices::Cancel(request) = message {
            if let Some(task) = open.remove(&request) {
                task.abort();
            }
            continue;
        }
        let request = match &message {
            ToServices::Translate { request, .. }
            | ToServices::Chat { request, .. }
            | ToServices::Models { request, .. } => Some(*request),
            _ => None,
        };
        let (service, answers) = (service.clone(), answers.clone());
        let task = tokio::spawn(async move {
            let answer = service.answer(message, &answers).await;
            let _ = answers.send(answer);
        });
        open.retain(|_, task| !task.is_finished());
        if let Some(request) = request {
            open.insert(request, task.abort_handle());
        }
    }
}

impl Service {
    /// Returns the last answer. The pieces of a chat go to `answers` before it.
    async fn answer(&self, message: ToServices, answers: &Sender<FromServices>) -> FromServices {
        match message {
            ToServices::CheckKey(account) => {
                let status = self.check(&account).await;
                FromServices::Key(account, status)
            }
            ToServices::SetKey {
                account,
                key,
                remember,
            } => {
                let key = ApiKey(key.0.trim().into());
                let status = self.set(&account, key, remember).await;
                FromServices::Key(account, status)
            }
            ToServices::RemoveKey(account) => {
                let status = self.remove(&account).await;
                FromServices::Key(account, status)
            }
            ToServices::Chat {
                request,
                endpoint,
                messages,
            } => {
                let piece = |text| {
                    let _ = answers.send(FromServices::ChatText { request, text });
                };
                let result = match self.key_for(&endpoint).await {
                    Ok(key) => (self.chat.ask(&endpoint, key.as_ref(), &messages, piece)).await,
                    Err(failure) => Err(failure),
                };
                match result {
                    Ok(end) => FromServices::ChatDone { request, end },
                    Err(failure) => chat_failed(request, failure),
                }
            }
            ToServices::Models { request, endpoint } => {
                let result = match self.key_for(&endpoint).await {
                    Ok(key) => self.chat.models(&endpoint, key.as_ref()).await,
                    Err(failure) => Err(failure),
                };
                match result {
                    Ok(models) => FromServices::Models { request, models },
                    Err(failure) => chat_failed(request, failure),
                }
            }
            ToServices::Translate { request, text, to } => match self.translate(&text, &to).await {
                Ok(translation) => FromServices::Translated {
                    request,
                    text: translation.text,
                    from: translation.from,
                },
                Err(Failure { message, needs_key }) => FromServices::TranslationFailed {
                    request,
                    message,
                    needs_key,
                },
            },
            ToServices::Cancel(_) => unreachable!("handled in the loop"),
        }
    }

    async fn vault<T: Send + 'static>(
        &self,
        work: impl FnOnce(&dyn Vault) -> Result<T, String> + Send + 'static,
    ) -> Result<T, String> {
        let vault = self.vault.clone();
        spawn_blocking(move || work(&*vault))
            .await
            .unwrap_or_else(|_| Err("The system password store failed.".into()))
    }

    async fn key(&self, account: &Account) -> Result<Option<(ApiKey, KeyStatus)>, String> {
        let mut keys = self.keys.lock().await;
        if !keys.contains_key(account) {
            let name = account.0.clone();
            let key = match self.vault(move |vault| vault.load(&name)).await? {
                Some(saved) => Key::Known(saved, KeyStatus::Saved),
                None => Key::Missing,
            };
            keys.insert(account.clone(), key);
        }
        Ok(match keys.get(account) {
            Some(Key::Known(key, status)) => Some((key.clone(), status.clone())),
            _ => None,
        })
    }

    async fn key_for(&self, endpoint: &Endpoint) -> Result<Option<ApiKey>, Failure> {
        match self.key(&endpoint.account).await {
            Ok(Some((key, _))) => Ok(Some(key)),
            // A program on this computer needs no password store either.
            _ if !endpoint.needs_key => Ok(None),
            Ok(None) => Err(failure(&format!("Add a key for {}.", endpoint.name), true)),
            Err(reason) => Err(failure(&reason, true)),
        }
    }

    async fn check(&self, account: &Account) -> KeyStatus {
        match self.key(account).await {
            Ok(Some((_, status))) => status,
            Ok(None) => KeyStatus::Missing,
            Err(reason) => KeyStatus::Unavailable(reason),
        }
    }

    async fn set(&self, account: &Account, new: ApiKey, remember: bool) -> KeyStatus {
        let mut keys = self.keys.lock().await;
        let status = if remember {
            let (name, copy) = (account.0.clone(), new.clone());
            match self.vault(move |vault| vault.save(&name, &copy)).await {
                Ok(()) => KeyStatus::Saved,
                Err(reason) => KeyStatus::SessionOnly(Some(reason)),
            }
        } else {
            KeyStatus::SessionOnly(None)
        };
        keys.insert(account.clone(), Key::Known(new, status.clone()));
        status
    }

    async fn remove(&self, account: &Account) -> KeyStatus {
        let mut keys = self.keys.lock().await;
        keys.remove(account);
        let name = account.0.clone();
        match self.vault(move |vault| vault.remove(&name)).await {
            Ok(()) => {
                keys.insert(account.clone(), Key::Missing);
                KeyStatus::Missing
            }
            Err(reason) => KeyStatus::Unavailable(reason),
        }
    }

    async fn translate(&self, text: &str, to: &str) -> Result<deepl::Translation, Failure> {
        if characters(text) > MAX_TRANSLATION {
            return Err(failure("The text is too long for one translation.", false));
        }
        let key = match self.key(&Account::translator()).await {
            Ok(Some((key, _))) => key,
            Ok(None) => return Err(failure("Add a DeepL key to translate.", true)),
            Err(reason) => return Err(failure(&reason, true)),
        };
        let endpoint = self.endpoint.as_deref();
        let endpoint = endpoint.unwrap_or_else(|| deepl::endpoint(&key));
        deepl::translate(&self.client, endpoint, &key, text, to).await
    }
}

fn chat_failed(request: RequestId, failure: Failure) -> FromServices {
    FromServices::ChatFailed {
        request,
        message: failure.message,
        needs_key: failure.needs_key,
    }
}
