//! T11 and T12 for language packs, from the button to the findings. The
//! server runs on this computer, and its packs are made up.

use std::collections::HashMap;
use std::io::{BufRead, BufReader, Write};
use std::net::TcpListener;
use std::sync::Mutex;

use minisign::{KeyAlgorithm, KeyPair};
use nativefy_resources::{PublicKey, Source};
use sha2::{Digest, Sha256};

use super::super::packs::Act;
use super::review::checked;
use super::*;

const WORDS: &str = "proteen\nprotien\n";

struct Server {
    files: Arc<Mutex<HashMap<String, Vec<u8>>>>,
    requests: Arc<Mutex<Vec<String>>>,
    source: Arc<Source>,
    pair: KeyPair,
}

impl Server {
    fn new() -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        let files: Arc<Mutex<HashMap<String, Vec<u8>>>> = Arc::default();
        let requests: Arc<Mutex<Vec<String>>> = Arc::default();
        let (served, seen) = (Arc::clone(&files), Arc::clone(&requests));
        std::thread::spawn(move || {
            for stream in listener.incoming() {
                let mut stream = stream.unwrap();
                let mut lines = BufReader::new(stream.try_clone().unwrap()).lines();
                let first = lines.next().unwrap().unwrap();
                while !lines.next().unwrap().unwrap().is_empty() {}
                let path = first.split(' ').nth(1).unwrap()[1..].to_owned();
                let body = served.lock().unwrap().get(&path).cloned();
                seen.lock().unwrap().push(path);
                let (code, body) = body.map_or((404, Vec::new()), |body| (200, body));
                let size = body.len();
                let head = "Connection: close\r\nContent-Length:";
                _ = write!(stream, "HTTP/1.1 {code} X\r\n{head} {size}\r\n\r\n");
                _ = stream.write_all(&body);
            }
        });
        Self {
            files,
            requests,
            source: Arc::new(Source::loopback(port)),
            pair: KeyPair::generate_unencrypted_keypair(KeyAlgorithm::Ed25519).unwrap(),
        }
    }

    fn put(&self, name: &str, body: impl Into<Vec<u8>>) {
        self.files.lock().unwrap().insert(name.into(), body.into());
    }

    /// Publishes one pack. The version is also the serial.
    fn publish(&self, version: u32, words: &str, min_app: &str) {
        let catalog = format!(
            "schema = 1\nserial = {version}\npublished = \"2026-12-30\"\n\
             app = {{ version = \"99.0.0\", notes = \"https://example.org/new\" }}\n\
             [[packs]]\nid = \"bio\"\nversion = {version}\ntitle = \"Bio\"\n\
             purpose = \"Made up words.\"\nsource = \"None\"\nlicense = \"MIT\"\n\
             attribution = \"None\"\nkind = \"words\"\nformat = 1\nmin_app = \"{min_app}\"\n\
             file = \"bio-{version}\"\nsize = {}\nsha256 = \"{:x}\"\n",
            words.len(),
            Sha256::digest(words)
        );
        let (pk, sk) = (&self.pair.pk, &self.pair.sk);
        let signature = minisign::sign(Some(pk), sk, catalog.as_bytes(), None, None).unwrap();
        self.put("catalog.toml.minisig", signature.into_string());
        self.put("catalog.toml", catalog);
        self.put(&format!("bio-{version}"), words);
    }

    /// Online, with the page open. The server and its key are trusted.
    fn connect(&self, app: &mut App) {
        let key = PublicKey::from_base64(&self.pair.pk.to_base64()).unwrap();
        app.editor.packs.source = Some(Arc::clone(&self.source));
        app.editor.packs.keys = vec![key];
        app.send(Message::ToggleSettings);
        app.send(Message::List(List::Packs));
        app.editor.network.set_strict(false);
    }

    fn requests(&self) -> usize {
        self.requests.lock().unwrap().len()
    }
}

fn press(app: &mut App, button: &str) {
    let rows = app.editor.packs.rows();
    let index = rows.iter().position(|row| row.1 == button).expect(button);
    app.send(Message::RemoveTerm(Some(index)));
}

fn offers(app: &App, button: &str) -> bool {
    app.editor.packs.rows().iter().any(|row| row.1 == button)
}

fn words(app: &App) -> Vec<&str> {
    let packs = &app.editor.worker.config().packs;
    packs.iter().map(|pack| &**pack).collect()
}

#[test]
fn nothing_goes_online_without_a_press_or_in_strict_mode() {
    let server = Server::new();
    server.publish(1, WORDS, "0.1.0");
    let mut app = App::new();
    server.connect(&mut app);
    app.send(Message::ToggleSettings);
    app.send(Message::ToggleSettings);
    app.type_in("text");
    assert_eq!(server.requests(), 0);
    app.editor.network.set_strict(true);
    press(&mut app, "Check for updates");
    assert!(notice(&app).contains("Strict Offline Mode is on"));
    assert_eq!(server.requests(), 0);
    assert!(!app.editor.packs.busy);
    app.editor.network.set_strict(false);
    press(&mut app, "Check for updates");
    assert_eq!(server.requests(), 2, "the catalog and its signature only");
    app.editor.network.set_strict(true);
    press(&mut app, "Install");
    assert_eq!(server.requests(), 2);
    assert!(words(&app).is_empty());
}

