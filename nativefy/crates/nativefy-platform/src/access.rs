//! The text field of another program, through the accessibility bus. Called
//! only after the user asked. It listens to no events and turns nothing on.

use std::path::Path;
use std::pin::Pin;
use std::task::Poll;
use std::time::{Duration, Instant};

use zbus::connection::{Builder, Connection};
use zbus::export::serde::Serialize;
use zbus::export::serde::de::DeserializeOwned;
use zbus::fdo::{DBusProxy, PropertiesProxy};
use zbus::zvariant::{DynamicType, OwnedObjectPath, Type};

const BUS: &str = "org.a11y.Bus";
const REGISTRY: &str = "org.a11y.atspi.Registry";
const ROOT: &str = "/org/a11y/atspi/accessible/root";
const ACCESSIBLE: &str = "org.a11y.atspi.Accessible";
const TEXT: &str = "org.a11y.atspi.Text";
const EDITABLE_TEXT: &str = "org.a11y.atspi.EditableText";

const PASSWORD: u32 = 40;
const ACTIVE: u64 = 1 << 1;
const EDITABLE: u64 = 1 << 7;
const FOCUSED: u64 = 1 << 12;
const SHOWING: u64 = 1 << 25;
const READ_ONLY: u64 = 1 << 43;

/// A program that hangs may not hold the menu back for longer.
const SEARCH_CALL: Duration = Duration::from_millis(300);
const SEARCH: Duration = Duration::from_millis(700);
const NODES: usize = 3000;
/// A large text needs time for each call.
const FIELD_CALL: Duration = Duration::from_secs(5);
/// Characters of the whole text.
const LONGEST: i32 = 1 << 20;

/// Programs whose fields passed `editors.sh`, and whether they count the
/// length of inserted text in UTF-16 units. The others count bytes.
const VERIFIED: [(&str, bool); 3] = [
    ("gnome-text-editor", false),
    ("kate", true),
    ("kwrite", true),
];

/// The program that had the focus. Its text was not read.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Origin {
    /// File name of the program. `None` if it cannot be told.
    pub app: Option<String>,
    /// The focus is in a password field.
    pub protected: bool,
    /// Only in programs where replacing was verified.
    pub field: Option<Field>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Field {
    address: String,
    node: Node,
    utf16: bool,
}

/// Unique bus name and object path.
type Node = (String, OwnedObjectPath);

/// The selection of a field and all text around it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Selected {
    pub text: String,
    range: (i32, i32),
    before: String,
    after: String,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AccessError {
    /// The program or its field is gone or does not answer.
    Unreachable,
    NothingSelected,
    /// Too long, or more than one selection.
    Unsupported,
    /// Not the text that was read. Nothing was written.
    Changed,
    ReadOnly,
    /// The program refused. Its text is as before.
    Refused,
    /// Something was written, but not as asked, or no answer came.
    Uncertain,
}

/// Their own windows can say that they are active all the time.
const SHELLS: [&str; 3] = ["gnome-shell", "plasmashell", "kwin_wayland"];

type Tasks<'a, T> = Vec<Pin<Box<dyn Future<Output = T> + Send + 'a>>>;

/// Runs all at once and keeps the order.
async fn all<T>(mut tasks: Tasks<'_, T>) -> Vec<T> {
    let mut done: Vec<Option<T>> = tasks.iter().map(|_| None).collect();
    std::future::poll_fn(move |context| {
        for (task, done) in tasks.iter_mut().zip(&mut done) {
            if done.is_none()
                && let Poll::Ready(value) = task.as_mut().poll(context)
            {
                *done = Some(value);
            }
        }
        if done.iter().any(Option::is_none) {
            return Poll::Pending;
        }
        Poll::Ready(done.iter_mut().filter_map(Option::take).collect())
    })
    .await
}

async fn open(address: &str, timeout: Duration) -> Option<Connection> {
    let address: zbus::Address = address.parse().ok()?;
    if !matches!(address.transport(), zbus::address::Transport::Unix(_)) {
        return None;
    }
    let builder = Builder::address(address).ok()?.method_timeout(timeout);
    builder.build().await.ok()
}

async fn call<B, R>(
    bus: &Connection,
    node: &Node,
    interface: &str,
    method: &str,
    body: &B,
) -> Option<R>
where
    B: Serialize + DynamicType + Sync,
    R: DeserializeOwned + Type,
{
    let reply = bus
        .call_method(
            Some(node.0.as_str()),
            &node.1,
            Some(interface),
            method,
            body,
        )
        .await
        .ok()?;
    reply.body().deserialize().ok()
}

