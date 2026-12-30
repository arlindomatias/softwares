//! The page of the language packs. It goes online only for a button press.
//! See docs/RESOURCES.md.

use std::path::Path;
use std::sync::Arc;

use iced::futures::channel::oneshot;
use iced::widget::operation;
use iced::{Task, clipboard};
use nativefy_core::Purpose;
use nativefy_engine::Config;
use nativefy_resources::{
    App, Catalog, Entry, Error, Installed, OFFICIAL, PublicKey, Source, Store, Version,
};

use super::{EDITOR_ID, Editor, Message};

/// The keys that may sign the catalog. Their secret parts are with the
/// maintainer.
const KEYS: [&str; 1] = ["RWQYo80kRY+Yndr0qL5o8SEnjAGv1J61rCIvmDUGksQYCmtGubL+Bjo8"];

/// What a row of the page does.
#[derive(Clone, Debug, PartialEq)]
pub enum Act {
    Check,
    /// Copies the address of a release of Nativefy.
    Link(String),
    Get(Box<Entry>),
    Switch(String, bool),
    Swap(String),
    Remove(String),
    Nothing,
}

type Row = (String, &'static str, Act);

#[derive(Default)]
pub struct Packs {
    store: Option<Store>,
    /// As long as the program runs. It is not kept on disk.
    catalog: Option<Catalog>,
    /// Installed and turned on, but not readable.
    damaged: Vec<String>,
    /// One download at a time.
    pub(super) busy: bool,
    /// `None` for the official one.
    pub(super) source: Option<Arc<Source>>,
    pub(super) keys: Vec<PublicKey>,
}

fn version() -> Version {
    let version = env!("CARGO_PKG_VERSION").to_owned();
    version.try_into().expect("the program has a version")
}

fn size(bytes: u64) -> String {
    format!("{:.1} MB", bytes as f64 / 1e6)
}

fn about(entry: &Entry) -> String {
    format!(
        "{} {}: {} Source: {}. License: {}. {}.",
        entry.title,
        entry.version,
        entry.purpose,
        entry.source,
        entry.license,
        size(entry.size)
    )
}

impl Packs {
    /// Creates nothing.
    pub fn open(data: &Path) -> Self {
        let keys = KEYS.map(|key| PublicKey::from_base64(key).expect("the bundled key is valid"));
        Self {
            store: Some(Store::open(data, version())),
            keys: keys.into(),
            ..Self::default()
        }
    }

    /// Puts the words of the enabled packs into `config`. A pack with a
    /// problem is left out and named.
    pub fn load(&mut self, config: &mut Config) -> Option<String> {
        let store = self.store.as_ref()?;
        self.damaged.clear();
        let (mut words, mut problems) = (Vec::new(), Vec::new());
        problems.extend(store.problem().map(|problem| problem.to_string()));
        for Installed { current, .. } in store.installed().filter(|pack| pack.enabled) {
            match store.load(&current.id) {
                Ok(text) => words.push(text.into()),
                Err(_) => {
                    self.damaged.push(current.id.clone());
                    problems.push(format!(
                        "The pack {} cannot be used. Other checks still work.",
                        current.title
                    ));
                }
            }
        }
        config.packs = words.into();
        (!problems.is_empty()).then(|| problems.join("\n"))
    }

    fn offered(&self, id: &str) -> Option<&Entry> {
        self.catalog.as_ref()?.packs.iter().find(|e| e.id == id)
    }

    fn update(&self, pack: &Installed) -> Option<&Entry> {
        let current = &pack.current;
        self.offered(&current.id).filter(|entry| {
            entry.version > current.version
                || (entry.version == current.version && self.damaged.contains(&current.id))
        })
    }

    fn newer_app(&self) -> Option<&App> {
        let app = self.catalog.as_ref()?.app.as_ref()?;
        (app.version > version()).then_some(app)
    }

    pub fn rows(&self) -> Vec<Row> {
        let catalog = match &self.catalog {
            Some(catalog) => format!("Catalog of {}", catalog.published),
            None => "Packs and new versions".into(),
        };
        let mut rows = vec![if self.busy {
            (catalog, "Working…", Act::Nothing)
        } else {
            (catalog, "Check for updates", Act::Check)
        }];
        if let Some(app) = self.newer_app() {
            let line = format!(
                "Nativefy {} is available. You have {}.",
                app.version,
                version()
            );
            rows.push((line, "Copy the address", Act::Link(app.notes.clone())));
        }
        let get = |entry: &Entry, verb| {
            if entry.compatible(version()) {
                (about(entry), verb, Act::Get(entry.clone().into()))
            } else {
                let line = format!("{} It needs a newer Nativefy.", about(entry));
                (line, "Not possible", Act::Nothing)
            }
        };
        let installed: Vec<&Installed> = self.store.iter().flat_map(Store::installed).collect();
        for pack in &installed {
            let Installed {
                enabled, current, ..
            } = pack;
            let (title, id) = (&current.title, &current.id);
            let state = match enabled {
                true if self.damaged.contains(id) => "damaged",
                true => "on",
                false => "off",
            };
            rows.push((
                format!("Installed, {state}. {}", about(current)),
                if *enabled { "Turn off" } else { "Turn on" },
                Act::Switch(id.clone(), !enabled),
            ));
            rows.extend(self.update(pack).map(|entry| get(entry, "Update")));
            rows.extend(pack.previous.as_ref().map(|other| {
                let line = format!("{title}: version {} is also kept.", other.version);
                (line, "Use it", Act::Swap(id.clone()))
            }));
            let line = format!("{title}: delete it from this computer.");
            rows.push((line, "Remove", Act::Remove(id.clone())));
        }
        let offered = self.catalog.iter().flat_map(|catalog| &catalog.packs);
        rows.extend(
            offered
                .filter(|entry| installed.iter().all(|pack| pack.current.id != entry.id))
                .map(|entry| get(entry, "Install")),
        );
        rows
    }
}

/// Runs a blocking download on a thread of its own, so files can still be
/// opened and saved.
async fn apart<T: Send + 'static>(
    work: impl FnOnce() -> Result<T, Error> + Send + 'static,
) -> Result<T, Error> {
    let (sender, receiver) = oneshot::channel();
    std::thread::spawn(move || _ = sender.send(work()));
    receiver.await.unwrap_or(Err(Error::NoConnection))
}

