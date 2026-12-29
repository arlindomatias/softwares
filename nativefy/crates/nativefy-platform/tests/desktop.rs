//! A private dbus-daemon and a mock portal. The real session bus is never
//! used: every launch names the private address.
#![cfg(target_os = "linux")]

use std::collections::HashMap;
use std::io::{BufRead, BufReader};
use std::os::unix::ffi::OsStringExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Barrier, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use nativefy_platform::{Event, Events, Launch, Platform, Reason, ShortcutState, Start, start};
use zbus::connection::{Builder, Connection};
use zbus::message::Header;
use zbus::zvariant::{ObjectPath, OwnedObjectPath, OwnedValue, Value};
use zbus::{block_on, fdo, interface};

const PORTAL: &str = "org.freedesktop.portal.Desktop";
const PATH: &str = "/org/freedesktop/portal/desktop";
const BACKEND: &str = "org.freedesktop.impl.portal.desktop.kde";

struct Bus {
    daemon: Child,
    address: String,
    _folder: tempfile::TempDir,
}

impl Bus {
    fn new() -> Self {
        let folder = tempfile::tempdir().unwrap();
        // No service directories, so no real portal can be started.
        let config = folder.path().join("bus.conf");
        let text = format!(
            "<busconfig><type>session</type><listen>unix:dir={}</listen>\
             <auth>EXTERNAL</auth><policy context=\"default\">\
             <allow send_destination=\"*\" eavesdrop=\"true\"/>\
             <allow eavesdrop=\"true\"/><allow own=\"*\"/></policy></busconfig>",
            folder.path().display()
        );
        std::fs::write(&config, text).unwrap();
        let mut daemon = Command::new("dbus-daemon")
            .arg(format!("--config-file={}", config.display()))
            .args(["--nofork", "--print-address"])
            .stdout(Stdio::piped())
            .spawn()
            .expect("these tests need dbus-daemon on PATH");
        let mut address = String::new();
        BufReader::new(daemon.stdout.take().unwrap())
            .read_line(&mut address)
            .unwrap();
        assert!(address.starts_with("unix:"), "dbus-daemon did not start");
        Self {
            daemon,
            address: address.trim().to_owned(),
            _folder: folder,
        }
    }

    fn connect(&self) -> Connection {
        block_on(Builder::address(self.address.as_str()).unwrap().build()).unwrap()
    }

    fn launch(&self, open: Option<&Path>, token: Option<&str>) -> Start {
        start(Launch {
            open: open.map(Path::to_owned),
            activation_token: token.map(str::to_owned),
            bus_address: Some(self.address.clone()),
        })
    }

    fn run(&self) -> (Platform, Events) {
        let Start::Run(platform, events) = self.launch(None, None) else {
            panic!("forwarded");
        };
        assert_eq!(platform.single_instance_failure(), None);
        (platform, events)
    }
}

impl Drop for Bus {
    fn drop(&mut self) {
        _ = self.daemon.kill();
        _ = self.daemon.wait();
    }
}

#[derive(Clone, Copy, PartialEq)]
enum Registry {
    Accepts,
    Refuses,
    Absent,
}

#[derive(Clone, Copy)]
struct Mock {
    registry: Registry,
    /// Whether the portal can tell which application calls.
    has_app_id: bool,
    /// Response code of the consent step. `None` leaves the dialog open.
    consent: Option<u32>,
    trigger: &'static str,
}

const ACCEPT: Mock = Mock {
    registry: Registry::Accepts,
    has_app_id: true,
    consent: Some(0),
    trigger: "Ctrl+Alt+A",
};

#[derive(Default)]
struct Seen {
    calls: Vec<&'static str>,
    client: String,
    session: String,
}

#[derive(Clone)]
struct State {
    mock: Mock,
    seen: Arc<Mutex<Seen>>,
}

fn text(options: &HashMap<String, OwnedValue>, key: &str) -> String {
    String::try_from(options[key].try_clone().unwrap()).unwrap()
}

impl State {
    fn record(&self, call: &'static str, header: &Header<'_>) -> String {
        let client = header.sender().unwrap().to_string();
        let mut seen = self.seen.lock().unwrap();
        seen.calls.push(call);
        seen.client = client.clone();
        client
    }

