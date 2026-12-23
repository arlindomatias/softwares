//! The translation of a selected text. Nothing is sent before `State::translate`.

use reader_core::selection::Selection;
use reader_core::services::{Account, ApiKey, FromServices, KeyStatus, RequestId, ToServices};
use reader_core::workspace::Effect;
use reader_core::{DocumentId, SubtabId};
use reader_services::UnboundedSender;

use crate::state::State;

/// Target languages of DeepL.
pub const LANGUAGES: [(&str, &str); 16] = [
    ("EN-US", "English (US)"),
    ("EN-GB", "English (UK)"),
    ("PT-BR", "Portuguese (Brazil)"),
    ("PT-PT", "Portuguese (Portugal)"),
    ("ES", "Spanish"),
    ("FR", "French"),
    ("DE", "German"),
    ("IT", "Italian"),
    ("NL", "Dutch"),
    ("PL", "Polish"),
    ("SV", "Swedish"),
    ("RU", "Russian"),
    ("UK", "Ukrainian"),
    ("JA", "Japanese"),
    ("KO", "Korean"),
    ("ZH-HANS", "Chinese (simplified)"),
];

pub struct Translator {
    sender: UnboundedSender<ToServices>,
    /// `None` until the services answer.
    pub key: Option<KeyStatus>,
    /// The field for the key is shown.
    pub editing_key: bool,
    pub to: &'static str,
    requests: u64,
    pub current: Option<Translation>,
}

/// It stays with the text that it was asked for.
pub struct Translation {
    pub document: DocumentId,
    subtab: SubtabId,
    selection: Selection,
    pub text: String,
    pub step: Step,
}

#[derive(Debug, PartialEq)]
pub enum Step {
    /// The user sees what would be sent.
    Asking,
    Sent(RequestId),
    Done {
        text: String,
        from: Option<String>,
    },
    Failed(String),
}

/// The language of the desktop, if DeepL has it. `locale` is like `pt_BR.UTF-8`.
fn language(locale: &str) -> &'static str {
    let locale = locale.split(['.', '@']).next().unwrap_or_default();
    let code = locale.replace('_', "-").to_uppercase();
    let codes = || LANGUAGES.iter().map(|(code, _)| *code);
    let short = code.split('-').next().unwrap_or_default();
    codes()
        .find(|known| *known == code)
        .or_else(|| codes().find(|known| known.split('-').next() == Some(short)))
        .unwrap_or("EN-US")
}

impl Translator {
    pub fn new(sender: UnboundedSender<ToServices>) -> Self {
        let locale = ["LC_ALL", "LC_MESSAGES", "LANG"]
            .iter()
            .filter_map(|name| std::env::var(name).ok())
            .find(|value| !value.is_empty());
        Self {
            sender,
            key: None,
            editing_key: false,
            to: language(&locale.unwrap_or_default()),
            requests: 0,
            current: None,
        }
    }

    /// Ends the request that is open, if there is one.
    pub fn stop(&mut self) {
        if let Some(Translation {
            step: Step::Sent(request),
            ..
        }) = self.current.take()
        {
            let _ = self.sender.send(ToServices::Cancel(request));
        }
    }
}

impl State {
    /// The translation of the text that the panel shows.
    pub fn translation(&self) -> Option<&Translation> {
        let excerpt = self.excerpt.as_ref()?;
        let current = self.translator.current.as_ref()?;
        let same = (current.subtab, current.selection) == (excerpt.subtab, excerpt.selection);
        same.then_some(current)
    }

    /// Shows what would be sent, and where. This may ask for the saved key.
    pub fn ask_translation(&mut self) -> Vec<Effect> {
        let Some(excerpt) = self.excerpt.as_ref().filter(|excerpt| excerpt.complete) else {
            return Vec::new();
        };
        let translator = &mut self.translator;
        translator.stop();
        translator.current = Some(Translation {
            document: excerpt.document,
            subtab: excerpt.subtab,
            selection: excerpt.selection,
            text: excerpt.text.clone(),
            step: Step::Asking,
        });
        // The store may have been unlocked since.
        if matches!(translator.key, None | Some(KeyStatus::Unavailable(_))) {
            translator.key = None;
            let _ = translator
                .sender
                .send(ToServices::CheckKey(Account::translator()));
        }
        vec![Effect::RepaintPanel]
    }

    /// Sends the text. Only the button that says so calls it.
    pub fn translate(&mut self) -> Vec<Effect> {
        if self.translation().is_none() {
            return Vec::new();
        }
        let translator = &mut self.translator;
        let Some(current) = &mut translator.current else {
            return Vec::new();
        };
        if matches!(current.step, Step::Sent(_)) {
            return Vec::new();
        }
        translator.requests += 1;
        let request = RequestId(translator.requests);
        let message = ToServices::Translate {
            request,
            text: current.text.clone(),
            to: translator.to.into(),
        };
        current.step = match translator.sender.send(message) {
            Ok(()) => Step::Sent(request),
            Err(_) => Step::Failed("Translation stopped working. Restart the reader.".into()),
        };
        vec![Effect::RepaintPanel]
    }

    /// Another language needs another request, so it asks again.
    pub fn translate_to(&mut self, to: &'static str) -> Vec<Effect> {
        self.translator.to = to;
        if self.translation().is_some() {
            return self.ask_translation();
        }
        vec![Effect::RepaintPanel]
    }

    pub fn close_translation(&mut self) -> Vec<Effect> {
        self.translator.stop();
        self.translator.editing_key = false;
        vec![Effect::RepaintPanel]
    }

    pub fn set_key(&mut self, key: ApiKey, remember: bool) -> Vec<Effect> {
        self.change_key(ToServices::SetKey {
            account: Account::translator(),
            key,
            remember,
        })
    }

    pub fn remove_key(&mut self) -> Vec<Effect> {
        self.change_key(ToServices::RemoveKey(Account::translator()))
    }

    fn change_key(&mut self, message: ToServices) -> Vec<Effect> {
        self.translator.key = None;
        self.translator.editing_key = false;
        let _ = self.translator.sender.send(message);
        if let Some(current) = &mut self.translator.current
            && matches!(current.step, Step::Failed(_))
        {
            current.step = Step::Asking;
        }
        vec![Effect::RepaintPanel]
    }

    pub fn receive_services(&mut self, message: FromServices) -> Vec<Effect> {
        let translator = &mut self.translator;
        let (answered, step) = match message {
            FromServices::Key(account, status) if account == Account::translator() => {
                translator.key = Some(status);
                return vec![Effect::RepaintPanel];
            }
            FromServices::Translated {
                request,
                text,
                from,
            } => (request, Step::Done { text, from }),
            FromServices::TranslationFailed {
                request,
                message,
                needs_key,
            } => {
                translator.editing_key |= needs_key;
                (request, Step::Failed(message))
            }
            other => {
                self.chat.receive(other);
                return vec![Effect::RepaintPanel];
            }
        };
        if let Some(current) = &mut translator.current
            && current.step == Step::Sent(answered)
        {
            current.step = step;
        }
        vec![Effect::RepaintPanel]
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_language_follows_the_desktop() {
        for (locale, expected) in [
            ("pt_BR.UTF-8", "PT-BR"),
            ("pt_PT@euro", "PT-PT"),
            ("de_AT.UTF-8", "DE"),
            ("en_AU.UTF-8", "EN-US"),
            ("zh_CN.UTF-8", "ZH-HANS"),
            ("C.UTF-8", "EN-US"),
            ("", "EN-US"),
        ] {
            assert_eq!(language(locale), expected, "{locale}");
        }
    }
}
