use super::*;
use std::io::{Read, Write};
use std::net::TcpListener;
use std::sync::Mutex as StdMutex;

use reader_core::services::ApiKey;

#[derive(Default)]
struct FakeVault {
    kept: StdMutex<Option<Credentials>>,
    locked: bool,
}

impl FakeVault {
    fn open(&self) -> Result<std::sync::MutexGuard<'_, Option<Credentials>>, String> {
        if self.locked {
            return Err("locked".into());
        }
        Ok(self.kept.lock().unwrap())
    }
}

impl Vault for FakeVault {
    fn load(&self) -> Result<Option<Credentials>, String> {
        Ok(self.open()?.clone())
    }
    fn save(&self, credentials: &Credentials) -> Result<(), String> {
        *self.open()? = Some(credentials.clone());
        Ok(())
    }
    fn remove(&self) -> Result<(), String> {
        *self.open()? = None;
        Ok(())
    }
}

/// Answers each connection with the next response and reports the requests.
fn server(responses: Vec<String>) -> (String, Receiver<String>) {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let endpoint = format!("http://{}", listener.local_addr().unwrap());
    let (seen, requests) = channel();
    thread::spawn(move || {
        for response in responses {
            let (mut stream, _) = listener.accept().unwrap();
            let mut request = Vec::new();
            let mut part = [0; 4096];
            loop {
                let text = String::from_utf8_lossy(&request).into_owned();
                if let Some((head, body)) = text.split_once("\r\n\r\n") {
                    let length = head
                        .lines()
                        .find_map(|line| {
                            let (name, value) = line.split_once(": ")?;
                            name.eq_ignore_ascii_case("content-length")
                                .then(|| value.parse::<usize>().unwrap())
                        })
                        .unwrap_or(0);
                    if body.len() >= length {
                        break;
                    }
                }
                let count = stream.read(&mut part).unwrap();
                assert!(count > 0);
                request.extend_from_slice(&part[..count]);
            }
            seen.send(String::from_utf8(request).unwrap()).unwrap();
            if response.is_empty() {
                // Never answers, and keeps the connection until the test ends.
                std::mem::forget(stream);
            } else {
                stream.write_all(response.as_bytes()).unwrap();
            }
        }
    });
    (endpoint, requests)
}

fn response(status: &str, body: &str) -> String {
    format!(
        "HTTP/1.1 {status}\r\nContent-Type: application/json\r\n\
         Content-Length: {}\r\nConnection: close\r\n\r\n{body}",
        body.len()
    )
}

fn services(endpoint: &str, vault: Arc<FakeVault>, timeout: u64) -> Services {
    start_with(Service {
        endpoint: endpoint.into(),
        client: azure::client(Duration::from_millis(timeout)),
        vault,
        key: Mutex::new(Key::Unread),
        wake: Box::new(|| {}),
    })
}

fn credentials(region: &str) -> Credentials {
    Credentials {
        key: ApiKey("secret-key".into()),
        region: region.into(),
    }
}

fn with_key(region: &str) -> Arc<FakeVault> {
    Arc::new(FakeVault {
        kept: StdMutex::new(Some(credentials(region))),
        locked: false,
    })
}

fn send(services: &Services, message: ToServices) {
    assert!(services.sender.send(message).is_ok());
}

fn next(services: &Services) -> FromServices {
    let wait = Duration::from_secs(10);
    services.receiver.recv_timeout(wait).unwrap()
}

fn translate(request: u64, text: &str) -> ToServices {
    ToServices::Translate {
        request: RequestId(request),
        text: text.into(),
        to: "pt".into(),
    }
}

const GOOD: &str = r#"[{"detectedLanguage":{"language":"en","score":1.0},
    "translations":[{"text":"Olá, “você”","to":"pt"}]}]"#;