    /// Emits the `Response` and returns the request handle.
    async fn respond(
        &self,
        connection: &Connection,
        client: &str,
        token: &str,
        code: u32,
        results: HashMap<&str, Value<'_>>,
    ) -> OwnedObjectPath {
        let sender = client.trim_start_matches(':').replace('.', "_");
        let path = format!("{PATH}/request/{sender}/{token}");
        connection
            .emit_signal(
                Some(client),
                path.as_str(),
                "org.freedesktop.portal.Request",
                "Response",
                &(code, results),
            )
            .await
            .unwrap();
        OwnedObjectPath::try_from(path).unwrap()
    }
}

struct RegistryMock(State);

#[interface(name = "org.freedesktop.host.portal.Registry")]
impl RegistryMock {
    async fn register(
        &self,
        app_id: &str,
        _options: HashMap<String, OwnedValue>,
        #[zbus(header)] header: Header<'_>,
    ) -> fdo::Result<()> {
        assert_eq!(app_id, "nativefy");
        self.0.record("Register", &header);
        match self.0.mock.registry {
            Registry::Refuses => Err(fdo::Error::Failed("app info not found".into())),
            _ => Ok(()),
        }
    }
}

struct ShortcutsMock(State);

#[derive(Debug, zbus::DBusError)]
#[zbus(prefix = "org.freedesktop.portal.Error")]
enum PortalError {
    #[zbus(error)]
    ZBus(zbus::Error),
    NotAllowed(String),
}

#[interface(name = "org.freedesktop.portal.GlobalShortcuts")]
impl ShortcutsMock {
    async fn create_session(
        &self,
        options: HashMap<String, OwnedValue>,
        #[zbus(header)] header: Header<'_>,
        #[zbus(connection)] connection: &Connection,
    ) -> Result<OwnedObjectPath, PortalError> {
        let client = self.0.record("CreateSession", &header);
        if !self.0.mock.has_app_id {
            return Err(PortalError::NotAllowed("an app id is required".into()));
        }
        let sender = client.trim_start_matches(':').replace('.', "_");
        let session = format!(
            "{PATH}/session/{sender}/{}",
            text(&options, "session_handle_token")
        );
        self.0.seen.lock().unwrap().session = session.clone();
        let results = HashMap::from([("session_handle", Value::from(session))]);
        let token = text(&options, "handle_token");
        Ok(self
            .0
            .respond(connection, &client, &token, 0, results)
            .await)
    }

    async fn bind_shortcuts(
        &self,
        _session: ObjectPath<'_>,
        shortcuts: Vec<(String, HashMap<String, OwnedValue>)>,
        _parent: &str,
        options: HashMap<String, OwnedValue>,
        #[zbus(header)] header: Header<'_>,
        #[zbus(connection)] connection: &Connection,
    ) -> fdo::Result<OwnedObjectPath> {
        let client = self.0.record("BindShortcuts", &header);
        assert_eq!(text(&shortcuts[0].1, "preferred_trigger"), "CTRL+ALT+a");
        let token = text(&options, "handle_token");
        let Some(code) = self.0.mock.consent else {
            return Ok(OwnedObjectPath::try_from(format!("{PATH}/request/open")).unwrap());
        };
        let bound = vec![(
            shortcuts[0].0.clone(),
            HashMap::from([("trigger_description", Value::from(self.0.mock.trigger))]),
        )];
        let results = HashMap::from([("shortcuts", Value::from(bound))]);
        Ok(self
            .0
            .respond(connection, &client, &token, code, results)
            .await)
    }
}

struct Portal {
    frontend: Connection,
    backend: Connection,
    seen: Arc<Mutex<Seen>>,
}

impl Portal {
    fn new(bus: &Bus, mock: Mock) -> Self {
        let seen = Arc::default();
        let state = State {
            mock,
            seen: Arc::clone(&seen),
        };
        let frontend = bus.connect();
        let backend = bus.connect();
        block_on(async {
            let server = frontend.object_server();
            server.at(PATH, ShortcutsMock(state.clone())).await.unwrap();
            if mock.registry != Registry::Absent {
                server.at(PATH, RegistryMock(state)).await.unwrap();
            }
            frontend.request_name(PORTAL).await.unwrap();
            backend.request_name(BACKEND).await.unwrap();
        });
        Self {
            frontend,
            backend,
            seen,
        }
    }

