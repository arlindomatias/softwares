use super::*;
use std::io::{Read, Write};
use std::net::TcpListener;
use std::sync::Mutex as StdMutex;

use reader_core::chat::{Message, Role};
use reader_core::services::{Account, ApiKey, End, Endpoint};

#[derive(Default)]
struct FakeVault {
    kept: StdMutex<HashMap<String, ApiKey>>,
    locked: bool,
}

impl FakeVault {
    fn open(&self) -> Result<std::sync::MutexGuard<'_, HashMap<String, ApiKey>>, String> {
        if self.locked {
            return Err("locked".into());
        }
        Ok(self.kept.lock().unwrap())
    }
}

impl Vault for FakeVault {
    fn load(&self, account: &str) -> Result<Option<ApiKey>, String> {
        Ok(self.open()?.get(account).cloned())
    }
    fn save(&self, account: &str, key: &ApiKey) -> Result<(), String> {
        self.open()?.insert(account.into(), key.clone());
        Ok(())
    }
    fn remove(&self, account: &str) -> Result<(), String> {
        self.open()?.remove(account);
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
    let endpoint = Some(endpoint.to_string());
    start_with(move || Service {
        endpoint,
        client: deepl::client(Duration::from_millis(timeout)),
        chat: chat::Clients::new(Duration::from_millis(timeout)),
        vault,
        keys: Mutex::default(),
    })
}

fn with_key() -> Arc<FakeVault> {
    Arc::new(FakeVault {
        kept: StdMutex::new([("deepl".into(), ApiKey("secret-key:fx".into()))].into()),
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
        to: "PT-BR".into(),
    }
}

const GOOD: &str = r#"{"translations":[
    {"detected_source_language":"EN","text":"Olá, “você”"}]}"#;

#[test]
fn a_translation_sends_only_the_text_the_language_and_the_key() {
    let (endpoint, requests) = server(vec![response("200 OK", GOOD)]);
    let services = services(&endpoint, with_key(), 5000);
    send(&services, translate(1, "Hello, \"you\" &\nação"));
    assert_eq!(
        next(&services),
        FromServices::Translated {
            request: RequestId(1),
            text: "Olá, “você”".into(),
            from: Some("EN".into()),
        }
    );
    let request = requests.recv().unwrap();
    let (head, body) = request.split_once("\r\n\r\n").unwrap();
    assert!(head.starts_with("POST /v2/translate HTTP/1.1"));
    let head = head.to_lowercase();
    assert!(head.contains("authorization: deepl-auth-key secret-key:fx"));
    assert!(head.contains("content-type: application/json"));
    assert_eq!(
        body,
        r#"{"text":["Hello, \"you\" &\nação"],"target_lang":"PT-BR","split_sentences":"nonewlines"}"#
    );
}

#[test]
fn free_and_paid_keys_have_their_own_address() {
    let address = |key: &str| deepl::endpoint(&ApiKey(key.into()));
    assert_eq!(address("a:fx"), "https://api-free.deepl.com");
    assert_eq!(address("a"), "https://api.deepl.com");
}

