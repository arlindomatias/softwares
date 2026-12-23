//! Chat completions in the format of OpenAI, which other services accept too.

use std::time::Duration;

use reader_core::chat::{Message, Role, base_url, is_local};
use reader_core::services::{ApiKey, End, Endpoint};
use reqwest::header::{AUTHORIZATION, HeaderValue};
use reqwest::{Client, ClientBuilder, RequestBuilder, Response, StatusCode, redirect};
use serde::{Deserialize, Serialize};

use crate::deepl::{Failure, failure};

/// Limits for a hostile or broken service.
const MAX_ANSWER: usize = 1 << 20;
const MAX_LINE: usize = 1 << 20;
const MAX_ERROR: usize = 1 << 16;
const MAX_LIST: usize = 1 << 22;

#[derive(Serialize)]
struct Question<'a> {
    model: &'a str,
    messages: Vec<Entry<'a>>,
    stream: bool,
}

#[derive(Serialize)]
struct Entry<'a> {
    role: &'a str,
    content: &'a str,
}

#[derive(Deserialize)]
struct Chunk {
    #[serde(default)]
    choices: Vec<Choice>,
    error: Option<serde_json::Value>,
}

#[derive(Deserialize)]
struct Choice {
    #[serde(default)]
    delta: Delta,
    finish_reason: Option<String>,
}

#[derive(Default, Deserialize)]
struct Delta {
    content: Option<String>,
}

#[derive(Deserialize)]
struct Models {
    data: Vec<Model>,
}

#[derive(Deserialize)]
struct Model {
    id: String,
}

pub struct Clients {
    remote: Client,
    /// A proxy of the system would take the text off this computer.
    local: Client,
}

impl Clients {
    /// `silence` is the longest wait for the next piece. Models think before they
    /// write.
    pub fn new(silence: Duration) -> Self {
        let build = |builder: ClientBuilder| {
            builder
                // A redirect would take the key and the text to another address.
                .redirect(redirect::Policy::none())
                .connect_timeout(Duration::from_secs(10))
                .read_timeout(silence)
                .build()
                .expect("the HTTP client has a fixed configuration")
        };
        Self {
            remote: build(Client::builder()),
            local: build(Client::builder().no_proxy()),
        }
    }

    async fn send(
        &self,
        endpoint: &Endpoint,
        key: Option<&ApiKey>,
        request: impl FnOnce(&Client, String) -> RequestBuilder,
    ) -> Result<Response, Failure> {
        let base = base_url(&endpoint.base).map_err(|reason| failure(reason, false))?;
        let client = if is_local(&base) {
            &self.local
        } else {
            &self.remote
        };
        let mut request = request(client, base);
        if let Some(key) = key {
            let Ok(mut value) = HeaderValue::from_str(&format!("Bearer {}", key.0)) else {
                return Err(failure("The key has invalid characters.", true));
            };
            value.set_sensitive(true);
            request = request.header(AUTHORIZATION, value);
        }
        let answer = request.send().await.map_err(|e| network(endpoint, &e))?;
        if answer.status().is_success() {
            return Ok(answer);
        }
        let status = answer.status();
        let body = read(answer, MAX_ERROR).await.unwrap_or_default();
        Err(refused(endpoint, status, &String::from_utf8_lossy(&body)))
    }

    /// Calls `piece` with each part of the answer.
    pub async fn ask(
        &self,
        endpoint: &Endpoint,
        key: Option<&ApiKey>,
        messages: &[Message],
        piece: impl Fn(String),
    ) -> Result<End, Failure> {
        let role = |role| match role {
            Role::System => "system",
            Role::User => "user",
            Role::Assistant => "assistant",
        };
        let question = Question {
            model: &endpoint.model,
            messages: (messages.iter())
                .map(|message| Entry {
                    role: role(message.role),
                    content: &message.text,
                })
                .collect(),
            stream: true,
        };
        let post = |client: &Client, base| {
            let request = client.post(format!("{base}/chat/completions"));
            request.json(&question)
        };
        let mut answer = self.send(endpoint, key, post).await?;
        let unreadable = || {
            let text = format!("{} sent an answer that could not be read.", endpoint.name);
            failure(&text, false)
        };
        let (mut waiting, mut length, mut end) = (Vec::new(), 0, None);
        loop {
            let bytes = answer.chunk().await.map_err(|e| network(endpoint, &e))?;
            let last = bytes.is_none();
            waiting.extend_from_slice(&bytes.unwrap_or_default());
            if last {
                waiting.push(b'\n');
            }
            let mut done = 0;
            while let Some(size) = waiting[done..].iter().position(|byte| *byte == b'\n') {
                let line = String::from_utf8_lossy(&waiting[done..done + size]).into_owned();
                done += size + 1;
                let Some(data) = line.trim().strip_prefix("data:").map(str::trim) else {
                    continue;
                };
                if data == "[DONE]" {
                    return end.ok_or_else(unreadable);
                }
                let chunk: Chunk = serde_json::from_str(data).map_err(|_| unreadable())?;
                if chunk.error.is_some() {
                    let text = format!("{} stopped with an error. Try again.", endpoint.name);
                    return Err(failure(&text, false));
                }
                for choice in chunk.choices.into_iter().take(1) {
                    if let Some(text) = choice.delta.content.filter(|text| !text.is_empty()) {
                        length += text.len();
                        piece(text);
                    }
                    end = match choice.finish_reason.as_deref() {
                        None | Some("") => end,
                        Some("length") => Some(End::Cut),
                        Some("content_filter") => Some(End::Filtered),
                        Some(_) => Some(End::Complete),
                    };
                }
                if length > MAX_ANSWER {
                    return Ok(End::Cut);
                }
            }
            waiting.drain(..done);
            if waiting.len() > MAX_LINE {
                return Err(unreadable());
            }
            if last {
                let text = format!("The answer of {} ended early. Try again.", endpoint.name);
                return end.ok_or_else(|| failure(&text, false));
            }
        }
    }