    fn calls(&self) -> Vec<&'static str> {
        self.seen.lock().unwrap().calls.clone()
    }

    fn press(&self, from: &Connection) {
        let (client, session) = {
            let seen = self.seen.lock().unwrap();
            (seen.client.clone(), seen.session.clone())
        };
        let options = HashMap::from([("activation_token", Value::from("token-1"))]);
        block_on(from.emit_signal(
            Some(client.as_str()),
            PATH,
            "org.freedesktop.portal.GlobalShortcuts",
            "Activated",
            &(
                ObjectPath::try_from(session).unwrap(),
                "quick-review",
                1u64,
                options,
            ),
        ))
        .unwrap();
    }
}

fn next(events: &Events) -> Event {
    let end = Instant::now() + Duration::from_secs(10);
    loop {
        if let Ok(event) = events.try_recv() {
            return event;
        }
        assert!(Instant::now() < end, "no event");
        thread::sleep(Duration::from_millis(5));
    }
}

fn silent(events: &Events) {
    thread::sleep(Duration::from_millis(300));
    assert_eq!(events.try_recv().ok(), None);
}

fn until(done: impl Fn() -> bool) {
    let end = Instant::now() + Duration::from_secs(10);
    while !done() {
        assert!(Instant::now() < end, "timed out");
        thread::sleep(Duration::from_millis(5));
    }
}

fn state(state: ShortcutState) -> Event {
    Event::Shortcut(state)
}

fn unavailable(reason: Reason) -> Event {
    state(ShortcutState::Unavailable(reason))
}

fn bound() -> Event {
    state(ShortcutState::Bound("Ctrl+Alt+A".into()))
}

#[test]
fn binds_only_when_asked_and_reports_presses() {
    let bus = Bus::new();
    let portal = Portal::new(&bus, ACCEPT);
    let (platform, events) = bus.run();
    silent(&events);
    assert!(portal.calls().is_empty());

    platform.bind_shortcut();
    assert_eq!(next(&events), bound());
    assert_eq!(
        portal.calls(),
        ["Register", "CreateSession", "BindShortcuts"]
    );

    // Another peer cannot press the shortcut.
    portal.press(&bus.connect());
    silent(&events);
    portal.press(&portal.frontend);
    let token = Some("token-1".into());
    assert_eq!(next(&events), Event::Activated { token });

    // The portal refuses a second registration, so none is sent.
    platform.bind_shortcut();
    assert_eq!(next(&events), bound());
    assert_eq!(portal.calls()[3..], ["CreateSession", "BindShortcuts"]);
}

#[test]
fn a_released_shortcut_is_silent_until_bound_again() {
    let bus = Bus::new();
    let portal = Portal::new(&bus, ACCEPT);
    let (platform, events) = bus.run();
    platform.release_shortcut();
    platform.bind_shortcut();
    assert_eq!(next(&events), bound());

    platform.release_shortcut();
    thread::sleep(Duration::from_millis(300));
    portal.press(&portal.frontend);
    silent(&events);

    platform.bind_shortcut();
    assert_eq!(next(&events), bound());
    portal.press(&portal.frontend);
    assert!(matches!(next(&events), Event::Activated { .. }));
}

#[test]
fn a_denial_is_reported_once() {
    // Plasma answers 1 and GNOME answers 2.
    for code in [1, 2] {
        let bus = Bus::new();
        let mock = Mock {
            consent: Some(code),
            ..ACCEPT
        };
        let portal = Portal::new(&bus, mock);
        let (platform, events) = bus.run();
        platform.bind_shortcut();
        assert_eq!(next(&events), state(ShortcutState::Denied));
        silent(&events);
        assert_eq!(portal.calls().len(), 3);
    }
}

#[test]
fn an_empty_trigger_is_not_bound() {
    let bus = Bus::new();
    let mock = Mock {
        trigger: "",
        ..ACCEPT
    };
    let portal = Portal::new(&bus, mock);
    let (platform, events) = bus.run();
    platform.bind_shortcut();
    assert_eq!(next(&events), state(ShortcutState::NotBound));
    portal.press(&portal.frontend);
    silent(&events);
}

