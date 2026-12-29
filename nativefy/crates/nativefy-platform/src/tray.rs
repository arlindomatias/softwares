//! The tray icon and its menu: StatusNotifierItem and dbusmenu. It has a bus
//! connection of its own, since closing that is the way to remove an item.

use std::collections::HashMap;
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};
use std::time::Duration;

use async_channel::{Receiver, Sender};
use futures_lite::{StreamExt, future};
use nativefy_core::IDENTITY;
use zbus::connection::Connection;
use zbus::fdo::DBusProxy;
use zbus::object_server::SignalEmitter;
use zbus::zvariant::{ObjectPath, OwnedValue, Value};
use zbus::{MatchRule, MessageStream, message};

use crate::{Event, TrayAction, TrayState};

const WATCHER: &str = "org.kde.StatusNotifierWatcher";
const WATCHER_PATH: &str = "/StatusNotifierWatcher";
const ITEM_PATH: &str = "/StatusNotifierItem";
const MENU_PATH: &str = "/MenuBar";
const HOST: &str = "IsStatusNotifierHostRegistered";

/// The name of the watcher can appear before its object. These are all tries.
const TRIES: u32 = 6;
const RETRY: Duration = Duration::from_millis(500);

/// Menu entries by ID. Zero is the menu itself.
const OPEN: i32 = 1;
const CLIPBOARD: i32 = 2;
const FILE: i32 = 3;
const ENGLISH: i32 = 4;
const AMERICAN: i32 = 5;
const BRITISH: i32 = 6;
const PAUSE: i32 = 7;
const SETTINGS: i32 = 8;
const ABOUT: i32 = 9;
const QUIT: i32 = 10;
const LINES: [i32; 2] = [11, 12];
const TOP: [i32; 10] = [
    OPEN, CLIPBOARD, FILE, LINES[0], ENGLISH, PAUSE, SETTINGS, ABOUT, LINES[1], QUIT,
];

type Pixels = Vec<(i32, i32, Vec<u8>)>;
type Properties = HashMap<&'static str, Value<'static>>;
/// An entry with its children, each as another entry.
type Layout = (i32, Properties, Vec<Value<'static>>);

#[derive(Clone)]
struct Shared {
    state: Arc<Mutex<TrayState>>,
    events: Sender<Event>,
}

impl Shared {
    fn state(&self) -> MutexGuard<'_, TrayState> {
        self.state.lock().unwrap_or_else(PoisonError::into_inner)
    }

    fn act(&self, action: TrayAction) {
        _ = self.events.try_send(Event::Tray(action));
    }

    fn title(&self) -> String {
        if self.state().unsaved {
            format!("{} - unsaved text", IDENTITY.name)
        } else {
            IDENTITY.name.to_owned()
        }
    }
}

struct Item {
    shared: Shared,
    icon: Pixels,
}

#[zbus::interface(name = "org.kde.StatusNotifierItem")]
impl Item {
    #[zbus(property)]
    fn category(&self) -> &str {
        "ApplicationStatus"
    }

    #[zbus(property)]
    fn id(&self) -> &str {
        IDENTITY.id
    }

    #[zbus(property)]
    fn title(&self) -> String {
        self.shared.title()
    }

    #[zbus(property)]
    fn status(&self) -> &str {
        "Active"
    }

    #[zbus(property)]
    fn window_id(&self) -> i32 {
        0
    }

    /// Empty, so the pixels count. An icon name needs an installed program.
    #[zbus(property)]
    fn icon_name(&self) -> &str {
        ""
    }

    #[zbus(property)]
    fn icon_pixmap(&self) -> Pixels {
        self.icon.clone()
    }

    #[zbus(property)]
    fn tool_tip(&self) -> (String, Pixels, String, String) {
        (
            String::new(),
            Pixels::new(),
            self.shared.title(),
            String::new(),
        )
    }

    #[zbus(property)]
    fn item_is_menu(&self) -> bool {
        false
    }