    pub async fn models(
        &self,
        endpoint: &Endpoint,
        key: Option<&ApiKey>,
    ) -> Result<Vec<String>, Failure> {
        let get = |client: &Client, base| client.get(format!("{base}/models"));
        let answer = self.send(endpoint, key, get).await?;
        let body = read(answer, MAX_LIST).await;
        let list = body.and_then(|body| serde_json::from_slice::<Models>(&body).ok());
        let Some(list) = list else {
            let text = format!("{} sent no list of models. Type the name.", endpoint.name);
            return Err(failure(&text, false));
        };
        let name = |model: Model| {
            let id = model.id.strip_prefix("models/").unwrap_or(&model.id);
            id.to_owned()
        };
        let mut models: Vec<_> = list
            .data
            .into_iter()
            .map(name)
            .filter(|id| chats(id))
            .collect();
        models.sort();
        models.dedup();
        Ok(models)
    }
}

/// Leaves out models for sound, images and the like, as far as names tell.
fn chats(id: &str) -> bool {
    const OTHER: [&str; 14] = [
        "embedding",
        "tts",
        "image",
        "imagen",
        "veo",
        "live",
        "audio",
        "whisper",
        "dall-e",
        "moderation",
        "transcribe",
        "lyria",
        "robotics",
        "realtime",
    ];
    !OTHER.iter().any(|word| id.contains(word))
}

async fn read(mut answer: Response, limit: usize) -> Option<Vec<u8>> {
    let mut body = Vec::new();
    while let Some(bytes) = answer.chunk().await.ok()? {
        body.extend_from_slice(&bytes);
        if body.len() > limit {
            return None;
        }
    }
    Some(body)
}

/// The error itself is not shown, since it can hold the address.
fn network(endpoint: &Endpoint, error: &reqwest::Error) -> Failure {
    let name = &endpoint.name;
    let message = if error.is_timeout() {
        format!("{name} took too long to answer. Try again.")
    } else if error.is_connect() && is_local(&endpoint.base) {
        format!("{name} does not run on this computer.")
    } else if error.is_connect() {
        format!("{name} could not be reached. Check the internet connection.")
    } else {
        format!("The connection to {name} failed. Try again.")
    };
    failure(&message, false)
}

fn refused(endpoint: &Endpoint, status: StatusCode, body: &str) -> Failure {
    let (name, model) = (&endpoint.name, &endpoint.model);
    let body = body.to_lowercase();
    // Gemini answers a wrong key with 400.
    let key = status == 400 && (body.contains("api key") || body.contains("api_key"));
    let message = match status.as_u16() {
        401 => return failure(&format!("{name} refused the key."), true),
        _ if key => return failure(&format!("{name} refused the key."), true),
        402 => format!("The credit at {name} is used up."),
        403 => format!("{name} does not allow this key to use {model}."),
        404 => format!("{name} does not know the model {model}."),
        400 if body.contains("context") || body.contains("token") => {
            format!("The text is too long for {model}. Choose a smaller scope.")
        }
        413 => format!("The text is too long for {model}. Choose a smaller scope."),
        429 => format!(
            "The limit of {name} is reached. Wait a minute, choose another model, or check \
             your plan."
        ),
        500..=599 => format!("{name} is busy. Try again in a minute."),
        code => format!("{name} could not answer. Error {code}."),
    };
    failure(&message, false)
}
