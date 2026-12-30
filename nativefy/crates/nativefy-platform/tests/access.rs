//! Reading and replacing the selection of another program, against a mock
//! editor on a private bus. The mock is this test program under another name,
//! since the name of the program decides whether it may be written to.
#![cfg(target_os = "linux")]

#[path = "common/bus.rs"]
mod bus;

use std::process::{Child, Command};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use bus::Bus;
use nativefy_platform::{AccessError, Field, Origin, Selected};
use zbus::block_on;
use zbus::connection::Connection;
use zbus::zvariant::OwnedObjectPath;

const START: &str = "Café 🧬 teh cell.";
const ROOT: &str = "/org/a11y/atspi/accessible/root";

/// What the mock does wrong.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
enum Fault {
    #[default]
    None,
    /// Says yes and does nothing, as GTK 3 does for read-only fields.
    Lies,
    KeepsOld,
    Garbles,
    ReadOnly,
    Password,
    Unselected,
    Twice,
}

const FAULTS: [Fault; 8] = [
    Fault::None,
    Fault::Lies,
    Fault::KeepsOld,
    Fault::Garbles,
    Fault::ReadOnly,
    Fault::Password,
    Fault::Unselected,
    Fault::Twice,
];

struct State {
    /// UTF-16 units, as Qt counts.
    text: Vec<u16>,
    selection: (i32, i32),
    fault: Fault,
    reads: u32,
    writes: u32,
}

type Shared = Arc<Mutex<State>>;

fn units(text: &str) -> Vec<u16> {
    text.encode_utf16().collect()
}

/// A program, its window or its field.
struct Node {
    bus: String,
    child: Option<&'static str>,
    states: u64,
    field: Option<Shared>,
    /// Never answers.
    hangs: bool,
}

#[zbus::interface(name = "org.a11y.atspi.Accessible")]
impl Node {
    async fn get_children(&self) -> Vec<(String, OwnedObjectPath)> {
        if self.hangs {
            std::future::pending::<()>().await;
        }
        let child = self.child.iter();
        child
            .map(|path| (self.bus.clone(), (*path).try_into().unwrap()))
            .collect()
    }

    fn get_state(&self) -> Vec<u32> {
        let mut states = self.states;
        if let Some(field) = &self.field
            && field.lock().unwrap().fault == Fault::ReadOnly
        {
            states &= !(1 << 7);
        }
        vec![states as u32, (states >> 32) as u32]
    }

    fn get_role(&self) -> u32 {
        let field = self.field.as_ref().unwrap().lock().unwrap();
        if field.fault == Fault::Password {
            40
        } else {
            61
        }
    }

    fn get_interfaces(&self) -> Vec<&'static str> {
        match self.field {
            Some(_) => vec!["org.a11y.atspi.Accessible", "org.a11y.atspi.Text"],
            None => vec!["org.a11y.atspi.Accessible"],
        }
    }
}

struct Text(Shared);

#[zbus::interface(name = "org.a11y.atspi.Text")]
impl Text {
    #[zbus(property)]
    fn character_count(&self) -> i32 {
        self.0.lock().unwrap().text.len() as i32
    }

    #[zbus(name = "GetNSelections")]
    fn get_n_selections(&self) -> i32 {
        match self.0.lock().unwrap().fault {
            Fault::Unselected => 0,
            Fault::Twice => 2,
            _ => 1,
        }
    }

    fn get_selection(&self, _number: i32) -> (i32, i32) {
        self.0.lock().unwrap().selection
    }

    fn get_text(&self, start: i32, end: i32) -> String {
        let mut state = self.0.lock().unwrap();
        state.reads += 1;
        String::from_utf16(&state.text[start as usize..end as usize]).unwrap()
    }
}

struct EditableText(Shared);

#[zbus::interface(name = "org.a11y.atspi.EditableText")]
impl EditableText {
    fn insert_text(&self, position: i32, text: &str, length: i32) -> bool {
        let mut state = self.0.lock().unwrap();
        state.writes += 1;
        let mut new = units(text);
        // Qt fills up or cuts to the given length.
        new.resize(length as usize, 0);
        if state.fault == Fault::Garbles {
            new.push(u16::from(b'?'));
        }
        if state.fault != Fault::Lies {
            let at = position as usize;
            state.text.splice(at..at, new);
        }
        true
    }