#[test]
fn a_refused_registration_stops_there() {
    let bus = Bus::new();
    let mock = Mock {
        registry: Registry::Refuses,
        ..ACCEPT
    };
    let portal = Portal::new(&bus, mock);
    let (platform, events) = bus.run();
    platform.bind_shortcut();
    assert_eq!(next(&events), unavailable(Reason::NotRegistered));
    assert_eq!(portal.calls(), ["Register"]);
}

#[test]
fn without_a_registry_the_session_decides() {
    let bus = Bus::new();
    let mock = Mock {
        registry: Registry::Absent,
        has_app_id: false,
        ..ACCEPT
    };
    let portal = Portal::new(&bus, mock);
    let (platform, events) = bus.run();
    platform.bind_shortcut();
    assert_eq!(next(&events), unavailable(Reason::NotRegistered));
    assert_eq!(portal.calls(), ["CreateSession"]);

    // An older portal that finds the application by other means.
    let bus = Bus::new();
    let mock = Mock {
        registry: Registry::Absent,
        ..ACCEPT
    };
    let _portal = Portal::new(&bus, mock);
    let (platform, events) = bus.run();
    platform.bind_shortcut();
    assert_eq!(next(&events), bound());
}

#[test]
fn a_portal_without_shortcuts_is_unsupported() {
    let bus = Bus::new();
    let seen = Arc::<Mutex<Seen>>::default();
    let registry = RegistryMock(State {
        mock: ACCEPT,
        seen: Arc::clone(&seen),
    });
    let frontend = bus.connect();
    block_on(frontend.object_server().at(PATH, registry)).unwrap();
    block_on(frontend.request_name(PORTAL)).unwrap();
    let (platform, events) = bus.run();
    platform.bind_shortcut();
    assert_eq!(next(&events), unavailable(Reason::Unsupported));
    // The refusal to hear the app ID twice is never provoked.
    platform.bind_shortcut();
    assert_eq!(next(&events), unavailable(Reason::Unsupported));
    assert_eq!(seen.lock().unwrap().calls, ["Register"]);
}

#[test]
fn a_closed_session_is_reported() {
    let bus = Bus::new();
    let portal = Portal::new(&bus, ACCEPT);
    let (platform, events) = bus.run();
    platform.bind_shortcut();
    assert_eq!(next(&events), bound());

    let (client, session) = {
        let seen = portal.seen.lock().unwrap();
        (seen.client.clone(), seen.session.clone())
    };
    block_on(portal.frontend.emit_signal(
        Some(client.as_str()),
        session.as_str(),
        "org.freedesktop.portal.Session",
        "Closed",
        &HashMap::<&str, Value>::new(),
    ))
    .unwrap();
    assert_eq!(next(&events), unavailable(Reason::SessionClosed));
    portal.press(&portal.frontend);
    silent(&events);
}

#[test]
fn a_missing_portal_is_reported() {
    let bus = Bus::new();
    let (platform, events) = bus.run();
    platform.bind_shortcut();
    assert_eq!(next(&events), unavailable(Reason::NoPortal));
}

#[test]
fn a_vanishing_backend_is_noticed_and_binding_works_again() {
    let bus = Bus::new();
    let portal = Portal::new(&bus, ACCEPT);
    let (platform, events) = bus.run();
    platform.bind_shortcut();
    assert_eq!(next(&events), bound());

    // Another backend coming and going means nothing.
    let other = bus.connect();
    block_on(other.request_name("org.freedesktop.impl.portal.desktop.gtk")).unwrap();
    drop(other);
    silent(&events);

    block_on(portal.backend.release_name(BACKEND)).unwrap();
    assert_eq!(next(&events), unavailable(Reason::BackendLost));
    portal.press(&portal.frontend);
    silent(&events);

    block_on(portal.backend.request_name(BACKEND)).unwrap();
    platform.bind_shortcut();
    assert_eq!(next(&events), bound());
}

