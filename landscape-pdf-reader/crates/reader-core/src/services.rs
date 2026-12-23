//! Messages between the interface and the online services.

use std::fmt;

/// Where translations go, as shown to the user before anything is sent.
pub const TRANSLATOR: &str = "Azure Translator (Microsoft)";

/// The most characters one request may hold.
pub const MAX_TRANSLATION: usize = 50_000;

/// How the service counts the characters of `text`, on the safe side.
pub fn characters(text: &str) -> usize {
    text.encode_utf16().count()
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
    /// Answered by `Key`. `region` is empty for a global Azure resource.
    SetKey {
        key: ApiKey,
        region: String,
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
        /// A language code of the service, such as `pt` or `en`.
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