    fn delete_text(&self, start: i32, end: i32) -> bool {
        let mut state = self.0.lock().unwrap();
        state.writes += 1;
        if !matches!(state.fault, Fault::Lies | Fault::KeepsOld) {
            state.text.drain(start as usize..end as usize);
        }
        true
    }
}

/// How the test talks to the mock.
struct Control(Shared);

#[zbus::interface(name = "test.Control")]
impl Control {
    fn set(&self, text: &str, start: i32, end: i32, fault: u32) {
        let mut state = self.0.lock().unwrap();
        state.text = units(text);
        state.selection = (start, end);
        state.fault = FAULTS[fault as usize];
        (state.reads, state.writes) = (0, 0);
    }

    fn get(&self) -> (String, u32, u32) {
        let state = self.0.lock().unwrap();
        let text = String::from_utf16_lossy(&state.text);
        (text, state.reads, state.writes)
    }
}

/// The mock program. Started by the tests under the name of an editor.
#[test]
#[ignore = "a helper process of the other tests"]
fn mock() {
    let Ok(address) = std::env::var("MOCK_BUS") else {
        return;
    };
    let own = std::env::var("MOCK_NAME").unwrap();
    let hangs = std::env::var_os("MOCK_HANGS").is_some();
    block_on(async {
        let bus = zbus::connection::Builder::address(address.as_str())
            .unwrap()
            .build()
            .await
            .unwrap();
        let state = Arc::new(Mutex::new(State {
            text: units(START),
            selection: (8, 11),
            fault: Fault::None,
            reads: 0,
            writes: 0,
        }));
        let node = |child, states, field| Node {
            bus: bus.unique_name().unwrap().to_string(),
            child,
            states,
            field,
            hangs,
        };
        let (showing, active) = (1 << 25, 1 << 1);
        let field = showing | 1 << 7 | 1 << 12;
        let server = bus.object_server();
        let window = node(Some("/field"), showing | active, None);
        server
            .at(ROOT, node(Some("/window"), 0, None))
            .await
            .unwrap();
        server.at("/window", window).await.unwrap();
        let shared = || Arc::clone(&state);
        server
            .at("/field", node(None, field, Some(shared())))
            .await
            .unwrap();
        server.at("/field", Text(shared())).await.unwrap();
        server.at("/field", EditableText(shared())).await.unwrap();
        server.at("/control", Control(shared())).await.unwrap();
        bus.request_name(own.as_str()).await.unwrap();
        std::future::pending::<()>().await;
    });
}

/// The accessibility bus and its list of programs. One daemon plays both.
struct Registry(Arc<Mutex<Vec<String>>>);

#[zbus::interface(name = "org.a11y.atspi.Accessible")]
impl Registry {
    fn get_children(&self) -> Vec<(String, OwnedObjectPath)> {
        let names = self.0.lock().unwrap().clone();
        let names = names.into_iter();
        names.map(|name| (name, ROOT.try_into().unwrap())).collect()
    }
}

struct Launcher(String);

#[zbus::interface(name = "org.a11y.Bus")]
impl Launcher {
    fn get_address(&self) -> String {
        self.0.clone()
    }
}

struct Desktop {
    names: Arc<Mutex<Vec<String>>>,
    programs: Vec<Child>,
    folder: tempfile::TempDir,
    connection: Connection,
    bus: Bus,
}

impl Desktop {
    fn new(program: &str) -> Self {
        let bus = Bus::new();
        let connection = bus.connect();
        let names = Arc::default();
        block_on(async {
            let server = connection.object_server();
            server.at(ROOT, Registry(Arc::clone(&names))).await.unwrap();
            let launcher = Launcher(bus.address.clone());
            server.at("/org/a11y/bus", launcher).await.unwrap();
            for name in ["org.a11y.atspi.Registry", "org.a11y.Bus"] {
                connection.request_name(name).await.unwrap();
            }
        });
        let mut desktop = Self {
            names,
            programs: Vec::new(),
            // On the disk of this program, for a hard link to it.
            folder: tempfile::tempdir_in(env!("CARGO_TARGET_TMPDIR")).unwrap(),
            connection,
            bus,
        };
        desktop.start(program, "test.Editor", false);
        desktop
    }

