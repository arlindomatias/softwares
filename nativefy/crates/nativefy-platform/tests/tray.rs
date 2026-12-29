//! The tray against a mock watcher on a private bus.
#![cfg(target_os = "linux")]

#[path = "common/bus.rs"]
mod bus;

use std::collections::HashMap;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use bus::Bus;
use nativefy_platform::{Event, Events, TrayAction, TrayState};
use zbus::block_on;
use zbus::connection::Connection;
use zbus::message::Header;
use zbus::object_server::SignalEmitter;
use zbus::zvariant::{OwnedValue, Structure, Value};

const NAME: &str = "org.kde.StatusNotifierWatcher";
const PATH: &str = "/StatusNotifierWatcher";
const MENU: &str = "com.canonical.dbusmenu";
/// Two pixels a side: red, green, blue and clear.
const ICON: (u32, &[u8]) = (
    2,
    &[255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 0, 0, 0, 0],
);

type Layout = (i32, HashMap<String, OwnedValue>, Vec<OwnedValue>);

struct Watcher {
    host: bool,
    item: Arc<Mutex<Option<String>>>,
}

#[zbus::interface(name = "org.kde.StatusNotifierWatcher")]
impl Watcher {
    fn register_status_notifier_item(&self, path: &str, #[zbus(header)] header: Header<'_>) {
        assert_eq!(path, "/StatusNotifierItem");
        *self.item.lock().unwrap() = Some(header.sender().unwrap().to_string());
    }

    #[zbus(property)]
    fn is_status_notifier_host_registered(&self) -> bool {
        self.host
    }

    #[zbus(signal)]
    async fn status_notifier_host_registered(emitter: &SignalEmitter<'_>) -> zbus::Result<()>;
}

struct Panel {
    connection: Connection,
    item: Arc<Mutex<Option<String>>>,
}

impl Panel {
    fn new(bus: &Bus, host: bool) -> Self {
        let (connection, item) = (bus.connect(), Arc::default());
        let watcher = Watcher {
            host,
            item: Arc::clone(&item),
        };
        block_on(connection.object_server().at(PATH, watcher)).unwrap();
        block_on(connection.request_name(NAME)).unwrap();
        Self { connection, item }
    }

    fn call<B>(&self, path: &str, interface: &str, method: &str, body: &B) -> zbus::Message
    where
        B: zbus::export::serde::Serialize + zbus::zvariant::DynamicType + Sync,
    {
        let item = self.item.lock().unwrap().clone().expect("an item");
        block_on(self.connection.call_method(
            Some(item.as_str()),
            path,
            Some(interface),
            method,
            body,
        ))
        .unwrap()
    }

    fn property(&self, name: &str) -> OwnedValue {
        let get = "org.freedesktop.DBus.Properties";
        let body = ("org.kde.StatusNotifierItem", name);
        self.call("/StatusNotifierItem", get, "Get", &body)
            .body()
            .deserialize()
            .unwrap()
    }

    fn entry(&self, id: i32) -> HashMap<String, OwnedValue> {
        let body = (vec![id], Vec::<String>::new());
        let reply = self.call("/MenuBar", MENU, "GetGroupProperties", &body);
        let mut all: Vec<(i32, HashMap<String, OwnedValue>)> = reply.body().deserialize().unwrap();
        all.remove(0).1
    }