async fn states(bus: &Connection, node: &Node) -> Option<u64> {
    let bits: Vec<u32> = call(bus, node, ACCESSIBLE, "GetState", &()).await?;
    Some(u64::from(*bits.first()?) | u64::from(*bits.get(1)?) << 32)
}

async fn children(bus: &Connection, node: &Node) -> Vec<Node> {
    call(bus, node, ACCESSIBLE, "GetChildren", &())
        .await
        .unwrap_or_default()
}

async fn states_of(bus: &Connection, nodes: Vec<Node>) -> Vec<(Node, u64)> {
    let tasks = nodes.iter().map(|node| Box::pin(states(bus, node)) as _);
    let found = all(tasks.collect::<Tasks<_>>()).await;
    let known = nodes.into_iter().zip(found);
    known.filter_map(|(node, s)| Some((node, s?))).collect()
}

async fn active_window(bus: &Connection, app: Node) -> Option<Node> {
    let windows = states_of(bus, children(bus, &app).await).await;
    windows.into_iter().find(|w| w.1 & ACTIVE != 0).map(|w| w.0)
}

/// The focused node below `window` that holds text.
async fn focused_text(bus: &Connection, window: Node, start: Instant) -> Option<(Node, u64)> {
    let mut level = vec![window];
    let mut seen = 0;
    while !level.is_empty() && seen < NODES && start.elapsed() < SEARCH {
        seen += level.len();
        let mut shown = states_of(bus, level).await;
        shown.retain(|(_, states)| states & SHOWING != 0);
        for (node, states) in &shown {
            if states & FOCUSED != 0 {
                let interfaces: Vec<String> = call(bus, node, ACCESSIBLE, "GetInterfaces", &())
                    .await
                    .unwrap_or_default();
                if interfaces.iter().any(|i| i == TEXT) {
                    return Some((node.clone(), *states));
                }
            }
        }
        let tasks = shown
            .iter()
            .map(|(node, _)| Box::pin(children(bus, node)) as _);
        level = all(tasks.collect::<Tasks<_>>()).await.concat();
    }
    None
}

async fn program(bus: &Connection, name: &str) -> Option<String> {
    let proxy = DBusProxy::new(bus).await.ok()?;
    let name = name.try_into().ok()?;
    let pid = proxy.get_connection_unix_process_id(name).await.ok()?;
    let path = std::fs::read_link(format!("/proc/{pid}/exe")).ok()?;
    let name = Path::new(&path).file_name()?.to_str()?;
    // After an upgrade the old file is gone.
    Some(name.trim_end_matches(" (deleted)").to_owned())
}

pub(crate) async fn locate(session: Option<Connection>) -> Origin {
    match session {
        Some(session) => search(&session).await.unwrap_or_default(),
        None => Origin::default(),
    }
}

async fn search(session: &Connection) -> Option<Origin> {
    let start = Instant::now();
    let names = DBusProxy::new(session).await.ok()?;
    // Asking a name without owner would start the service.
    if !names.name_has_owner(BUS.try_into().ok()?).await.ok()? {
        return None;
    }
    let node = (BUS.to_owned(), "/org/a11y/bus".try_into().ok()?);
    let address: String = call(session, &node, BUS, "GetAddress", &()).await?;
    let bus = &open(&address, SEARCH_CALL).await?;

    let root = (REGISTRY.to_owned(), ROOT.try_into().ok()?);
    let apps = children(bus, &root).await.into_iter();
    let windows: Vec<Option<Node>> = all(apps
        .map(|app| Box::pin(active_window(bus, app)) as _)
        .collect())
    .await;
    let mut active = Vec::new();
    for window in windows.into_iter().flatten() {
        let app = program(bus, &window.0).await;
        if !app.as_deref().is_some_and(|app| SHELLS.contains(&app)) {
            active.push((app, window));
        }
    }
    // Two active windows leave the program unknown.
    let (app, window) = active.pop().filter(|_| active.is_empty())?;
    let mut origin = Origin {
        app,
        ..Origin::default()
    };
    if let Some((node, states)) = focused_text(bus, window, start).await {
        let role: Option<u32> = call(bus, &node, ACCESSIBLE, "GetRole", &()).await;
        origin.protected = role.is_none_or(|role| role == PASSWORD);
        let verified = VERIFIED
            .iter()
            .find(|(name, _)| Some(*name) == origin.app.as_deref());
        if let Some(&(_, utf16)) = verified
            && !origin.protected
            && writable(states)
        {
            origin.field = Some(Field {
                address,
                node,
                utf16,
            });
        }
    }
    Some(origin)
}

fn writable(states: u64) -> bool {
    states & EDITABLE != 0 && states & READ_ONLY == 0
}