    fn start(&mut self, program: &str, name: &str, hangs: bool) {
        let path = self.folder.path().join(program);
        if !path.exists() {
            std::fs::hard_link(std::env::current_exe().unwrap(), &path).unwrap();
        }
        let mut command = Command::new(path);
        command
            .args(["--exact", "mock", "--ignored"])
            .env("MOCK_BUS", &self.bus.address)
            .env("MOCK_NAME", name)
            .stdout(std::process::Stdio::null());
        if hangs {
            command.env("MOCK_HANGS", "1");
        }
        self.programs.push(command.spawn().unwrap());
        let start = Instant::now();
        let proxy = block_on(zbus::fdo::DBusProxy::new(&self.connection)).unwrap();
        let owner = loop {
            match block_on(proxy.get_name_owner(name.try_into().unwrap())) {
                Ok(owner) => break owner.to_string(),
                Err(_) => assert!(start.elapsed() < Duration::from_secs(20), "no mock"),
            }
            std::thread::sleep(Duration::from_millis(10));
        };
        self.names.lock().unwrap().push(owner);
    }

    fn control<B, R>(&self, method: &str, body: &B) -> R
    where
        B: zbus::export::serde::Serialize + zbus::zvariant::DynamicType + Sync,
        R: zbus::export::serde::de::DeserializeOwned + zbus::zvariant::Type,
    {
        let (name, interface) = (Some("test.Editor"), Some("test.Control"));
        let call = self
            .connection
            .call_method(name, "/control", interface, method, body);
        block_on(call).unwrap().body().deserialize().unwrap()
    }

    fn set(&self, text: &str, selection: (i32, i32), fault: Fault) {
        let fault = FAULTS.iter().position(|f| *f == fault).unwrap() as u32;
        self.control("Set", &(text, selection.0, selection.1, fault))
    }

    /// The text, and how often it was read and written.
    fn get(&self) -> (String, u32, u32) {
        self.control("Get", &())
    }

    fn text(&self) -> String {
        self.get().0
    }

    fn locate(&self) -> Origin {
        let (platform, _events) = self.bus.run();
        block_on(platform.locate())
    }

    fn read(&self) -> (Field, Selected) {
        let field = self.locate().field.expect("a field");
        let selected = block_on(field.clone().read()).unwrap();
        (field, selected)
    }
}

impl Drop for Desktop {
    fn drop(&mut self) {
        for program in &mut self.programs {
            _ = program.kill();
            _ = program.wait();
        }
    }
}

fn replace((field, selected): (Field, Selected), new: &str) -> Result<(), AccessError> {
    block_on(field.replace(selected, new.to_owned()))
}

#[test]
fn the_selection_is_read_on_request_and_replaced_once() {
    let desktop = Desktop::new("kate");
    let origin = desktop.locate();
    assert_eq!(origin.app.as_deref(), Some("kate"));
    assert!(!origin.protected);
    assert_eq!(desktop.get().1, 0, "locating reads no text");

    let (field, selected) = desktop.read();
    assert_eq!(selected.text, "teh");
    assert_eq!(
        replace((field.clone(), selected.clone()), "thé 🧬 big"),
        Ok(())
    );
    let (text, _, writes) = desktop.get();
    assert_eq!((text.as_str(), writes), ("Café 🧬 thé 🧬 big cell.", 2));
    // The same request again finds another text.
    assert_eq!(replace((field, selected), "the"), Err(AccessError::Changed));
    assert_eq!(desktop.get().2, 2);

    // To the edges of the text, backwards, and with nothing.
    desktop.set("one", (3, 0), Fault::None);
    assert_eq!(replace(desktop.read(), "two\nlines"), Ok(()));
    assert_eq!(desktop.text(), "two\nlines");
    desktop.set("one two", (3, 7), Fault::None);
    assert_eq!(replace(desktop.read(), ""), Ok(()));
    assert_eq!(desktop.text(), "one");
}