    fn click(&self, id: i32) {
        let body = (id, "clicked", Value::from(0), 0u32);
        self.call("/MenuBar", MENU, "Event", &body);
    }
}

fn next(events: &Events) -> Event {
    bus::next(events, Duration::from_secs(20))
}

fn state(british: bool, unsaved: bool) -> TrayState {
    TrayState {
        british,
        shortcut_on: true,
        shortcut_paused: false,
        unsaved,
    }
}

#[test]
fn the_item_and_its_menu_follow_the_protocol() {
    let bus = Bus::new();
    let panel = Panel::new(&bus, true);
    let (platform, events) = bus.run();
    let tray = platform.show_tray(ICON, state(false, false));
    assert_eq!(next(&events), Event::TrayShown(true));

    let icon = panel.property("IconPixmap");
    assert_eq!(icon.value_signature().to_string(), "a(iiay)");
    let mut icon = Vec::<(i32, i32, Vec<u8>)>::try_from(icon).unwrap();
    let (width, height, pixels) = icon.remove(0);
    assert_eq!(
        (width, height, &pixels[..8]),
        (2, 2, &[255, 255, 0, 0, 255, 0, 255, 0][..])
    );
    assert_eq!(panel.property("Menu").value_signature().to_string(), "o");
    assert_eq!(
        panel.property("ToolTip").value_signature().to_string(),
        "(sa(iiay)ss)"
    );

    let reply = panel.call(
        "/MenuBar",
        MENU,
        "GetLayout",
        &(0, -1, Vec::<String>::new()),
    );
    let body = reply.body();
    // The outer brackets stand for the message.
    assert_eq!(body.signature().to_string(), "(u(ia{sv}av))");
    let (_, (_, _, children)): (u32, Layout) = body.deserialize().unwrap();
    assert_eq!(children.len(), 10);
    let mut nested = 0;
    for child in children {
        assert_eq!(child.value_signature().to_string(), "(ia{sv}av)");
        let child = Structure::try_from(child).unwrap();
        if let Value::Array(below) = &child.fields()[2] {
            nested += below.len();
            assert_eq!(below.signature().to_string(), "av");
        }
    }
    assert_eq!(nested, 2, "the English variants");

    assert_eq!(panel.entry(5)["toggle-state"], OwnedValue::from(1));
    assert_eq!(panel.entry(6)["toggle-state"], OwnedValue::from(0));
    tray.update(state(true, true));
    let start = std::time::Instant::now();
    while panel.entry(6)["toggle-state"] != OwnedValue::from(1) {
        assert!(start.elapsed() < Duration::from_secs(10));
    }
    let title = String::try_from(panel.property("Title")).unwrap();
    assert_eq!(title, "Nativefy - unsaved text");
}

#[test]
fn each_entry_reports_its_action() {
    let bus = Bus::new();
    let panel = Panel::new(&bus, true);
    let (platform, events) = bus.run();
    let _tray = platform.show_tray(ICON, TrayState::default());
    assert_eq!(next(&events), Event::TrayShown(true));
    assert_eq!(panel.entry(7)["enabled"], OwnedValue::from(false));
    for (id, action) in [
        (1, TrayAction::Open),
        (2, TrayAction::AnalyzeClipboard),
        (3, TrayAction::OpenFile),
        (5, TrayAction::British(false)),
        (6, TrayAction::British(true)),
        (7, TrayAction::PauseShortcut),
        (8, TrayAction::Settings),
        (9, TrayAction::About),
        (10, TrayAction::Quit),
    ] {
        panel.click(id);
        assert_eq!(next(&events), Event::Tray(action));
    }
    // Lines, the submenu and unknown entries do nothing.
    [0, 4, 11, 99].into_iter().for_each(|id| panel.click(id));
    let item = "org.kde.StatusNotifierItem";
    panel.call("/StatusNotifierItem", item, "Activate", &(1, 1));
    assert_eq!(next(&events), Event::Tray(TrayAction::Open));
}

#[test]
fn the_panel_can_be_absent_and_come_and_go() {
    let bus = Bus::new();
    let (platform, events) = bus.run();
    let tray = platform.show_tray(ICON, TrayState::default());
    assert_eq!(next(&events), Event::TrayShown(false));

    let panel = Panel::new(&bus, true);
    assert_eq!(next(&events), Event::TrayShown(true));
    block_on(panel.connection.release_name(NAME)).unwrap();
    assert_eq!(next(&events), Event::TrayShown(false));

    // A watcher without a panel shows nothing until one arrives.
    let later = Panel::new(&bus, false);
    std::thread::sleep(Duration::from_secs(4));
    assert!(events.try_recv().is_err());
    let watcher = block_on(
        later
            .connection
            .object_server()
            .interface::<_, Watcher>(PATH),
    )
    .unwrap();
    block_on(watcher.get_mut()).host = true;
    block_on(Watcher::status_notifier_host_registered(
        watcher.signal_emitter(),
    ))
    .unwrap();
    assert_eq!(next(&events), Event::TrayShown(true));

    // Dropping it ends its connection, which is how a panel notices.
    let item = later.item.lock().unwrap().clone().unwrap();
    drop(tray);
    bus::gone(&later.connection, &item);
}

#[test]
fn no_bus_means_no_tray() {
    let start = nativefy_platform::start(nativefy_platform::Launch {
        bus_address: Some("unix:path=/nonexistent/bus".into()),
        ..Default::default()
    });
    let nativefy_platform::Start::Run(platform, events) = start else {
        panic!("forwarded");
    };
    let _tray = platform.show_tray(ICON, TrayState::default());
    assert_eq!(next(&events), Event::TrayShown(false));
}
