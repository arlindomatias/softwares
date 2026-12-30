//! T11 for packs: what is refused, and what stays in use then. All words and
//! keys are made up here.

use std::fs;
use std::path::PathBuf;

use minisign::{KeyAlgorithm, KeyPair};
use nativefy_resources::{Catalog, Entry, Error, PublicKey, Store, Version};
use sha2::{Digest, Sha256};
use tempfile::TempDir;

const APP: &str = "0.3.0";

fn version(text: &str) -> Version {
    text.to_owned().try_into().unwrap()
}

struct Signer(KeyPair);

impl Signer {
    fn new() -> Self {
        Self(KeyPair::generate_unencrypted_keypair(KeyAlgorithm::Ed25519).unwrap())
    }

    fn key(&self) -> PublicKey {
        PublicKey::from_base64(&self.0.pk.to_base64()).unwrap()
    }

    fn sign(&self, text: &str) -> String {
        minisign::sign(Some(&self.0.pk), &self.0.sk, text.as_bytes(), None, None)
            .unwrap()
            .into_string()
    }

    fn catalog(&self, text: &str) -> Result<Catalog, Error> {
        Catalog::verify(text.as_bytes(), &self.sign(text), &[self.key()])
    }
}

fn entry(version: u32, words: &str) -> String {
    format!(
        "[[packs]]\nid = \"bio\"\nversion = {version}\ntitle = \"Bio\"\npurpose = \"Test\"\n\
         source = \"Made up\"\nlicense = \"MIT\"\nattribution = \"None\"\nkind = \"words\"\n\
         format = 1\nmin_app = \"0.3.0\"\nfile = \"bio-{version}.words\"\nsize = {}\n\
         sha256 = \"{:x}\"\n",
        words.len(),
        Sha256::digest(words)
    )
}

fn list(serial: u32, packs: &str) -> String {
    format!("schema = 1\nserial = {serial}\npublished = \"2026-12-30\"\n{packs}")
}

fn pack(version: u32, words: &str) -> Entry {
    let text = list(1, &entry(version, words));
    Signer::new().catalog(&text).unwrap().packs.remove(0)
}

struct Home(TempDir);

impl Home {
    fn new() -> Self {
        Self(tempfile::tempdir().unwrap())
    }

    fn open(&self) -> Store {
        Store::open(self.0.path(), version(APP))
    }

    fn path(&self, name: &str) -> PathBuf {
        self.0.path().join("packs").join(name)
    }

    /// With versions 1 and 2 of one pack.
    fn updated(&self) -> Store {
        let mut store = self.open();
        store.install(&pack(1, "one\n"), b"one\n".into()).unwrap();
        store.install(&pack(2, "two\n"), b"two\n".into()).unwrap();
        store
    }
}

#[test]
fn only_the_exact_signed_bytes_are_read() {
    let signer = Signer::new();
    let text = list(3, &entry(1, "one\n"));
    let catalog = signer.catalog(&text).unwrap();
    assert_eq!((catalog.serial, catalog.packs.len()), (3, 1));

    let signature = signer.sign(&text);
    let verify = |bytes: &str, signature: &str, keys: &[PublicKey]| {
        Catalog::verify(bytes.as_bytes(), signature, keys).unwrap_err()
    };
    let changed = text.replace("serial = 3", "serial = 4");
    assert_eq!(
        verify(&changed, &signature, &[signer.key()]),
        Error::Untrusted
    );
    let stranger = Signer::new();
    assert_eq!(
        verify(&text, &signature, &[stranger.key()]),
        Error::Untrusted
    );
    assert_eq!(verify(&text, &signature, &[]), Error::Untrusted);
    for cut in 0..signature.len() - 1 {
        let part = &signature[..cut];
        assert_eq!(verify(&text, part, &[signer.key()]), Error::Untrusted);
    }
    // After a key change both keys are bundled.
    let keys = [stranger.key(), signer.key()];
    assert!(Catalog::verify(text.as_bytes(), &signature, &keys).is_ok());
}