impl Editor {
    pub(super) fn packs_line(&self) -> &'static str {
        if self.network.strict() {
            "American and British English are built in. Strict Offline Mode is on, \
             so nothing can be downloaded."
        } else {
            "American and British English are built in. Nativefy goes online only \
             when you press Check for updates, Install or Update."
        }
    }

    pub(super) fn act_on_pack(&mut self, index: usize) -> Task<Message> {
        let Some((_, _, act)) = self.packs.rows().into_iter().nth(index) else {
            return Task::none();
        };
        self.term = index;
        self.notice = None;
        let task = match act {
            Act::Nothing => Task::none(),
            Act::Check => {
                let keys = self.packs.keys.clone();
                self.download(
                    Purpose::Catalog,
                    move |source, permit| source.catalog(permit, &keys),
                    Message::CatalogArrived,
                )
            }
            Act::Get(entry) => {
                let wanted = entry.clone();
                self.download(
                    Purpose::PackageDownload,
                    move |source, permit| source.pack(&wanted, permit),
                    move |result| Message::PackArrived(entry.clone(), result),
                )
            }
            Act::Link(address) => {
                self.notice = Some("Address copied. Open it in a browser.".into());
                clipboard::write(address)
            }
            Act::Switch(id, on) => {
                self.change_packs(|store| store.set_enabled(&id, on));
                Task::none()
            }
            Act::Swap(id) => {
                self.change_packs(|store| store.roll_back(&id));
                Task::none()
            }
            Act::Remove(id) => {
                if self.change_packs(|store| store.remove(&id)) {
                    self.notice = Some("Pack removed.".into());
                }
                Task::none()
            }
        };
        self.term = self.term.min(self.packs.rows().len() - 1);
        Task::batch([task, operation::focus(EDITOR_ID)])
    }

    /// Asks the network policy first. Nothing starts in Strict Offline Mode.
    fn download<T: Send + 'static>(
        &mut self,
        purpose: Purpose,
        work: impl FnOnce(&Source, &nativefy_core::Permit) -> Result<T, Error> + Send + 'static,
        done: impl Fn(Result<T, Error>) -> Message + Send + 'static,
    ) -> Task<Message> {
        if self.packs.busy {
            self.notice = Some("Another download is running.".into());
            return Task::none();
        }
        let Ok(permit) = self.network.permit(purpose) else {
            self.notice = Some(
                "Strict Offline Mode is on. Turn it off on the General page to download.".into(),
            );
            return Task::none();
        };
        self.packs.busy = true;
        self.notice = Some("Downloading…".into());
        let source = self.packs.source.clone();
        Task::perform(
            apart(move || match source {
                Some(source) => work(&source, &permit),
                None => work(&Source::new(OFFICIAL)?, &permit),
            }),
            done,
        )
    }

    pub(super) fn catalog_arrived(&mut self, result: Result<Catalog, Error>) {
        self.packs.busy = false;
        let accepted = result.and_then(|catalog| {
            let store = self.packs.store.as_mut().ok_or(Error::NotInstalled)?;
            store.accept(&catalog)?;
            Ok(catalog)
        });
        match accepted {
            Ok(catalog) => {
                self.packs.catalog = Some(catalog);
                let news = self
                    .packs
                    .rows()
                    .iter()
                    .any(|(_, _, act)| matches!(act, Act::Link(_) | Act::Get(_)));
                self.notice = Some(if news {
                    "The Packs page shows what is new.".into()
                } else {
                    "Everything is up to date.".into()
                });
            }
            Err(error) => self.notice = Some(error.to_string()),
        }
    }

    pub(super) fn pack_arrived(&mut self, entry: &Entry, result: Result<Vec<u8>, Error>) {
        self.packs.busy = false;
        match result {
            Ok(bytes) => {
                if self.change_packs(|store| store.install(entry, bytes)) {
                    self.notice = Some(format!("{} {} is installed.", entry.title, entry.version));
                }
            }
            Err(error) => self.notice = Some(error.to_string()),
        }
    }

    /// Changes the installed packs and checks the text again with them.
    fn change_packs(&mut self, change: impl FnOnce(&mut Store) -> Result<(), Error>) -> bool {
        let Some(store) = &mut self.packs.store else {
            self.notice = Some(nativefy_settings::Error::NoHome.to_string());
            return false;
        };
        if let Err(error) = change(store) {
            self.notice = Some(error.to_string());
            return false;
        }
        let mut config = self.worker.config().clone();
        let problem = self.packs.load(&mut config);
        if config != *self.worker.config() {
            self.reconfigure(config);
        }
        self.notice = problem;
        self.notice.is_none()
    }
}
