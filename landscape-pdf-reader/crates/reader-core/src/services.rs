//! Messages between the interface and the online services.

use std::fmt;

/// Where translations go, as shown to the user before anything is sent.
pub const TRANSLATOR: &str = "DeepL";

/// Shown together with the text. From the privacy policy and section 3.3.3 of
/// the terms of DeepL, read on 2026-12-23.
pub const TRANSLATOR_NOTICE: &str =
    "With a free key, DeepL may keep the text and use it to train its models.";

/// The most characters one request may hold. DeepL accepts 128 KiB, and a
/// character takes up to 4 bytes.
pub const MAX_TRANSLATION: usize = 30_000;

/// How the service counts the characters of `text`.
pub fn characters(text: &str) -> usize {
    text.chars().count()
}

/// An API key. Debug output never shows it.
#[derive(Clone, PartialEq, Eq)]
pub struct ApiKey(pub String);

impl fmt::Debug for ApiKey {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("ApiKey(hidden)")
    }
}

/// Chosen by the interface. It never uses one twice in a session.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct RequestId(pub u64);

pub enum ToServices {
    /// Asks for `Key`. This may make the system ask to unlock its password store.
    CheckKey,
    /// Answered by `Key`.
    SetKey {
        key: ApiKey,
        /// Keep it in the password store of the system, not only for this session.
        remember: bool,
    },
    /// Forgets the key here and in the password store. Answered by `Key`.
    RemoveKey,
    /// Sends `text` to `TRANSLATOR`. Only an explicit action of the user may
    /// cause it, after the text was shown.
    Translate {
        request: RequestId,
        text: String,
        /// A language code of the service, such as `PT-BR` or `EN-US`.
        to: String,
    },
    /// No answer follows for this request. The text may already have been sent.
    Cancel(RequestId),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum FromServices {
    Key(KeyStatus),
    Translated {
        request: RequestId,
        text: String,
        /// The code of the detected language.
        from: Option<String>,
    },
    TranslationFailed {
        request: RequestId,
        message: String,
        /// The user has to add or correct the key.
        needs_key: bool,
    },
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum KeyStatus {
    Missing,
    Saved,
    /// It is gone after the program ends. Holds the reason when it should have
    /// been saved.
    SessionOnly(Option<String>),
    /// The password store did not answer. A key for this session still works.
    Unavailable(String),
}
