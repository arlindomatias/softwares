//! Online services. Nothing is sent without a message that asks for it.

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
    ApiKey, FromServices, KeyStatus, MAX_TRANSLATION, RequestId, ToServices, characters,
};
use reqwest::Client;
use tokio::sync::Mutex;
use tokio::sync::mpsc::{UnboundedReceiver, UnboundedSender, unbounded_channel};
use tokio::task::{AbortHandle, spawn_blocking};

use deepl::{Failure, failure};
use vault::{SystemVault, Vault};

/// The thread ends when the sender is dropped. Open requests end with it.
pub struct Services {
    pub sender: UnboundedSender<ToServices>,
    pub receiver: Receiver<FromServices>,
}

/// `wake` runs after each answer was sent. No connection opens at the start.
pub fn start(wake: impl Fn() + Send + Sync + 'static) -> Services {
    let service = Service {
        endpoint: None,
        client: deepl::client(Duration::from_secs(30)),
        vault: Arc::new(SystemVault),
        key: Mutex::new(Key::Unread),
        wake: Box::new(wake),
    };
    start_with(service)
}

fn start_with(service: Service) -> Services {
    let (sender, requests) = unbounded_channel();
    let (answers, receiver) = channel();
    thread::spawn(move || {
        let runtime = tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
            .expect("the runtime starts");
        runtime.block_on(run(Arc::new(service), requests, answers));
        // A question of the password store may still be open.
        runtime.shutdown_background();
    });
    Services { sender, receiver }
}

struct Service {
    /// Replaces the address of DeepL in tests.
    endpoint: Option<String>,
    client: Client,
    vault: Arc<dyn Vault>,
    /// The lock is held during work in the vault, so that work stays in order.
    key: Mutex<Key>,
    wake: Box<dyn Fn() + Send + Sync>,
}

enum Key {
    Unread,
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
            ToServices::Translate { request, .. } => Some(*request),
            _ => None,
        };
        let (service, answers) = (service.clone(), answers.clone());
        let task = tokio::spawn(async move {
            let answer = service.answer(message).await;
            let _ = answers.send(answer);
            (service.wake)();
        });
        open.retain(|_, task| !task.is_finished());
        if let Some(request) = request {
            open.insert(request, task.abort_handle());
        }
    }
}

impl Service {
    async fn answer(&self, message: ToServices) -> FromServices {
        match message {
            ToServices::CheckKey => FromServices::Key(self.check().await),
            ToServices::SetKey { key, remember } => {
                FromServices::Key(self.set(ApiKey(key.0.trim().into()), remember).await)
            }
            ToServices::RemoveKey => FromServices::Key(self.remove().await),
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

    async fn key(&self) -> Result<Option<(ApiKey, KeyStatus)>, String> {
        let mut key = self.key.lock().await;
        if let Key::Unread = *key {
            *key = match self.vault(|vault| vault.load()).await? {
                Some(saved) => Key::Known(saved, KeyStatus::Saved),
                None => Key::Missing,
            };
        }
        Ok(match &*key {
            Key::Known(key, status) => Some((key.clone(), status.clone())),
            _ => None,
        })
    }

    async fn check(&self) -> KeyStatus {
        match self.key().await {
            Ok(Some((_, status))) => status,
            Ok(None) => KeyStatus::Missing,
            Err(reason) => KeyStatus::Unavailable(reason),
        }
    }

    async fn set(&self, new: ApiKey, remember: bool) -> KeyStatus {
        let mut key = self.key.lock().await;
        let status = if remember {
            let copy = new.clone();
            match self.vault(move |vault| vault.save(&copy)).await {
                Ok(()) => KeyStatus::Saved,
                Err(reason) => KeyStatus::SessionOnly(Some(reason)),
            }
        } else {
            KeyStatus::SessionOnly(None)
        };
        *key = Key::Known(new, status.clone());
        status
    }

    async fn remove(&self) -> KeyStatus {
        let mut key = self.key.lock().await;
        *key = Key::Unread;
        match self.vault(|vault| vault.remove()).await {
            Ok(()) => {
                *key = Key::Missing;
                KeyStatus::Missing
            }
            Err(reason) => KeyStatus::Unavailable(reason),
        }
    }

    async fn translate(&self, text: &str, to: &str) -> Result<deepl::Translation, Failure> {
        if characters(text) > MAX_TRANSLATION {
            return Err(failure("The text is too long for one translation.", false));
        }
        let key = match self.key().await {
            Ok(Some((key, _))) => key,
            Ok(None) => return Err(failure("Add a DeepL key to translate.", true)),
            Err(reason) => return Err(failure(&reason, true)),
        };
        let endpoint = self.endpoint.as_deref();
        let endpoint = endpoint.unwrap_or_else(|| deepl::endpoint(&key));
        deepl::translate(&self.client, endpoint, &key, text, to).await
    }
}
