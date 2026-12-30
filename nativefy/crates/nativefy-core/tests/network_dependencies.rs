//! No further network client may enter the dependency graph unseen. It reads
//! Cargo.lock, so it covers every platform and development dependency.

use std::collections::BTreeSet;
use std::fs;
use std::path::{Path, PathBuf};

const LOCK: &str = include_str!("../../../Cargo.lock");

/// Protocols, transports, resolvers, TLS and telemetry.
const CLIENTS: &[&str] = &[
    "actix-http",
    "async-h1",
    "async-net",
    "async-std",
    "attohttpc",
    "awc",
    "curl",
    "curl-sys",
    "git2",
    "h2",
    "h3",
    "hickory-resolver",
    "http-client",
    "hyper",
    "isahc",
    "lettre",
    "libssh2-sys",
    "minreq",
    "mio",
    "native-tls",
    "nng",
    "openssl",
    "openssl-sys",
    "opentelemetry",
    "quinn",
    "reqwest",
    "russh",
    "sentry",
    "smol",
    "socket2",
    "ssh2",
    "suppaftp",
    "surf",
    "tokio-tungstenite",
    "trust-dns-resolver",
    "tungstenite",
    "websocket",
    "zeromq",
    "zmq",
];

/// Crates that could open a socket, with every crate that uses them. A new
/// user needs a review. See docs/DEPENDENCIES.md.
const CAPABLE: &[(&str, &[&str])] = &[
    // Session bus, for the color scheme, the single instance and the
    // global shortcut.
    ("zbus", &["mundy", "nativefy-platform"]),
    (
        "async-io",
        &["async-process", "async-signal", "mundy", "zbus"],
    ),
    ("async-process", &["zbus"]),
    // Catalog and packs, on request only. See docs/RESOURCES.md.
    ("ureq", &["nativefy-resources"]),
    ("rustls", &["ureq"]),
    // Only for WebAssembly, which is not built.
    ("tokio", &["js-sys"]),
];

/// Each package with the names it depends on.
fn packages() -> Vec<(&'static str, Vec<&'static str>)> {
    let quoted = |line: &'static str| line.split('"').nth(1);
    LOCK.split("[[package]]")
        .skip(1)
        .map(|block| {
            let name = block
                .lines()
                .find(|line| line.starts_with("name = "))
                .and_then(quoted)
                .unwrap();
            let uses = block
                .lines()
                .filter(|line| line.starts_with(" \""))
                .filter_map(|line| quoted(line)?.split(' ').next())
                .collect();
            (name, uses)
        })
        .collect()
}

#[test]
fn no_other_network_client_is_locked() {
    let packages = packages();
    assert!(packages.iter().any(|(name, _)| *name == "nativefy-core"));
    let found: Vec<&str> = packages
        .iter()
        .map(|(name, _)| *name)
        .filter(|name| CLIENTS.contains(name))
        .collect();
    assert!(found.is_empty(), "{found:?}");
}

#[test]
fn socket_capable_crates_have_the_reviewed_users_only() {
    let packages = packages();
    for (capable, reviewed) in CAPABLE {
        let users: BTreeSet<&str> = packages
            .iter()
            .filter(|(_, uses)| uses.contains(capable))
            .map(|(name, _)| *name)
            .collect();
        assert_eq!(users, reviewed.iter().copied().collect(), "{capable}");
    }
}

/// Idle threads of `blocking` 1.7.0 wake twice a second and never end. It
/// comes with zbus. See docs/DEPENDENCIES.md before allowing a newer one.
#[test]
fn the_bus_threads_can_go_idle() {
    assert!(LOCK.contains("name = \"blocking\"\nversion = \"1.6.2\""));
}

fn sources(folder: &Path) -> Vec<PathBuf> {
    let mut found = Vec::new();
    for entry in fs::read_dir(folder).unwrap() {
        let path = entry.unwrap().path();
        if path.ends_with("tests") {
            // Never built into the program. Some tests run a local server.
            continue;
        }
        if path.is_dir() {
            found.extend(sources(&path));
        } else if path.extension().is_some_and(|e| e == "rs") {
            found.push(path);
        }
    }
    found
}

#[test]
fn nativefy_code_opens_no_socket() {
    let crates = Path::new(env!("CARGO_MANIFEST_DIR")).join("..");
    let mut read = 0;
    for entry in fs::read_dir(crates).unwrap() {
        for source in sources(&entry.unwrap().path().join("src")) {
            let text = fs::read_to_string(&source).unwrap();
            for word in [
                "std::net",
                "std::os::unix::net",
                "rustix::net",
                "libc::socket",
            ] {
                assert!(!text.contains(word), "{}: {word}", source.display());
            }
            read += 1;
        }
    }
    assert!(read > 20);
}