#[test]
fn a_vanishing_portal_is_noticed_and_binding_works_again() {
    let bus = Bus::new();
    let portal = Portal::new(&bus, ACCEPT);
    let (platform, events) = bus.run();
    platform.bind_shortcut();
    assert_eq!(next(&events), bound());

    block_on(portal.frontend.release_name(PORTAL)).unwrap();
    assert_eq!(next(&events), unavailable(Reason::PortalLost));

    let portal = Portal::new_frontend(&bus);
    platform.bind_shortcut();
    assert_eq!(next(&events), bound());
    // The new process has to learn the app ID.
    assert_eq!(portal.calls()[0], "Register");
}

impl Portal {
    /// A restarted portal. The backend name is still taken by the old one.
    fn new_frontend(bus: &Bus) -> Self {
        let seen = Arc::default();
        let state = State {
            mock: ACCEPT,
            seen: Arc::clone(&seen),
        };
        let frontend = bus.connect();
        block_on(async {
            let server = frontend.object_server();
            server.at(PATH, ShortcutsMock(state.clone())).await.unwrap();
            server.at(PATH, RegistryMock(state)).await.unwrap();
            frontend.request_name(PORTAL).await.unwrap();
        });
        Self {
            backend: frontend.clone(),
            frontend,
            seen,
        }
    }
}

#[test]
fn a_portal_dying_during_consent_does_not_hang() {
    let bus = Bus::new();
    let mock = Mock {
        consent: None,
        ..ACCEPT
    };
    let portal = Portal::new(&bus, mock);
    let (platform, events) = bus.run();
    platform.bind_shortcut();
    until(|| portal.calls().contains(&"BindShortcuts"));
    // A second request while the dialog is open opens no other one.
    platform.bind_shortcut();
    silent(&events);
    assert_eq!(portal.calls().len(), 3);

    block_on(portal.frontend.release_name(PORTAL)).unwrap();
    assert_eq!(next(&events), unavailable(Reason::PortalLost));
    silent(&events);
}

#[test]
fn a_second_launch_is_forwarded() {
    let bus = Bus::new();
    let (_platform, events) = bus.run();

    assert!(matches!(
        bus.launch(None, Some("token-2")),
        Start::Forwarded
    ));
    let token = Some("token-2".into());
    assert_eq!(next(&events), Event::ShowRequested { token });

    let name = std::ffi::OsString::from_vec(b"/tmp/a b \xff.txt".to_vec());
    let path = PathBuf::from(name);
    assert!(matches!(bus.launch(Some(&path), None), Start::Forwarded));
    let token = None;
    assert_eq!(next(&events), Event::OpenRequested { path, token });

    let relative = Path::new("notes.txt");
    assert!(matches!(bus.launch(Some(relative), None), Start::Forwarded));
    let Event::OpenRequested { path, .. } = next(&events) else {
        panic!("no open request");
    };
    assert_eq!(path, std::env::current_dir().unwrap().join(relative));
}

#[test]
fn the_instance_refuses_invalid_requests() {
    let bus = Bus::new();
    let (_platform, events) = bus.run();
    let client = bus.connect();
    let long = [b"/".to_vec(), vec![b'a'; 4096]].concat();
    for bad in [b"relative".to_vec(), long, b"/a\0b".to_vec(), Vec::new()] {
        let reply = block_on(client.call_method(
            Some("nativefy.Instance"),
            "/nativefy/Instance",
            Some("nativefy.Instance1"),
            "Open",
            &(bad, ""),
        ));
        assert!(
            matches!(&reply, Err(zbus::Error::MethodError(name, ..))
                if name.as_str() == "org.freedesktop.DBus.Error.InvalidArgs"),
            "{reply:?}"
        );
    }
    silent(&events);
}

#[test]
fn simultaneous_launches_leave_one_instance() {
    const LAUNCHES: usize = 8;
    let bus = Bus::new();
    for _ in 0..5 {
        let barrier = Barrier::new(LAUNCHES);
        let results: Vec<Start> = thread::scope(|scope| {
            let threads: Vec<_> = (0..LAUNCHES)
                .map(|_| {
                    scope.spawn(|| {
                        barrier.wait();
                        bus.launch(None, None)
                    })
                })
                .collect();
            threads.into_iter().map(|t| t.join().unwrap()).collect()
        });
        let running: Vec<_> = results
            .into_iter()
            .filter_map(|result| match result {
                Start::Run(platform, events) => Some((platform, events)),
                Start::Forwarded => None,
            })
            .collect();
        assert_eq!(running.len(), 1);
        for _ in 1..LAUNCHES {
            let token = None;
            assert_eq!(next(&running[0].1), Event::ShowRequested { token });
        }
        drop(running);
        // The name is free again once the instance is gone.
        let probe = bus.connect();
        let dbus = block_on(fdo::DBusProxy::new(&probe)).unwrap();
        until(|| !block_on(dbus.name_has_owner("nativefy.Instance".try_into().unwrap())).unwrap());
    }
}