#[test]
fn any_change_since_the_read_stops_the_write() {
    let desktop = Desktop::new("kate");
    let changes = [
        // The same word elsewhere, another selection, a change around it.
        ("teh Café 🧬 teh cell.", (0, 3)),
        (START, (8, 12)),
        ("Cafe 🧬 teh cell.", (8, 11)),
        ("Café 🧬 teh cell!", (8, 11)),
        ("Café 🧬 the cell.", (8, 11)),
    ];
    for (text, selection) in changes {
        desktop.set(START, (8, 11), Fault::None);
        let read = desktop.read();
        desktop.set(text, selection, Fault::None);
        assert_eq!(replace(read, "the"), Err(AccessError::Changed), "{text}");
        assert_eq!((desktop.text().as_str(), desktop.get().2), (text, 0));
    }
    desktop.set(START, (8, 11), Fault::None);
    let read = desktop.read();
    desktop.set(START, (8, 11), Fault::Unselected);
    assert_eq!(replace(read, "the"), Err(AccessError::Changed));
    assert_eq!(desktop.get().2, 0);
}

#[test]
fn a_write_that_fails_is_told_and_loses_nothing() {
    let desktop = Desktop::new("kate");
    let faults = [
        (Fault::Lies, AccessError::Refused, START, 1),
        (Fault::ReadOnly, AccessError::ReadOnly, START, 0),
        (
            Fault::KeepsOld,
            AccessError::Uncertain,
            "Café 🧬 tehthe cell.",
            2,
        ),
        (
            Fault::Garbles,
            AccessError::Uncertain,
            "Café 🧬 tehthe? cell.",
            1,
        ),
    ];
    for (fault, error, left, writes) in faults {
        desktop.set(START, (8, 11), Fault::None);
        let read = desktop.read();
        desktop.set(START, (8, 11), fault);
        assert_eq!(replace(read, "the"), Err(error), "{fault:?}");
        let (text, _, wrote) = desktop.get();
        assert_eq!((text.as_str(), wrote), (left, writes), "{fault:?}");
    }
    // Deleting only.
    desktop.set(START, (8, 11), Fault::Lies);
    assert_eq!(replace(desktop.read(), ""), Err(AccessError::Refused));

    // The program ends before the answer.
    let mut desktop = desktop;
    desktop.set(START, (8, 11), Fault::None);
    let read = desktop.read();
    desktop.programs[0].kill().unwrap();
    desktop.programs[0].wait().unwrap();
    assert_eq!(replace(read, "the"), Err(AccessError::Unreachable));
}

#[test]
fn only_verified_programs_and_open_fields_are_offered() {
    let desktop = Desktop::new("kate");
    desktop.set(START, (8, 11), Fault::Password);
    let origin = desktop.locate();
    assert!(origin.protected && origin.field.is_none());
    desktop.set(START, (8, 11), Fault::ReadOnly);
    let origin = desktop.locate();
    assert!(!origin.protected && origin.field.is_none());
    for (fault, error) in [
        (Fault::Unselected, AccessError::NothingSelected),
        (Fault::Twice, AccessError::Unsupported),
    ] {
        desktop.set(START, (8, 11), fault);
        let field = desktop.locate().field.unwrap();
        assert_eq!(block_on(field.read()), Err(error));
        assert_eq!(desktop.get().1, 0);
    }
    desktop.set(START, (3, 3), Fault::None);
    let field = desktop.locate().field.unwrap();
    assert_eq!(block_on(field.read()), Err(AccessError::NothingSelected));

    let other = Desktop::new("other-editor");
    let origin = other.locate();
    assert_eq!(origin.app.as_deref(), Some("other-editor"));
    assert!(origin.field.is_none() && !origin.protected);
}

#[test]
fn a_hanging_or_unclear_desktop_does_not_hold_the_menu_back() {
    let mut desktop = Desktop::new("kate");
    desktop.start("hanging", "test.Hanging", true);
    let start = Instant::now();
    assert_eq!(desktop.locate().app.as_deref(), Some("kate"));
    assert!(start.elapsed() < Duration::from_millis(1500));
    // The shell says that it is active all the time.
    desktop.start("gnome-shell", "test.Shell", false);
    assert!(desktop.locate().field.is_some());
    // With two active windows nobody can tell.
    desktop.start("kwrite", "test.Second", false);
    assert_eq!(desktop.locate(), Origin::default());

    // No accessibility bus at all. It is not started.
    let bus = Bus::new();
    let (platform, _events) = bus.run();
    assert_eq!(block_on(platform.locate()), Origin::default());
}
