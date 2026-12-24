//! Searches in the browser of the desktop. The reader itself sends nothing.

/// Google ignores the words after these.
const MAX_WORDS: usize = 32;
/// The most letters of a query.
pub const MAX_LETTERS: usize = 256;

/// The start of a query for a selected text.
pub fn query(text: &str) -> String {
    let words: Vec<_> = text.split_whitespace().take(MAX_WORDS).collect();
    let mut query = words.join(" ");
    if let Some((end, _)) = query.char_indices().nth(MAX_LETTERS) {
        // Not inside a word, unless the text has no spaces.
        let end = query[..end].rfind(' ').unwrap_or(end);
        query.truncate(end);
    }
    query
}

pub fn google(query: &str) -> String {
    let mut url = String::from("https://www.google.com/search?q=");
    for byte in query.trim().bytes() {
        if byte.is_ascii_alphanumeric() || b"-_.~".contains(&byte) {
            url.push(char::from(byte));
        } else {
            url.push_str(&format!("%{byte:02X}"));
        }
    }
    url
}

#[cfg(not(test))]
pub fn open(url: &str) -> Result<(), String> {
    if cfg!(windows) {
        // `start` of cmd would read the `&` in an address as a command.
        return launch("rundll32", &["url.dll,FileProtocolHandler", url]);
    }
    launch("xdg-open", &[url])
}

/// Tests never start a browser.
#[cfg(test)]
pub fn open(url: &str) -> Result<(), String> {
    if url.contains("fail") {
        return launch("/missing/browser", &[url]);
    }
    OPENED.lock().unwrap().push(url.into());
    Ok(())
}

#[cfg(test)]
pub static OPENED: std::sync::Mutex<Vec<String>> = std::sync::Mutex::new(Vec::new());

/// Runs a program and waits for its end, which can be when the browser closes.
fn launch(program: &str, arguments: &[&str]) -> Result<(), String> {
    use std::process::{Command, Stdio};
    let start = std::time::Instant::now();
    let status = Command::new(program)
        .args(arguments)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map_err(|error| format!("The browser could not be opened: {error}"))?;
    // A browser that ran for a while was opened, whatever its exit code is.
    if status.success() || start.elapsed().as_secs() >= 10 {
        return Ok(());
    }
    Err(format!("The browser could not be opened: {status}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_query_is_encoded_as_utf_8() {
        let url = google(" S\u{e3}o Paulo: 50% & \"caf\u{e9}\"?+#/a-b_c.d~\u{65e5} ");
        assert_eq!(
            url,
            "https://www.google.com/search?q=S%C3%A3o%20Paulo%3A%2050%25%20%26%20\
             %22caf%C3%A9%22%3F%2B%23%2Fa-b_c.d~%E6%97%A5"
        );
    }

    #[test]
    fn a_long_text_becomes_a_short_query_of_whole_words() {
        assert_eq!(query(" two\n lines  of text "), "two lines of text");
        assert_eq!(query(&"word ".repeat(100)).split(' ').count(), MAX_WORDS);
        let long = query(&"abcdefghijklmno ".repeat(30));
        assert!(long.len() <= MAX_LETTERS && long.ends_with("mno"));
        assert_eq!(query(&"\u{65e5}".repeat(999)).chars().count(), MAX_LETTERS);
    }

    #[test]
    fn a_failed_launch_is_reported_without_the_query() {
        assert_eq!(launch("true", &["secret"]), Ok(()));
        for program in ["false", "/missing/browser"] {
            let error = launch(program, &["secret"]).unwrap_err();
            assert!(error.starts_with("The browser could not be opened"));
            assert!(!error.contains("secret"));
        }
    }
}