#[test]
fn a_hung_instance_does_not_block_the_start() {
    let bus = Bus::new();
    // Owns the name and never answers.
    let hung = bus.connect();
    let daemon_side = zbus::MessageStream::from(&hung);
    block_on(hung.request_name("nativefy.Instance")).unwrap();
    let started = Instant::now();
    let Start::Run(platform, _events) = bus.launch(None, None) else {
        panic!("forwarded to nobody");
    };
    assert!(started.elapsed() < Duration::from_secs(30));
    assert_eq!(
        platform.single_instance_failure(),
        Some(Reason::ForwardFailed)
    );
    drop(daemon_side);
}

#[test]
fn without_a_session_bus_the_app_runs_alone() {
    let launch = Launch {
        bus_address: Some("unix:path=/nonexistent/bus".into()),
        ..Launch::default()
    };
    let Start::Run(platform, events) = start(launch) else {
        panic!("forwarded");
    };
    assert_eq!(
        platform.single_instance_failure(),
        Some(Reason::NoSessionBus)
    );
    platform.bind_shortcut();
    assert_eq!(next(&events), unavailable(Reason::NoSessionBus));
}

#[test]
fn a_network_bus_is_never_contacted() {
    let server = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let port = server.local_addr().unwrap().port();
    let contacted = Arc::new(AtomicBool::new(false));
    let seen = Arc::clone(&contacted);
    thread::spawn(move || {
        // Dropping the stream fails the handshake, so a fault cannot hang.
        for _stream in server.incoming() {
            seen.store(true, Ordering::SeqCst);
        }
    });
    let launch = Launch {
        bus_address: Some(format!("tcp:host=127.0.0.1,port={port}")),
        ..Launch::default()
    };
    let Start::Run(platform, _events) = start(launch) else {
        panic!("forwarded");
    };
    thread::sleep(Duration::from_millis(100));
    assert!(!contacted.load(Ordering::SeqCst));
    assert_eq!(platform.single_instance_failure(), Some(Reason::RemoteBus));
}

type Windows = Vec<(
    String,
    String,
    String,
    i32,
    f64,
    HashMap<String, OwnedValue>,
)>;

struct Runner {
    ran: Arc<Mutex<Vec<String>>>,
}

#[interface(name = "org.kde.krunner1")]
impl Runner {
    #[zbus(name = "Match")]
    fn find(&self, _query: &str) -> Windows {
        [("0_a", "x - Nativefy - Browser"), ("0_b", "x - Nativefy")]
            .map(|(id, title)| {
                let icon = String::new();
                (id.into(), title.into(), icon, 100, 0.8, HashMap::new())
            })
            .into()
    }

    fn run(&self, id: &str, _action: &str) {
        self.ran.lock().unwrap().push(id.to_owned());
    }
}

#[test]
fn only_the_window_with_the_exact_title_is_raised() {
    let bus = Bus::new();
    let ran = Arc::new(Mutex::new(Vec::new()));
    let kwin = bus.connect();
    block_on(async {
        let runner = Runner {
            ran: Arc::clone(&ran),
        };
        kwin.object_server()
            .at("/WindowsRunner", runner)
            .await
            .unwrap();
        kwin.request_name("org.kde.KWin").await.unwrap();
    });
    let (platform, _events) = bus.run();
    platform.raise(vec!["Nativefy".into()]);
    thread::sleep(Duration::from_millis(300));
    assert!(ran.lock().unwrap().is_empty());
    platform.raise(vec!["gone - Nativefy".into(), "x - Nativefy".into()]);
    until(|| !ran.lock().unwrap().is_empty());
    assert_eq!(*ran.lock().unwrap(), ["0_b"]);
}