#[test]
fn refusals_are_explained_and_a_redirect_is_not_followed() {
    let (target, reached) = server(vec![response("200 OK", GOOD)]);
    let redirect = format!(
        "HTTP/1.1 307 Temporary Redirect\r\nLocation: {target}/v2/translate\r\n\
         Content-Length: 0\r\nConnection: close\r\n\r\n"
    );
    let cases = [
        (response("403 Forbidden", ""), "refused the key", true),
        (response("456 Quota Exceeded", ""), "used up", false),
        (response("413 Payload Too Large", ""), "too long", false),
        (response("429 Too Many Requests", ""), "is busy", false),
        (response("503 Service Unavailable", ""), "Error 503", false),
        (
            response("200 OK", r#"{"translations":[]}"#),
            "without a translation",
            false,
        ),
        (response("200 OK", "<html>"), "could not be read", false),
        (redirect, "Error 307", false),
    ];
    let (endpoint, _requests) = server(cases.iter().map(|case| case.0.clone()).collect());
    let services = services(&endpoint, with_key(), 5000);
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
    let offline = services(&address, with_key(), 5000);
    send(&offline, translate(1, "Hello"));
    assert!(matches!(next(&offline),
        FromServices::TranslationFailed { message, .. } if message.contains("be reached")));

    let (endpoint, requests) = server(vec![String::new(), response("200 OK", GOOD)]);
    let silent = services(&endpoint, with_key(), 300);
    send(&silent, translate(1, "Hello"));
    assert!(matches!(next(&silent),
        FromServices::TranslationFailed { message, .. } if message.contains("too long")));
    assert_eq!(requests.try_iter().count(), 1);
}

#[test]
fn a_canceled_request_gives_no_answer_and_others_continue() {
    let (endpoint, requests) = server(vec![String::new(), response("200 OK", GOOD)]);
    let services = services(&endpoint, with_key(), 5000);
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
            account: Account::translator(),
            key: ApiKey("a\nb".into()),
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
        account: Account::translator(),
        key: ApiKey("secret-key".into()),
        remember,
    };
    let steps = [
        (
            ToServices::CheckKey(Account::translator()),
            KeyStatus::Missing,
            false,
        ),
        (set(false), KeyStatus::SessionOnly(None), false),
        (
            ToServices::CheckKey(Account::translator()),
            KeyStatus::SessionOnly(None),
            false,
        ),
        (set(true), KeyStatus::Saved, true),
        (
            ToServices::CheckKey(Account::translator()),
            KeyStatus::Saved,
            true,
        ),
        (
            ToServices::RemoveKey(Account::translator()),
            KeyStatus::Missing,
            false,
        ),
        (
            ToServices::CheckKey(Account::translator()),
            KeyStatus::Missing,
            false,
        ),
    ];
    for (message, status, kept) in steps {
        send(&services, message);
        assert_eq!(
            next(&services),
            FromServices::Key(Account::translator(), status)
        );
        assert_eq!(vault.kept.lock().unwrap().contains_key("deepl"), kept);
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
    send(&services, ToServices::CheckKey(Account::translator()));
    let locked = "locked".to_string();
    assert_eq!(
        next(&services),
        FromServices::Key(
            Account::translator(),
            KeyStatus::Unavailable(locked.clone())
        )
    );
    send(
        &services,
        ToServices::SetKey {
            account: Account::translator(),
            key: ApiKey("secret-key".into()),
            remember: true,
        },
    );
    assert_eq!(
        next(&services),
        FromServices::Key(Account::translator(), KeyStatus::SessionOnly(Some(locked)))
    );
    send(&services, translate(1, "Hello"));
    assert!(matches!(next(&services), FromServices::Translated { .. }));
}

#[test]
fn debug_output_hides_the_key() {
    assert!(!format!("{:?}", ApiKey("secret".into())).contains("secret"));
}

/// Checks the address, TLS and the error format. Sends only the word below.
#[test]
#[ignore = "uses the network"]
fn deepl_refuses_a_wrong_key() {
    let services = services("https://api-free.deepl.com", with_key(), 20_000);
    send(&services, translate(1, "Hello"));
    let wait = Duration::from_secs(25);
    let answer = services.receiver.recv_timeout(wait).unwrap();
    assert!(
        matches!(&answer, FromServices::TranslationFailed { message, needs_key: true, .. }
            if message.contains("refused the key")),
        "{answer:?}"
    );
}

// Chat

fn endpoint(base: &str) -> Endpoint {
    Endpoint {
        name: "Stub".into(),
        base: base.into(),
        model: "small".into(),
        account: Account("stub".into()),
        needs_key: true,
    }
}

fn chat(request: u64, base: &str) -> ToServices {
    let message = |role, text: &str| Message {
        role,
        text: text.into(),
    };
    ToServices::Chat {
        request: RequestId(request),
        endpoint: endpoint(base),
        messages: vec![message(Role::System, "Rules"), message(Role::User, "Why?")],
    }
}

fn chat_vault() -> Arc<FakeVault> {
    Arc::new(FakeVault {
        kept: StdMutex::new([("stub".into(), ApiKey("chat-key".into()))].into()),
        locked: false,
    })
}

/// The text and how the answer ended.
fn answer(services: &Services) -> (String, FromServices) {
    let mut all = String::new();
    loop {
        match next(services) {
            FromServices::ChatText { text, .. } => all += &text,
            last => return (all, last),
        }
    }
}

fn done(request: u64, end: End) -> FromServices {
    FromServices::ChatDone {
        request: RequestId(request),
        end,
    }
}

fn event(text: &str, finish: &str) -> String {
    format!(
        "data: {{\"choices\":[{{\"delta\":{{\"content\":\"{text}\"}},\"finish_reason\":{finish}}}]}}\r\n\r\n"
    )
}

#[test]
fn a_chat_streams_the_answer_and_sends_only_what_it_got() {
    let body = format!(
        ": comment\n\ndata: {{\"choices\":[{{\"delta\":{{\"role\":\"assistant\"}}}}]}}\n\n{}{}{}data: [DONE]\n\n",
        event("Por\u{e7}\u{e3}o ", "null"),
        event("[p. 3]", "\"stop\""),
        "data: {\"choices\":[],\"usage\":{}}\n\n",
    );
    let (base, requests) = server(vec![response("200 OK", &body)]);
    let services = services(&base, chat_vault(), 5000);
    send(&services, chat(1, &base));
    let expected = ("Por\u{e7}\u{e3}o [p. 3]".into(), done(1, End::Complete));
    assert_eq!(answer(&services), expected);
    let request = requests.recv().unwrap();
    let (head, body) = request.split_once("\r\n\r\n").unwrap();
    assert!(head.starts_with("POST /chat/completions HTTP/1.1"));
    let head = head.to_lowercase();
    assert!(head.contains("authorization: bearer chat-key"));
    assert_eq!(
        body,
        r#"{"model":"small","messages":[{"role":"system","content":"Rules"},{"role":"user","content":"Why?"}],"stream":true}"#
    );
}

#[test]
fn an_answer_can_end_early() {
    let cases = [
        (event("a", "\"length\""), done(0, End::Cut)),
        (event("a", "\"content_filter\""), done(1, End::Filtered)),
    ];
    let broken = [
        (event("a", "null"), "ended early"),
        (event("a", "null") + "data: {oops}\n\n", "could not be read"),
        (
            event("a", "null") + "data: {\"error\":{\"message\":\"secret\"}}\n\n",
            "stopped with an error",
        ),
    ];
    let bodies = cases
        .iter()
        .map(|c| &c.0)
        .chain(broken.iter().map(|b| &b.0));
    let (base, _requests) = server(bodies.map(|body| response("200 OK", body)).collect());
    let services = services(&base, chat_vault(), 5000);
    for (index, (_, end)) in (0..).zip(cases) {
        send(&services, chat(index, &base));
        assert_eq!(answer(&services), ("a".into(), end));
    }
    for (_, expected) in broken {
        send(&services, chat(9, &base));
        let (text, last) = answer(&services);
        assert_eq!(text, "a");
        assert!(
            matches!(&last, FromServices::ChatFailed { message, .. } if message.contains(expected)),
            "{last:?}"
        );
    }
}

#[test]
fn chat_errors_are_explained_without_the_words_of_the_service() {
    let (target, reached) = server(vec![response("200 OK", "")]);
    let redirect = format!(
        "HTTP/1.1 307 Temporary Redirect\r\nLocation: {target}/chat/completions\r\n\
         Content-Length: 0\r\nConnection: close\r\n\r\n"
    );
    let gemini = r#"[{"error":{"code":400,"message":"API key not valid. LEAK"}}]"#;
    let cases = [
        (
            response("401 Unauthorized", "LEAK"),
            "refused the key",
            true,
        ),
        (response("400 Bad Request", gemini), "refused the key", true),
        (
            response("400 Bad Request", "maximum context length LEAK"),
            "too long for small",
            false,
        ),
        (response("400 Bad Request", "LEAK"), "Error 400", false),
        (response("403 Forbidden", ""), "does not allow", false),
        (
            response("404 Not Found", ""),
            "does not know the model small",
            false,
        ),
        (
            response("429 Too Many Requests", ""),
            "limit of Stub",
            false,
        ),
        (response("503 Service Unavailable", ""), "is busy", false),
        (redirect, "Error 307", false),
    ];
    let (base, _requests) = server(cases.iter().map(|case| case.0.clone()).collect());
    let services = services(&base, chat_vault(), 5000);
    for (_, expected, key) in &cases {
        send(&services, chat(1, &base));
        let (_, last) = answer(&services);
        let FromServices::ChatFailed {
            message, needs_key, ..
        } = last
        else {
            panic!("{expected}: {last:?}");
        };
        assert!(
            message.contains(expected) && !message.contains("LEAK"),
            "{message}"
        );
        assert_eq!(needs_key, *key, "{message}");
    }
    assert!(reached.try_recv().is_err());
}

#[test]
fn a_chat_stops_when_it_is_canceled_or_silent() {
    let (base, requests) = server(vec![String::new(), String::new()]);
    let services = services(&base, chat_vault(), 400);
    send(&services, chat(1, &base));
    requests.recv().unwrap();
    send(&services, ToServices::Cancel(RequestId(1)));
    send(&services, chat(2, &base));
    let last = answer(&services).1;
    assert!(
        matches!(&last, FromServices::ChatFailed { request: RequestId(2), message, .. }
            if message.contains("too long")),
        "{last:?}"
    );
    assert!(services.receiver.try_recv().is_err());
}

#[test]
fn a_chat_needs_a_key_only_where_the_service_does() {
    let ok = event("a", "\"stop\"");
    let (base, requests) = server(vec![response("200 OK", &ok)]);
    // The key of the translator must not go to another service.
    let services = services(&base, with_key(), 5000);
    send(&services, chat(1, &base));
    assert!(matches!(
        next(&services),
        FromServices::ChatFailed {
            needs_key: true,
            ..
        }
    ));
    assert!(requests.try_recv().is_err());
    let ToServices::Chat {
        request,
        mut endpoint,
        messages,
    } = chat(2, &base)
    else {
        unreachable!()
    };
    endpoint.needs_key = false;
    let free = ToServices::Chat {
        request,
        endpoint,
        messages,
    };
    send(&services, free);
    assert_eq!(answer(&services).1, done(2, End::Complete));
    let request = requests.recv().unwrap().to_lowercase();
    assert!(!request.contains("authorization"));
}

#[test]
fn an_unsafe_address_is_never_reached() {
    let services = services("", chat_vault(), 400);
    send(&services, chat(1, "http://example.com/v1"));
    assert!(matches!(next(&services),
        FromServices::ChatFailed { message, .. } if message.contains("http://")));
}

#[test]
fn the_list_holds_the_models_that_can_chat() {
    let body = r#"{"object":"list","data":[{"id":"models/b-pro"},{"id":"a-mini","owned_by":"x"},
        {"id":"models/b-embedding-2"},{"id":"a-tts"}]}"#;
    let (base, requests) = server(vec![response("200 OK", body), response("200 OK", "{}")]);
    let services = services(&base, chat_vault(), 5000);
    for _ in 0..2 {
        let ask = ToServices::Models {
            request: RequestId(1),
            endpoint: endpoint(&base),
        };
        send(&services, ask);
    }
    let mut answers = [next(&services), next(&services)];
    answers.sort_by_key(|answer| matches!(answer, FromServices::ChatFailed { .. }));
    let models = FromServices::Models {
        request: RequestId(1),
        models: vec!["a-mini".into(), "b-pro".into()],
    };
    assert_eq!(answers[0], models);
    assert!(matches!(&answers[1],
        FromServices::ChatFailed { message, .. } if message.contains("Type the name")));
    assert!(requests.recv().unwrap().starts_with("GET /models "));
}

/// Checks the address, TLS and the error format. Sends only two short words.
#[test]
#[ignore = "uses the network"]
fn chat_services_refuse_a_wrong_key() {
    for provider in &reader_core::chat::PROVIDERS[..3] {
        let services = services("", chat_vault(), 20_000);
        let ToServices::Chat {
            request,
            mut endpoint,
            messages,
        } = chat(1, provider.base)
        else {
            unreachable!()
        };
        endpoint.model = provider.model.into();
        let ask = ToServices::Chat {
            request,
            endpoint,
            messages,
        };
        send(&services, ask);
        let answer = services.receiver.recv_timeout(Duration::from_secs(25));
        assert!(
            matches!(
                &answer,
                Ok(FromServices::ChatFailed {
                    needs_key: true,
                    ..
                })
            ),
            "{}: {answer:?}",
            provider.name
        );
    }
}