    #[zbus(property)]
    fn menu(&self) -> ObjectPath<'static> {
        ObjectPath::from_static_str_unchecked(MENU_PATH)
    }

    fn activate(&self, _x: i32, _y: i32) {
        self.shared.act(TrayAction::Open);
    }

    fn secondary_activate(&self, _x: i32, _y: i32) {
        self.shared.act(TrayAction::AnalyzeClipboard);
    }

    /// The host draws the menu from the menu object.
    fn context_menu(&self, _x: i32, _y: i32) {}

    fn scroll(&self, _delta: i32, _orientation: &str) {}

    #[zbus(signal)]
    async fn new_title(emitter: &SignalEmitter<'_>) -> zbus::Result<()>;

    #[zbus(signal)]
    async fn new_tool_tip(emitter: &SignalEmitter<'_>) -> zbus::Result<()>;
}

struct Menu {
    shared: Shared,
    revision: u32,
}

impl Menu {
    fn children(id: i32) -> &'static [i32] {
        match id {
            0 => &TOP,
            ENGLISH => &[AMERICAN, BRITISH],
            _ => &[],
        }
    }

    fn properties(&self, id: i32) -> Option<Properties> {
        let state = *self.shared.state();
        let label = match id {
            0 | ENGLISH => {
                let mut found = HashMap::from([("children-display", Value::from("submenu"))]);
                if id == ENGLISH {
                    found.insert("label", "English variant".into());
                }
                return Some(found);
            }
            _ if LINES.contains(&id) => {
                return Some(HashMap::from([("type", Value::from("separator"))]));
            }
            OPEN => "Open Nativefy",
            CLIPBOARD => "Analyze clipboard",
            FILE => "Open file…",
            AMERICAN => "American",
            BRITISH => "British",
            PAUSE => "Pause shortcut",
            SETTINGS => "Settings",
            ABOUT => "About",
            QUIT => "Quit",
            _ => return None,
        };
        let mut found = HashMap::from([("label", Value::from(label))]);
        let mut toggle = |kind: &'static str, on: bool| {
            found.insert("toggle-type", kind.into());
            found.insert("toggle-state", i32::from(on).into());
        };
        match id {
            AMERICAN => toggle("radio", !state.british),
            BRITISH => toggle("radio", state.british),
            PAUSE => {
                toggle("checkmark", state.shortcut_paused);
                found.insert("enabled", state.shortcut_on.into());
            }
            _ => {}
        }
        Some(found)
    }

    /// A menu entry with its children down to `depth`. Below zero is all.
    fn layout(&self, id: i32, depth: i32) -> Option<Layout> {
        let children = if depth == 0 { &[] } else { Self::children(id) };
        let children = children
            .iter()
            .filter_map(|&child| self.layout(child, depth - 1))
            .map(Value::from)
            .collect();
        Some((id, self.properties(id)?, children))
    }

    fn click(&self, id: i32) {
        self.shared.act(match id {
            OPEN => TrayAction::Open,
            CLIPBOARD => TrayAction::AnalyzeClipboard,
            FILE => TrayAction::OpenFile,
            AMERICAN => TrayAction::British(false),
            BRITISH => TrayAction::British(true),
            PAUSE => TrayAction::PauseShortcut,
            SETTINGS => TrayAction::Settings,
            ABOUT => TrayAction::About,
            QUIT => TrayAction::Quit,
            _ => return,
        });
    }
}

#[zbus::interface(name = "com.canonical.dbusmenu")]
impl Menu {
    #[zbus(property)]
    fn version(&self) -> u32 {
        3
    }

    #[zbus(property)]
    fn status(&self) -> &str {
        "normal"
    }

    #[zbus(property)]
    fn text_direction(&self) -> &str {
        "ltr"
    }

    #[zbus(property)]
    fn icon_theme_path(&self) -> Vec<String> {
        Vec::new()
    }

    /// All properties are sent, whatever the host names.
    fn get_layout(
        &self,
        parent_id: i32,
        recursion_depth: i32,
        _property_names: Vec<String>,
    ) -> zbus::fdo::Result<(u32, Layout)> {
        let layout = self
            .layout(parent_id, recursion_depth)
            .ok_or_else(|| zbus::fdo::Error::InvalidArgs("id".into()))?;
        Ok((self.revision, layout))
    }

    fn get_group_properties(
        &self,
        ids: Vec<i32>,
        _property_names: Vec<String>,
    ) -> Vec<(i32, Properties)> {
        let ids = if ids.is_empty() {
            (0..=LINES[1]).collect()
        } else {
            ids
        };
        ids.into_iter()
            .filter_map(|id| Some((id, self.properties(id)?)))
            .collect()
    }

    fn get_property(&self, id: i32, name: &str) -> zbus::fdo::Result<Value<'static>> {
        self.properties(id)
            .and_then(|mut found| found.remove(name))
            .ok_or_else(|| zbus::fdo::Error::InvalidArgs("property".into()))
    }

    fn event(&self, id: i32, event_id: &str, _data: Value<'_>, _timestamp: u32) {
        if event_id == "clicked" {
            self.click(id);
        }
    }

    fn event_group(&self, events: Vec<(i32, String, OwnedValue, u32)>) -> Vec<i32> {
        for (id, event_id, ..) in events {
            if event_id == "clicked" {
                self.click(id);
            }
        }
        Vec::new()
    }

    fn about_to_show(&self, _id: i32) -> bool {
        false
    }

    fn about_to_show_group(&self, _ids: Vec<i32>) -> (Vec<i32>, Vec<i32>) {
        Default::default()
    }

    #[zbus(signal)]
    async fn layout_updated(
        emitter: &SignalEmitter<'_>,
        revision: u32,
        parent: i32,
    ) -> zbus::Result<()>;
}

/// RGBA to ARGB, as the protocol wants it.
fn pixels(side: u32, rgba: &[u8]) -> Pixels {
    let argb = rgba
        .as_chunks::<4>()
        .0
        .iter()
        .flat_map(|&[r, g, b, a]| [a, r, g, b])
        .collect();
    vec![(side as i32, side as i32, argb)]
}

