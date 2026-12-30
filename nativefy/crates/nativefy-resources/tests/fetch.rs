//! T12 for downloads, against a server on this computer.

use std::io::{BufRead, BufReader, Write};
use std::net::{TcpListener, TcpStream};
use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering::SeqCst};
use std::thread;

use minisign::{KeyAlgorithm, KeyPair};
use nativefy_core::{NetworkPolicy, Permit, Purpose};
use nativefy_resources::{Entry, Error, PublicKey, Source, Store};
use sha2::{Digest, Sha256};

const WORDS: &str = "one\ntwo\n";
const SHA256: &str = "c3f9c8c283a2b1f2f1896f27a01cbe3cddc0c9d93f752e4639035a0f5b36f6e8";

/// Answers each request with `answer`, and counts them.
fn serve(answer: impl Fn(&str, &mut TcpStream) + Send + 'static) -> (Source, Arc<AtomicUsize>) {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let source = Source::loopback(listener.local_addr().unwrap().port());
    let count = Arc::new(AtomicUsize::new(0));
    let requests = Arc::clone(&count);
    thread::spawn(move || {
        for stream in listener.incoming() {
            let mut stream = stream.unwrap();
            let mut lines = BufReader::new(stream.try_clone().unwrap()).lines();
            let first = lines.next().unwrap().unwrap();
            while !lines.next().unwrap().unwrap().is_empty() {}
            requests.fetch_add(1, SeqCst);
            answer(first.split(' ').nth(1).unwrap(), &mut stream);
        }
    });
    (source, count)
}

/// Announces `size` bytes and sends `body`.
fn send(stream: &mut TcpStream, size: usize, body: &str) {
    let head = "HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length:";
    _ = write!(stream, "{head} {size}\r\n\r\n{body}");
}

fn permit(purpose: Purpose) -> Permit {
    NetworkPolicy::new(false).permit(purpose).unwrap()
}

fn entry() -> Entry {
    Entry {
        id: "bio".into(),
        version: 1,
        title: String::new(),
        purpose: String::new(),
        source: String::new(),
        license: String::new(),
        attribution: String::new(),
        kind: "words".into(),
        format: 1,
        min_app: "0.1.0".to_owned().try_into().unwrap(),
        file: "bio-1.words".into(),
        size: WORDS.len() as u64,
        sha256: SHA256.into(),
    }
}

#[test]
fn a_catalog_and_its_pack_arrive_through_a_redirect() {
    let pair = KeyPair::generate_unencrypted_keypair(KeyAlgorithm::Ed25519).unwrap();
    let key = PublicKey::from_base64(&pair.pk.to_base64()).unwrap();
    let catalog = "schema = 1\nserial = 7\npublished = \"2026-12-30\"\n\
                   app = { version = \"0.4.0\", notes = \"https://example.org\" }\n";
    let signature = minisign::sign(Some(&pair.pk), &pair.sk, catalog.as_bytes(), None, None)
        .unwrap()
        .into_string();
    let (source, _) = serve(move |path, stream| match path {
        "/catalog.toml" => send(stream, catalog.len(), catalog),
        "/catalog.toml.minisig" => send(stream, signature.len(), &signature),
        "/bio-1.words" => {
            let head = "HTTP/1.1 302 Found\r\nConnection: close\r\nContent-Length: 0";
            write!(stream, "{head}\r\nLocation: /other\r\n\r\n").unwrap();
        }
        "/other" => send(stream, WORDS.len(), WORDS),
        path => panic!("{path}"),
    });
    let found = source.catalog(&permit(Purpose::Catalog), &[key]).unwrap();
    assert_eq!(found.serial, 7);
    assert_eq!(found.app.unwrap().version.to_string(), "0.4.0");
    let nobody = source.catalog(&permit(Purpose::Catalog), &[]);
    assert_eq!(nobody, Err(Error::Untrusted));

    let bytes = source
        .pack(&entry(), &permit(Purpose::PackageDownload))
        .unwrap();
    let home = tempfile::tempdir().unwrap();
    let mut store = Store::open(home.path(), "0.3.0".to_owned().try_into().unwrap());
    store.install(&entry(), bytes).unwrap();
    assert_eq!(store.load("bio").unwrap(), WORDS);
}

#[test]
fn strict_mode_stops_before_the_first_connection() {
    let (source, requests) = serve(|_, stream| send(stream, WORDS.len(), WORDS));
    let policy = NetworkPolicy::new(false);
    let permit = policy.permit(Purpose::PackageDownload).unwrap();
    policy.set_strict(true);
    assert_eq!(source.pack(&entry(), &permit), Err(Error::Cancelled));
    assert_eq!(source.catalog(&permit, &[]), Err(Error::Cancelled));
    assert_eq!(requests.load(SeqCst), 0);
    assert!(policy.permit(Purpose::Catalog).is_err());
}

#[test]
fn strict_mode_stops_a_running_download() {
    let policy = NetworkPolicy::new(false);
    let permit = policy.permit(Purpose::PackageDownload).unwrap();
    let (source, requests) = serve(move |_, stream| {
        send(stream, WORDS.len(), &WORDS[..4]);
        policy.set_strict(true);
        _ = stream.write_all(&WORDS.as_bytes()[4..]);
    });
    assert_eq!(source.pack(&entry(), &permit), Err(Error::Cancelled));
    // The next one does not start.
    assert_eq!(source.pack(&entry(), &permit), Err(Error::Cancelled));
    assert_eq!(requests.load(SeqCst), 1);
}

#[test]
fn a_broken_download_is_no_pack() {
    let get = |answer: fn(&mut TcpStream)| {
        let (source, _) = serve(move |_, stream| answer(stream));
        source.pack(&entry(), &permit(Purpose::PackageDownload))
    };
    let cut = get(|stream| send(stream, WORDS.len(), "one"));
    assert_eq!(cut, Err(Error::NoConnection));
    let closed = get(|_| {});
    assert_eq!(closed, Err(Error::NoConnection));
    let long = get(|stream| send(stream, 90_000, &"x".repeat(90_000)));
    assert_eq!(long, Err(Error::WrongSize));
    let missing = get(|stream| {
        _ = write!(
            stream,
            "HTTP/1.1 404 No\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        );
    });
    assert_eq!(missing, Err(Error::Server(404)));
}

#[test]
fn only_https_addresses_are_sources() {
    for base in ["http://example.org", "file:///etc", "example.org", ""] {
        assert_eq!(Source::new(base).err(), Some(Error::BadSource));
    }
    assert!(Source::new(nativefy_resources::OFFICIAL).is_ok());
}

/// Real TLS and the real redirect of GitHub. Run it by hand.
#[test]
#[ignore = "uses the network"]
fn github_serves_a_release_file() {
    let releases = "https://github.com/arlindomatias/softwares/releases/download";
    let source = Source::new(&format!("{releases}/nativefy-v0.2.0")).unwrap();
    let package = Entry {
        file: "nativefy_0.2.0_amd64.deb".into(),
        size: 32 * 1024 * 1024,
        ..entry()
    };
    let bytes = source
        .pack(&package, &permit(Purpose::PackageDownload))
        .unwrap();
    assert_eq!(
        format!("{:x}", Sha256::digest(bytes)),
        "bf48b0ac5fa7093e916c893b6fe36d554feac87f0e8b06e58f967ea032191db1"
    );
}
