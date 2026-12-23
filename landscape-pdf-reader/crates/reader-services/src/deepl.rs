//! DeepL API, version 2.

use std::time::Duration;

use reader_core::services::ApiKey;
use reqwest::header::{AUTHORIZATION, HeaderValue};
use reqwest::{Client, StatusCode, redirect};
use serde::{Deserialize, Serialize};

pub struct Translation {
    pub text: String,
    pub from: Option<String>,
}

#[derive(Debug)]
pub struct Failure {
    pub message: String,
    pub needs_key: bool,
}

pub fn failure(message: &str, needs_key: bool) -> Failure {
    Failure {
        message: message.into(),
        needs_key,
    }
}

#[derive(Serialize)]
struct Question<'a> {
    text: [&'a str; 1],
    target_lang: &'a str,
    /// The lines of a page end inside sentences.
    split_sentences: &'a str,
}

#[derive(Deserialize)]
struct Answer {
    translations: Vec<Target>,
}

#[derive(Deserialize)]
struct Target {
    detected_source_language: Option<String>,
    text: String,
}

/// Free keys have an address of their own.
pub fn endpoint(key: &ApiKey) -> &'static str {
    if key.0.ends_with(":fx") {
        "https://api-free.deepl.com"
    } else {
        "https://api.deepl.com"
    }
}

pub fn client(timeout: Duration) -> Client {
    Client::builder()
        // A redirect would take the key and the text to another address.
        .redirect(redirect::Policy::none())
        .connect_timeout(Duration::from_secs(10))
        .timeout(timeout)
        .build()
        .expect("the HTTP client has a fixed configuration")
}

pub async fn translate(
    client: &Client,
    endpoint: &str,
    key: &ApiKey,
    text: &str,
    to: &str,
) -> Result<Translation, Failure> {
    let Ok(mut authorization) = HeaderValue::from_str(&format!("DeepL-Auth-Key {}", key.0)) else {
        return Err(failure("The key has invalid characters.", true));
    };
    authorization.set_sensitive(true);
    let question = Question {
        text: [text],
        target_lang: to,
        split_sentences: "nonewlines",
    };
    let answer = client
        .post(format!("{endpoint}/v2/translate"))
        .header(AUTHORIZATION, authorization)
        .json(&question)
        .send()
        .await
        .map_err(network)?;
    if !answer.status().is_success() {
        return Err(refused(answer.status()));
    }
    let answer = answer.json::<Answer>().await.map_err(network)?;
    match answer.translations.into_iter().next() {
        Some(target) => Ok(Translation {
            text: target.text,
            from: target.detected_source_language,
        }),
        None => Err(failure(
            "DeepL sent an answer without a translation.",
            false,
        )),
    }
}

/// The error itself is not shown, since it can hold the address.
fn network(error: reqwest::Error) -> Failure {
    let message = if error.is_timeout() {
        "DeepL took too long to answer. Try again."
    } else if error.is_connect() {
        "DeepL could not be reached. Check the internet connection."
    } else if error.is_decode() {
        "DeepL sent an answer that could not be read."
    } else {
        "The connection to DeepL failed. Try again."
    };
    failure(message, false)
}

fn refused(status: StatusCode) -> Failure {
    match status.as_u16() {
        401 | 403 => failure("DeepL refused the key.", true),
        413 => failure("The text is too long for one translation.", false),
        429 | 529 => failure("DeepL is busy. Try again in a minute.", false),
        456 => failure("The translations of this month are used up.", false),
        code => {
            let message = format!("DeepL could not translate. Error {code}.");
            failure(&message, false)
        }
    }
}