#[test]
fn a_signed_catalog_can_still_be_refused() {
    let signer = Signer::new();
    let good = entry(1, "one\n");
    let refused = |text: String| signer.catalog(&text).unwrap_err();
    assert_eq!(
        refused(list(1, "").replace("schema = 1", "schema = 2")),
        Error::NewerCatalog
    );
    assert_eq!(refused("serial = 1".into()), Error::BadCatalog);
    assert_eq!(refused(list(1, &good.repeat(2))), Error::BadCatalog);
    for (from, to) in [
        ("\"bio\"", "\"../bio\""),
        ("\"bio\"", "\"\""),
        ("\"bio\"", "\"Bio\""),
        ("\"bio-1.words\"", "\"../x\""),
        ("\"bio-1.words\"", "\".x\""),
        ("\"0.3.0\"", "\"0.3\""),
        ("size = 4", "size = 33554433"),
        ("version = 1", "version = 0"),
    ] {
        let text = list(1, &good.replacen(from, to, 1));
        assert_eq!(refused(text), Error::BadCatalog, "{to}");
    }
}

#[test]
fn an_old_catalog_does_not_come_back() {
    let (home, signer) = (Home::new(), Signer::new());
    let catalog = |serial| signer.catalog(&list(serial, "")).unwrap();
    home.open().accept(&catalog(5)).unwrap();
    let mut store = home.open();
    assert_eq!(store.accept(&catalog(4)), Err(Error::OldCatalog));
    store.accept(&catalog(5)).unwrap();
    store.accept(&catalog(6)).unwrap();
}

#[test]
fn a_refused_update_keeps_the_version_in_use() {
    let home = Home::new();
    let mut store = home.open();
    assert!(!home.path("").exists(), "opening creates nothing");
    store.install(&pack(1, "one\n"), b"one\n".into()).unwrap();
    let old = fs::read(home.path("state.toml")).unwrap();

    let next = pack(2, "three\ntwo\n");
    let newer = Entry {
        min_app: version("0.4.0"),
        ..next.clone()
    };
    let other = Entry {
        kind: "scorer".into(),
        ..next.clone()
    };
    let bytes = b"three\ntwo\n".to_vec();
    for (entry, bytes, error) in [
        (&next, bytes[..5].to_vec(), Error::WrongSize),
        (&next, b"three\ntwx\n".to_vec(), Error::WrongDigest),
        (&newer, bytes.clone(), Error::Incompatible),
        (&other, bytes.clone(), Error::Incompatible),
        (&pack(2, ""), vec![], Error::BadPack),
        (&pack(2, "b\na\n"), b"b\na\n".to_vec(), Error::BadPack),
        (&pack(2, "a\na\n"), b"a\na\n".to_vec(), Error::BadPack),
        (&pack(2, "a b\n"), b"a b\n".to_vec(), Error::BadPack),
        (&pack(2, "a\n\nb\n"), b"a\n\nb\n".to_vec(), Error::BadPack),
    ] {
        assert_eq!(store.install(entry, bytes), Err(error));
        assert_eq!(store.load("bio").unwrap(), "one\n");
        assert_eq!(fs::read(home.path("state.toml")).unwrap(), old);
    }
    assert_eq!(home.open().load("bio").unwrap(), "one\n");
}

#[test]
fn an_update_can_be_taken_back_and_redone() {
    let home = Home::new();
    home.updated();
    let mut store = home.open();
    assert_eq!(store.load("bio").unwrap(), "two\n");
    store.roll_back("bio").unwrap();
    assert_eq!(home.open().load("bio").unwrap(), "one\n");
    store.roll_back("bio").unwrap();
    assert_eq!(store.load("bio").unwrap(), "two\n");
    let old = store.install(&pack(1, "one\n"), b"one\n".into());
    assert_eq!(old, Err(Error::Older));

    // The third version replaces the first, which is deleted.
    store.install(&pack(3, "x\n"), b"x\n".into()).unwrap();
    assert!(!home.path("bio/1.words").exists());
    // A repair keeps the way back.
    store.install(&pack(3, "x\n"), b"x\n".into()).unwrap();
    store.roll_back("bio").unwrap();
    assert_eq!(store.load("bio").unwrap(), "two\n");
}