async fn slice(bus: &Connection, node: &Node, start: i32, end: i32) -> Result<String, AccessError> {
    if start == end {
        return Ok(String::new());
    }
    call(bus, node, TEXT, "GetText", &(start, end))
        .await
        .ok_or(AccessError::Unreachable)
}

async fn count(bus: &Connection, node: &Node) -> Result<i32, AccessError> {
    let read = async {
        let proxy = PropertiesProxy::builder(bus)
            .destination(node.0.as_str())
            .ok()?
            .path(&node.1)
            .ok()?
            .build()
            .await
            .ok()?;
        let name = TEXT.try_into().ok()?;
        let value = proxy.get(name, "CharacterCount").await.ok()?;
        i32::try_from(value).ok()
    };
    read.await.ok_or(AccessError::Unreachable)
}

async fn whole(bus: &Connection, node: &Node) -> Result<String, AccessError> {
    slice(bus, node, 0, count(bus, node).await?).await
}

async fn selected(bus: &Connection, node: &Node) -> Result<Selected, AccessError> {
    let gone = AccessError::Unreachable;
    let count = count(bus, node).await?;
    if count > LONGEST {
        return Err(AccessError::Unsupported);
    }
    let selections: i32 = call(bus, node, TEXT, "GetNSelections", &())
        .await
        .ok_or(gone)?;
    match selections {
        0 => return Err(AccessError::NothingSelected),
        1 => {}
        _ => return Err(AccessError::Unsupported),
    }
    let (a, b): (i32, i32) = call(bus, node, TEXT, "GetSelection", &0i32)
        .await
        .ok_or(gone)?;
    let (start, end) = (a.min(b), a.max(b));
    if start == end {
        return Err(AccessError::NothingSelected);
    }
    if start < 0 || end > count {
        return Err(AccessError::Unsupported);
    }
    Ok(Selected {
        text: slice(bus, node, start, end).await?,
        range: (start, end),
        before: slice(bus, node, 0, start).await?,
        after: slice(bus, node, end, count).await?,
    })
}

impl Selected {
    /// For tests of the caller.
    #[doc(hidden)]
    pub fn synthetic(text: &str) -> Self {
        Self {
            text: text.into(),
            range: (0, 1),
            before: String::new(),
            after: String::new(),
        }
    }
}

impl Field {
    /// For tests of the caller. It never answers.
    #[doc(hidden)]
    pub fn synthetic() -> Self {
        Self {
            address: String::new(),
            node: (String::new(), OwnedObjectPath::default()),
            utf16: false,
        }
    }

    /// Reads the selection once.
    pub async fn read(self) -> Result<Selected, AccessError> {
        let bus = self.connect().await?;
        selected(&bus, &self.node).await
    }

    async fn connect(&self) -> Result<Connection, AccessError> {
        open(&self.address, FIELD_CALL)
            .await
            .ok_or(AccessError::Unreachable)
    }

    /// Replaces the selection if the field is exactly as it was read. It
    /// writes once and never tries again. The new text goes in before the old
    /// one goes out, so a failure between them loses nothing.
    pub async fn replace(self, old: Selected, new: String) -> Result<(), AccessError> {
        let (bus, node) = (&self.connect().await?, &self.node);
        let states = states(bus, node).await.ok_or(AccessError::Unreachable)?;
        if !writable(states) {
            return Err(AccessError::ReadOnly);
        }
        match selected(bus, node).await {
            Ok(now) if now == old => {}
            Err(AccessError::Unreachable) => return Err(AccessError::Unreachable),
            _ => return Err(AccessError::Changed),
        }
        let Selected {
            text,
            range: (start, end),
            before,
            after,
        } = &old;
        // The return values are not trusted. The text tells.
        if !new.is_empty() {
            let length = if self.utf16 {
                new.encode_utf16().count()
            } else {
                new.len()
            };
            let length = i32::try_from(length).map_err(|_| AccessError::Unsupported)?;
            let body = (*end, new.as_str(), length);
            let _: Option<bool> = call(bus, node, EDITABLE_TEXT, "InsertText", &body).await;
            let now = whole(bus, node).await.map_err(|_| AccessError::Uncertain)?;
            if now == [before, text, after].map(String::as_str).concat() {
                return Err(AccessError::Refused);
            }
            if now != [before, text, new.as_str(), after].concat() {
                return Err(AccessError::Uncertain);
            }
        }
        let _: Option<bool> = call(bus, node, EDITABLE_TEXT, "DeleteText", &(start, end)).await;
        match whole(bus, node).await {
            Ok(now) if now == [before, new.as_str(), after].concat() => Ok(()),
            Ok(now)
                if new.is_empty() && now == [before, text, after].map(String::as_str).concat() =>
            {
                Err(AccessError::Refused)
            }
            _ => Err(AccessError::Uncertain),
        }
    }
}
