//! Azure Translator, API version 3.0.

use std::time::Duration;

use reqwest::header::HeaderValue;
use reqwest::{Client, StatusCode, redirect};
use serde::{Deserialize, Serialize};

use crate::vault::Credentials;

pub const ENDPOINT: &str = "https://api.cognitive.microsofttranslator.com";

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
struct Source<'a> {
    #[serde(rename = "Text")]
    text: &'a str,
}

#[derive(Deserialize)]
struct Answer {
    #[serde(rename = "detectedLanguage")]
    detected: Option<Detected>,
    translations: Vec<Target>,
}

#[derive(Deserialize)]
struct Detected {
    language: String,
}

#[derive(Deserialize)]
struct Target {
    text: String,
}

#[derive(Deserialize)]
struct Problem {
    error: ProblemCode,
}

#[derive(Deserialize)]
struct ProblemCode {
    code: u32,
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
    credentials: &Credentials,
    text: &str,
    to: &str,
) -> Result<Translation, Failure> {
    let (Ok(mut key), Ok(region)) = (
        HeaderValue::from_str(&credentials.key.0),
        HeaderValue::from_str(&credentials.region),
    ) else {
        return Err(failure(
            "The key or the region has invalid characters.",
            true,
        ));
    };
    key.set_sensitive(true);
    let mut request = client
        .post(format!("{endpoint}/translate"))
        .query(&[("api-version", "3.0"), ("to", to)])
        .header("Ocp-Apim-Subscription-Key", key)
        .json(&[Source { text }]);
    if !region.is_empty() {
        request = request.header("Ocp-Apim-Subscription-Region", region);
    }
    let answer = request.send().await.map_err(network)?;
    let status = answer.status();
    if !status.is_success() {
        let code = answer.json::<Problem>().await.ok().map(|p| p.error.code);
        return Err(refused(status, code));
    }
    let answers = answer.json::<Vec<Answer>>().await.map_err(network)?;
    let unexpected = || failure("Azure sent an answer without a translation.", false);
    let answer = answers.into_iter().next().ok_or_else(unexpected)?;
    let target = answer.translations.into_iter().next();
    Ok(Translation {
        text: target.ok_or_else(unexpected)?.text,
        from: answer.detected.map(|detected| detected.language),
    })
}

/// The error itself is not shown, since it can hold the address.
fn network(error: reqwest::Error) -> Failure {
    let message = if error.is_timeout() {
        "Azure took too long to answer. Try again."
    } else if error.is_connect() {
        "Azure could not be reached. Check the internet connection."
    } else if error.is_decode() {
        "Azure sent an answer that could not be read."
    } else {
        "The connection to Azure failed. Try again."
    };
    failure(message, false)
}

fn refused(status: StatusCode, code: Option<u32>) -> Failure {
    match (status, code) {
        (StatusCode::UNAUTHORIZED, _) => {
            failure("Azure refused the key. Check the key and the region.", true)
        }
        (StatusCode::FORBIDDEN, Some(403001)) => {
            failure("The free translations of this month are used up.", false)
        }
        (StatusCode::FORBIDDEN, _) => failure("Azure does not allow this key to translate.", true),
        (StatusCode::TOO_MANY_REQUESTS, _) => {
            failure("Too much text in a short time. Wait a minute.", false)
        }
        _ => {
            let code = code.unwrap_or(status.as_u16().into());
            failure(&format!("Azure could not translate. Error {code}."), false)
        }
    }
}