#[test]
fn a_damaged_pack_is_not_loaded_nor_gone_back_to() {
    let home = Home::new();
    let mut store = home.updated();
    fs::write(home.path("bio/2.words"), "twx\n").unwrap();
    assert_eq!(store.load("bio"), Err(Error::WrongDigest));
    fs::write(home.path("bio/2.words"), "two\nx").unwrap();
    assert_eq!(store.load("bio"), Err(Error::WrongSize));
    store.roll_back("bio").unwrap();
    assert_eq!(store.load("bio").unwrap(), "one\n");
    assert_eq!(store.roll_back("bio"), Err(Error::WrongSize));
    assert_eq!(store.load("bio").unwrap(), "one\n");
}

#[test]
fn a_disabled_pack_is_not_loaded_and_stays_so_after_an_update() {
    let home = Home::new();
    let mut store = home.open();
    store.install(&pack(1, "one\n"), b"one\n".into()).unwrap();
    store.set_enabled("bio", false).unwrap();
    store.install(&pack(2, "two\n"), b"two\n".into()).unwrap();
    let mut store = home.open();
    assert_eq!(store.load("bio"), Err(Error::NotInstalled));
    store.set_enabled("bio", true).unwrap();
    assert_eq!(store.load("bio").unwrap(), "two\n");
    store.remove("bio").unwrap();
    assert!(!home.path("bio").exists());
    assert_eq!(home.open().installed().count(), 0);
    assert_eq!(store.remove("bio"), Err(Error::NotInstalled));
}

#[test]
fn an_unreadable_state_is_never_rewritten() {
    for (text, error) in [
        ("not a state", Error::StateDamaged),
        ("schema = 2\nother = 1", Error::StateNewer),
    ] {
        let home = Home::new();
        home.updated();
        fs::write(home.path("state.toml"), text).unwrap();
        let mut store = home.open();
        assert_eq!(store.problem(), Some(error));
        assert_eq!(store.installed().count(), 0);
        let install = store.install(&pack(3, "x\n"), b"x\n".into());
        assert_eq!(install, Err(error));
        assert_eq!(fs::read_to_string(home.path("state.toml")).unwrap(), text);
        assert!(home.path("bio/2.words").exists() && !home.path("bio/3.words").exists());
    }
    // Each pack is listed under its own name.
    let home = Home::new();
    home.updated();
    let state = fs::read_to_string(home.path("state.toml")).unwrap();
    let other = state.replace("[packs.bio", "[packs.other");
    fs::write(home.path("state.toml"), other).unwrap();
    assert_eq!(home.open().problem(), Some(Error::StateDamaged));
    // A name in it cannot lead out of the folder.
    let home = Home::new();
    home.updated();
    let state = fs::read_to_string(home.path("state.toml")).unwrap();
    fs::write(
        home.path("state.toml"),
        state.replace("\"bio\"", "\"../x\""),
    )
    .unwrap();
    assert_eq!(home.open().problem(), Some(Error::StateDamaged));
}

#[test]
fn an_interruption_leaves_the_old_version() {
    // The pack was written, but the state still names the old one.
    let home = Home::new();
    let mut store = home.open();
    store.install(&pack(1, "one\n"), b"one\n".into()).unwrap();
    fs::write(home.path("bio/2.words"), "tw").unwrap();
    let mut store = home.open();
    assert_eq!(store.load("bio").unwrap(), "one\n");
    store.set_enabled("bio", true).unwrap();
    assert!(!home.path("bio/2.words").exists(), "cleaned");
}

#[cfg(unix)]
#[test]
fn a_failed_write_changes_nothing() {
    use std::os::unix::fs::PermissionsExt;
    let home = Home::new();
    let mut store = home.open();
    store.install(&pack(1, "one\n"), b"one\n".into()).unwrap();
    let mode = |mode| fs::set_permissions(home.path(""), fs::Permissions::from_mode(mode));
    mode(0o500).unwrap();
    let update = store.install(&pack(2, "two\n"), b"two\n".into());
    mode(0o700).unwrap();
    assert!(matches!(update, Err(Error::Io(_))), "{update:?}");
    assert_eq!(store.load("bio").unwrap(), "one\n");
    assert_eq!(home.open().load("bio").unwrap(), "one\n");
}