#[test]
fn a_translation_sends_the_text_and_the_key_to_azure_only() {
    let (endpoint, requests) = server(vec![response("200 OK", GOOD); 2]);
    let regional = services(&endpoint, with_key("brazilsouth"), 5000);
    send(&regional, translate(1, "Hello, \"you\" & ação"));
    assert_eq!(
        next(&regional),
        FromServices::Translated {
            request: RequestId(1),
            text: "Olá, “você”".into(),
            from: Some("en".into()),
        }
    );
    let request = requests.recv().unwrap();
    let (head, body) = request.split_once("\r\n\r\n").unwrap();
    let head = head.to_lowercase();
    assert!(head.starts_with("post /translate?api-version=3.0&to=pt http/1.1"));
    assert!(head.contains("ocp-apim-subscription-key: secret-key"));
    assert!(head.contains("ocp-apim-subscription-region: brazilsouth"));
    assert!(head.contains("content-type: application/json"));
    assert_eq!(body, r#"[{"Text":"Hello, \"you\" & ação"}]"#);

    let global = services(&endpoint, with_key(""), 5000);
    send(&global, translate(1, "Hello"));
    next(&global);
    assert!(!requests.recv().unwrap().to_lowercase().contains("region"));
}

#[test]
fn refusals_are_explained_and_a_redirect_is_not_followed() {
    let error = |code: u32| format!(r#"{{"error":{{"code":{code},"message":"x"}}}}"#);
    let (target, reached) = server(vec![response("200 OK", GOOD)]);
    let redirect = format!(
        "HTTP/1.1 307 Temporary Redirect\r\nLocation: {target}/translate\r\n\
         Content-Length: 0\r\nConnection: close\r\n\r\n"
    );
    let cases = [
        (
            response("401 Unauthorized", &error(401000)),
            "refused the key",
            true,
        ),
        (response("403 Forbidden", &error(403001)), "used up", false),
        (
            response("403 Forbidden", &error(403000)),
            "does not allow",
            true,
        ),
        (
            response("429 Too Many Requests", &error(429001)),
            "Wait a minute",
            false,
        ),
        (response("503 Service Unavailable", ""), "Error 503", false),
        (response("200 OK", "[]"), "without a translation", false),
        (response("200 OK", "<html>"), "could not be read", false),
        (redirect, "Error 307", false),
    ];
    let (endpoint, _requests) = server(cases.iter().map(|case| case.0.clone()).collect());
    let services = services(&endpoint, with_key(""), 5000);
    for (index, (_, expected, key)) in cases.iter().enumerate() {
        send(&services, translate(index as u64, "Hello"));
        let FromServices::TranslationFailed {
            request,
            message,
            needs_key,
        } = next(&services)
        else {
            panic!("case {index} did not fail");
        };
        assert_eq!(request, RequestId(index as u64));
        assert!(message.contains(expected), "{message}");
        assert_eq!(needs_key, *key, "{message}");
    }
    assert!(reached.try_recv().is_err());
}

#[test]
fn an_unreachable_or_silent_service_fails_without_a_new_attempt() {
    let closed = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = format!("http://{}", closed.local_addr().unwrap());
    drop(closed);
    let offline = services(&address, with_key(""), 5000);
    send(&offline, translate(1, "Hello"));
    assert!(matches!(next(&offline),
        FromServices::TranslationFailed { message, .. } if message.contains("be reached")));

    let (endpoint, requests) = server(vec![String::new(), response("200 OK", GOOD)]);
    let silent = services(&endpoint, with_key(""), 300);
    send(&silent, translate(1, "Hello"));
    assert!(matches!(next(&silent),
        FromServices::TranslationFailed { message, .. } if message.contains("too long")));
    assert_eq!(requests.try_iter().count(), 1);
}

#[test]
fn a_canceled_request_gives_no_answer_and_others_continue() {
    let (endpoint, requests) = server(vec![String::new(), response("200 OK", GOOD)]);
    let services = services(&endpoint, with_key(""), 5000);
    send(&services, translate(1, "first"));
    requests.recv().unwrap();
    send(&services, ToServices::Cancel(RequestId(1)));
    send(&services, translate(2, "second"));
    assert!(matches!(
        next(&services),
        FromServices::Translated {
            request: RequestId(2),
            ..
        }
    ));
    assert!(services.receiver.try_recv().is_err());
}

#[test]
fn nothing_is_sent_without_a_key_or_with_too_much_text() {
    let (endpoint, requests) = server(vec![response("200 OK", GOOD)]);
    let services = services(&endpoint, Arc::default(), 5000);
    send(&services, translate(1, "Hello"));
    assert!(matches!(
        next(&services),
        FromServices::TranslationFailed {
            needs_key: true,
            ..
        }
    ));
    send(
        &services,
        ToServices::SetKey {
            key: ApiKey("a\nb".into()),
            region: String::new(),
            remember: false,
        },
    );
    next(&services);
    send(&services, translate(2, "Hello"));
    assert!(matches!(
        next(&services),
        FromServices::TranslationFailed {
            needs_key: true,
            ..
        }
    ));
    send(&services, translate(3, &"a".repeat(MAX_TRANSLATION + 1)));
    assert!(matches!(next(&services),
        FromServices::TranslationFailed { message, .. } if message.contains("too long")));
    assert!(requests.try_recv().is_err());
}

#[test]
fn the_key_is_kept_only_where_the_user_asked() {
    let vault = Arc::new(FakeVault::default());
    let services = services("http://127.0.0.1:9", vault.clone(), 5000);
    let set = |remember| ToServices::SetKey {
        key: ApiKey("secret-key".into()),
        region: String::new(),
        remember,
    };
    let steps = [
        (ToServices::CheckKey, KeyStatus::Missing, false),
        (set(false), KeyStatus::SessionOnly(None), false),
        (ToServices::CheckKey, KeyStatus::SessionOnly(None), false),
        (set(true), KeyStatus::Saved, true),
        (ToServices::CheckKey, KeyStatus::Saved, true),
        (ToServices::RemoveKey, KeyStatus::Missing, false),
        (ToServices::CheckKey, KeyStatus::Missing, false),
    ];
    for (message, status, kept) in steps {
        send(&services, message);
        assert_eq!(next(&services), FromServices::Key(status));
        assert_eq!(vault.kept.lock().unwrap().is_some(), kept);
    }
}

#[test]
fn a_locked_store_still_allows_a_key_for_this_session() {
    let (endpoint, _requests) = server(vec![response("200 OK", GOOD)]);
    let vault = Arc::new(FakeVault {
        locked: true,
        ..Default::default()
    });
    let services = services(&endpoint, vault, 5000);
    send(&services, ToServices::CheckKey);
    let locked = "locked".to_string();
    assert_eq!(
        next(&services),
        FromServices::Key(KeyStatus::Unavailable(locked.clone()))
    );
    send(
        &services,
        ToServices::SetKey {
            key: ApiKey("secret-key".into()),
            region: String::new(),
            remember: true,
        },
    );
    assert_eq!(
        next(&services),
        FromServices::Key(KeyStatus::SessionOnly(Some(locked)))
    );
    send(&services, translate(1, "Hello"));
    assert!(matches!(next(&services), FromServices::Translated { .. }));
}

#[test]
fn debug_output_hides_the_key() {
    assert!(!format!("{:?}", credentials("")).contains("secret"));
}

/// Checks the address, TLS and the error format. Sends only the word below.
#[test]
#[ignore = "uses the network"]
fn azure_refuses_a_wrong_key() {
    let services = services(azure::ENDPOINT, with_key(""), 20_000);
    send(&services, translate(1, "Hello"));
    let wait = Duration::from_secs(25);
    let answer = services.receiver.recv_timeout(wait).unwrap();
    assert!(
        matches!(&answer, FromServices::TranslationFailed { message, needs_key: true, .. }
            if message.contains("refused the key")),
        "{answer:?}"
    );
}