#[test]
fn a_pack_teaches_words_and_each_step_can_be_taken_back() {
    let server = Server::new();
    server.publish(1, WORDS, "0.1.0");
    let mut app = App::new();
    app.paste("The proteen and enzime bind teh cell.");
    server.connect(&mut app);
    let mut checked = checked(app);
    assert_eq!(checked.found(), ["proteen", "enzime", "teh"]);
    let app = &mut checked.app;
    press(app, "Check for updates");
    press(app, "Install");
    assert!(
        notice(app).contains("Bio 1 is installed."),
        "{}",
        notice(app)
    );
    checked.settle();
    assert_eq!(checked.found(), ["enzime", "teh"]);

    server.publish(2, "enzime\n", "0.1.0");
    let app = &mut checked.app;
    press(app, "Check for updates");
    press(app, "Update");
    checked.settle();
    assert_eq!(checked.found(), ["proteen", "teh"]);
    press(&mut checked.app, "Use it");
    checked.settle();
    assert_eq!(checked.found(), ["enzime", "teh"]);
    press(&mut checked.app, "Turn off");
    checked.settle();
    assert_eq!(checked.found(), ["proteen", "enzime", "teh"]);
    press(&mut checked.app, "Turn on");

    // It is there after a restart, and gone after the removal.
    let (again, _) = Editor::boot(Ok(dirs(&checked.app.folder)));
    assert_eq!(&*again.worker.config().packs[0], WORDS);
    let app = &mut checked.app;
    press(app, "Remove");
    assert!(words(app).is_empty() && offers(app, "Install"));
}

/// The acceptance of NAT-019.
#[test]
fn both_variants_still_work_after_failed_updates() {
    let server = Server::new();
    server.publish(1, WORDS, "0.1.0");
    let mut app = App::new();
    app.paste("The proteen has a colour and a color.");
    server.connect(&mut app);
    press(&mut app, "Check for updates");
    press(&mut app, "Install");

    // A cut file, another file, no file, a strange catalog and an old one.
    server.publish(2, "enzime\n", "0.1.0");
    press(&mut app, "Check for updates");
    for body in ["enz", "enzimm\n"] {
        server.put("bio-2", body);
        press(&mut app, "Update");
        assert!(notice(&app).contains("Nothing was changed"));
        assert_eq!(words(&app), [WORDS]);
    }
    server.files.lock().unwrap().remove("bio-2");
    press(&mut app, "Update");
    assert!(notice(&app).contains("no such file"), "{}", notice(&app));
    server.put("catalog.toml", "serial = 9");
    press(&mut app, "Check for updates");
    assert!(notice(&app).contains("signature"), "{}", notice(&app));
    server.publish(1, WORDS, "0.1.0");
    press(&mut app, "Check for updates");
    assert!(notice(&app).contains("older"), "{}", notice(&app));
    assert_eq!(words(&app), [WORDS]);

    let mut checked = checked(app);
    assert_eq!(checked.found(), ["colour"]);
    checked.app.send(Message::Dialect(Dialect::EnGb));
    checked.settle();
    assert_eq!(checked.found(), ["color"]);

    // A pack that is damaged on disk leaves only its own words out.
    let file = checked.app.folder.path().join("data/packs/bio/1.words");
    fs::write(file, "garbage").unwrap();
    let mut app = App::new();
    app.editor = Editor::boot(Ok(dirs(&checked.app.folder))).0;
    assert!(notice(&app).contains("Bio cannot be used"));
    server.connect(&mut app);
    app.paste("The proteen has a color.");
    let mut again = super::review::checked(app);
    assert_eq!(again.found(), ["proteen", "color"]);
    // The catalog can repair it.
    server.publish(3, WORDS, "0.1.0");
    press(&mut again.app, "Check for updates");
    press(&mut again.app, "Update");
    assert_eq!(words(&again.app), [WORDS]);
}

#[test]
fn what_cannot_be_installed_says_so() {
    let server = Server::new();
    server.publish(1, WORDS, "98.0.0");
    let mut app = App::new();
    server.connect(&mut app);
    press(&mut app, "Check for updates");
    let rows = app.editor.packs.rows();
    assert_eq!(rows.len(), 3);
    assert!(rows[1].0.contains("Nativefy 99.0.0 is available"));
    assert!(rows[2].0.contains("needs a newer Nativefy") && rows[2].2 == Act::Nothing);
    press(&mut app, "Copy the address");
    assert_eq!(app.clipboard.as_deref(), Some("https://example.org/new"));
    assert!(!app.folder.path().join("data/packs/bio").exists());
}

#[test]
fn the_page_works_by_mouse() {
    let server = Server::new();
    let mut app = App::new();
    server.connect(&mut app);
    let messages: Vec<Message> = {
        let mut ui = simulator(app.editor.view());
        ui.click("Check for updates").unwrap();
        ui.into_messages().collect()
    };
    messages.into_iter().for_each(|m| app.send(m));
    assert_eq!(server.requests(), 1);
    assert!(notice(&app).contains("no such file"));
}