enum Next {
    State(TrayState),
    /// The watcher or its host came or went.
    Changed,
    Stop,
}

/// Shows the item until the sender is dropped.
pub(crate) fn spawn(
    address: Option<String>,
    icon: (u32, &'static [u8]),
    state: TrayState,
    events: Sender<Event>,
) -> Sender<TrayState> {
    let (sender, states) = async_channel::unbounded();
    let failed = events.clone();
    let spawned = std::thread::Builder::new()
        .name("nativefy-tray".into())
        .spawn(move || {
            let shared = Shared {
                state: Arc::new(Mutex::new(state)),
                events: events.clone(),
            };
            if zbus::block_on(run(address, icon, shared, states)).is_err() {
                _ = events.try_send(Event::TrayShown(false));
            }
        });
    if spawned.is_err() {
        _ = failed.try_send(Event::TrayShown(false));
    }
    sender
}

async fn run(
    address: Option<String>,
    (side, rgba): (u32, &'static [u8]),
    shared: Shared,
    states: Receiver<TrayState>,
) -> zbus::Result<()> {
    let connection = crate::connect(address.as_deref())
        .await
        .map_err(|_| zbus::Error::InvalidReply)?;
    let server = connection.object_server();
    let icon = pixels(side, rgba);
    let item = Item {
        shared: shared.clone(),
        icon,
    };
    let menu = Menu {
        shared: shared.clone(),
        revision: 1,
    };
    server.at(ITEM_PATH, item).await?;
    server.at(MENU_PATH, menu).await?;

    let owner = MatchRule::builder()
        .msg_type(message::Type::Signal)
        .sender("org.freedesktop.DBus")?
        .member("NameOwnerChanged")?
        .arg(0, WATCHER)?
        .build();
    // Hosts that come and go. Our own item changes nothing here.
    let hosts = MatchRule::builder()
        .msg_type(message::Type::Signal)
        .sender(WATCHER)?
        .interface(WATCHER)?
        .build();
    let mut owner = MessageStream::for_match_rule(owner, &connection, None).await?;
    let mut hosts = MessageStream::for_match_rule(hosts, &connection, None).await?;

    let mut shown = None;
    let mut next = Next::Changed;
    loop {
        match next {
            Next::Stop => {
                // Closing also ends the item for the watcher.
                return connection.close().await;
            }
            Next::State(state) => {
                *shared.state() = state;
                let item = server.interface::<_, Item>(ITEM_PATH).await?;
                Item::new_title(item.signal_emitter()).await?;
                Item::new_tool_tip(item.signal_emitter()).await?;
                let menu = server.interface::<_, Menu>(MENU_PATH).await?;
                let revision = {
                    let mut menu = menu.get_mut().await;
                    menu.revision += 1;
                    menu.revision
                };
                Menu::layout_updated(menu.signal_emitter(), revision, 0).await?;
            }
            Next::Changed => {
                let now = register(&connection).await;
                if shown != Some(now) {
                    shown = Some(now);
                    _ = shared.events.try_send(Event::TrayShown(now));
                }
            }
        }
        let state = async {
            match states.recv().await {
                Ok(state) => Next::State(state),
                Err(_) => Next::Stop,
            }
        };
        let owner = async { owner.next().await.map_or(Next::Stop, |_| Next::Changed) };
        let host = async {
            loop {
                let Some(signal) = hosts.next().await else {
                    return Next::Stop;
                };
                let about_hosts = signal.is_ok_and(|signal| {
                    signal
                        .header()
                        .member()
                        .is_some_and(|name| name.contains("NotifierHost"))
                });
                if about_hosts {
                    return Next::Changed;
                }
            }
        };
        next = future::or(owner, future::or(host, state)).await;
    }
}

/// True when a panel shows the item.
async fn register(connection: &Connection) -> bool {
    let watched = async {
        let name = WATCHER.try_into().ok()?;
        let bus = DBusProxy::new(connection).await.ok()?;
        bus.name_has_owner(name).await.ok()
    };
    if watched.await != Some(true) {
        return false;
    }
    for attempt in 0..TRIES {
        if attempt > 0 {
            std::thread::sleep(RETRY);
        }
        let registered = connection
            .call_method(
                Some(WATCHER),
                WATCHER_PATH,
                Some(WATCHER),
                "RegisterStatusNotifierItem",
                &(ITEM_PATH,),
            )
            .await;
        if registered.is_ok() && has_host(connection).await == Some(true) {
            return true;
        }
    }
    false
}

async fn has_host(connection: &Connection) -> Option<bool> {
    let reply = connection
        .call_method(
            Some(WATCHER),
            WATCHER_PATH,
            Some("org.freedesktop.DBus.Properties"),
            "Get",
            &(WATCHER, HOST),
        )
        .await
        .ok()?;
    let value: OwnedValue = reply.body().deserialize().ok()?;
    value.try_into().ok()
}
