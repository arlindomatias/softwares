//! The GlobalShortcuts portal. One thread sleeps until the bus or the caller
//! has something.

use std::collections::HashMap;
use std::pin::Pin;
use std::sync::{Arc, Mutex, PoisonError};

use async_channel::{Receiver, Sender};
use futures_lite::{Stream, StreamExt, future, stream};
use nativefy_core::IDENTITY;
use zbus::connection::Connection;
use zbus::export::serde::Serialize;
use zbus::fdo::DBusProxy;
use zbus::message::Message;
use zbus::zvariant::{DynamicType, OwnedObjectPath, OwnedValue, Value};
use zbus::{MatchRule, MessageStream, message};

use crate::{Command, Event, Reason, ShortcutState};

const PORTAL: &str = "org.freedesktop.portal.Desktop";
const PATH: &str = "/org/freedesktop/portal/desktop";
const SHORTCUTS: &str = "org.freedesktop.portal.GlobalShortcuts";
const SESSION: &str = "org.freedesktop.portal.Session";
const REQUEST: &str = "org.freedesktop.portal.Request";
const REGISTRY: &str = "org.freedesktop.host.portal.Registry";
const BUS: &str = "org.freedesktop.DBus";
const BACKENDS: &str = "org.freedesktop.impl.portal.desktop";
/// Backends that serve global shortcuts. Others may come and go.
const SHORTCUT_BACKENDS: [&str; 3] = ["gnome", "kde", "hyprland"];

const ID: &str = "quick-review";
const DESCRIPTION: &str = "Open Nativefy quick review";
const TRIGGER: &str = "CTRL+ALT+a";

type Results = HashMap<String, OwnedValue>;
type Signals = Pin<Box<dyn Stream<Item = Message> + Send>>;

/// The portal process that already knows the app ID. It refuses to hear it
/// twice, even after a binding that failed later.
type Registered = Arc<Mutex<Option<String>>>;

struct Session {
    path: OwnedObjectPath,
    /// The portal process that holds it.
    owner: String,
}

struct Binding {
    session: Option<Session>,
    state: ShortcutState,
}

enum Next {
    Bind,
    Release,
    Signal(Message),
    Bound(Binding),
    Stop,
}

pub(crate) fn spawn(connection: Connection, events: Sender<Event>) -> Sender<Command> {
    let (sender, commands) = async_channel::unbounded();
    let spawned = std::thread::Builder::new()
        .name("nativefy-portal".into())
        .spawn({
            let events = events.clone();
            move || zbus::block_on(run(connection, commands, events))
        });
    if spawned.is_err() {
        let state = ShortcutState::Unavailable(Reason::PortalError);
        _ = events.try_send(Event::Shortcut(state));
    }
    sender
}

async fn run(connection: Connection, commands: Receiver<Command>, events: Sender<Event>) {
    let report = |state| _ = events.try_send(Event::Shortcut(state));
    // No bus traffic until the first request.
    loop {
        match commands.recv().await {
            Ok(Command::Bind) => break,
            Ok(Command::Release) => {}
            Err(_) => return,
        }
    }
    let Ok(mut signals) = subscribe(&connection).await else {
        report(ShortcutState::Unavailable(Reason::PortalError));
        return;
    };

    let mut session: Option<Session> = None;
    let registered = Registered::default();
    let mut serial = 0;
    let mut pending: Option<Pin<Box<dyn Future<Output = Binding> + Send>>> = None;
    let mut next = Next::Bind;
    loop {
        match next {
            Next::Stop => return,
            Next::Bind if pending.is_none() => {
                close(&connection, session.take()).await;
                serial += 1;
                pending = Some(Box::pin(bind(
                    connection.clone(),
                    Arc::clone(&registered),
                    serial,
                )));
            }
            Next::Bind => {}
            Next::Release => {
                pending = None;
                close(&connection, session.take()).await;
            }
            Next::Bound(binding) => {
                pending = None;
                session = binding.session;
                report(binding.state);
            }
            Next::Signal(signal) => {
                if let Some(reason) = lost(&signal, session.as_ref(), pending.is_some()) {
                    if reason == Reason::PortalLost {
                        session = None;
                    }
                    pending = None;
                    close(&connection, session.take()).await;
                    report(ShortcutState::Unavailable(reason));
                } else if let Some(token) = activation(&signal, session.as_ref()) {
                    _ = events.try_send(Event::Activated { token });
                }
            }
        }

        let command = async {
            match commands.recv().await {
                Ok(Command::Bind) => Next::Bind,
                Ok(Command::Release) => Next::Release,
                Err(_) => Next::Stop,
            }
        };
        let signal = async { signals.next().await.map_or(Next::Stop, Next::Signal) };
        let answer = async {
            match pending.as_mut() {
                Some(pending) => Next::Bound(pending.await),
                None => future::pending().await,
            }
        };
        next = future::or(signal, future::or(answer, command)).await;
    }
}

async fn subscribe(connection: &Connection) -> zbus::Result<Signals> {
    let signal = || MatchRule::builder().msg_type(message::Type::Signal);
    let owner = || {
        signal()
            .sender(BUS)?
            .interface(BUS)?
            .member("NameOwnerChanged")
    };
    let rules = [
        owner()?.arg(0, PORTAL)?.build(),
        owner()?.arg0ns(BACKENDS)?.build(),
        signal().interface(SHORTCUTS)?.member("Activated")?.build(),
        signal().interface(SESSION)?.member("Closed")?.build(),
    ];
    let mut merged: Signals = Box::pin(stream::empty());
    for rule in rules {
        let messages = MessageStream::for_match_rule(rule, connection, None).await?;
        merged = Box::pin(stream::or(merged, messages.filter_map(Result::ok)));
    }
    Ok(merged)
}

fn sent_by(signal: &Message, sender: &str) -> bool {
    signal
        .header()
        .sender()
        .is_some_and(|name| name.as_str() == sender)
}

/// The portal or its backend left without closing the session.
fn lost(signal: &Message, session: Option<&Session>, pending: bool) -> Option<Reason> {
    let header = signal.header();
    let member = header.member()?.as_str();
    if member == "Closed" {
        let session = session?;
        let ours = sent_by(signal, &session.owner) && header.path()? == &*session.path;
        return ours.then_some(Reason::SessionClosed);
    }
    if member != "NameOwnerChanged" || !sent_by(signal, BUS) || (session.is_none() && !pending) {
        return None;
    }
    let body = signal.body();
    let (name, old, _): (&str, &str, &str) = body.deserialize().ok()?;
    if old.is_empty() {
        return None;
    }
    if name == PORTAL {
        return Some(Reason::PortalLost);
    }
    let backend = name.strip_prefix(BACKENDS)?.strip_prefix('.')?;
    SHORTCUT_BACKENDS
        .contains(&backend)
        .then_some(Reason::BackendLost)
}

/// The activation token of a press of our shortcut.
fn activation(signal: &Message, session: Option<&Session>) -> Option<Option<String>> {
    let session = session?;
    if signal.header().member()?.as_str() != "Activated" || !sent_by(signal, &session.owner) {
        return None;
    }
    let body = signal.body();
    let (path, id, _, mut options): (OwnedObjectPath, &str, u64, Results) =
        body.deserialize().ok()?;
    if path != session.path || id != ID {
        return None;
    }
    let token = options.remove("activation_token");
    Some(token.and_then(|token| String::try_from(token).ok()))
}

async fn close(connection: &Connection, session: Option<Session>) {
    if let Some(session) = session {
        // A dead portal answers with an error, which changes nothing.
        _ = connection
            .call_method(
                Some(session.owner.as_str()),
                &session.path,
                Some(SESSION),
                "Close",
                &(),
            )
            .await;
    }
}

async fn bind(connection: Connection, registered: Registered, serial: u32) -> Binding {
    match request_binding(&connection, &registered, serial).await {
        Ok(binding) => binding,
        Err(reason) => Binding {
            session: None,
            state: ShortcutState::Unavailable(reason),
        },
    }
}

async fn request_binding(
    connection: &Connection,
    registered: &Registered,
    serial: u32,
) -> Result<Binding, Reason> {
    let owner = portal_owner(connection).await?;
    // Must be the first portal call of this connection.
    let known = || registered.lock().unwrap_or_else(PoisonError::into_inner);
    if known().as_deref() != Some(&owner) {
        register(connection, &owner).await?;
        *known() = Some(owner.clone());
    }

    let token = format!("{}_create{serial}", IDENTITY.id);
    let session_token = format!("{}_session{serial}", IDENTITY.id);
    let options = HashMap::from([
        ("handle_token", Value::from(token.as_str())),
        ("session_handle_token", Value::from(session_token.as_str())),
    ]);
    let (code, mut results) =
        portal_request(connection, &owner, &token, "CreateSession", &(options,)).await?;
    let path = results
        .remove("session_handle")
        .and_then(|value| String::try_from(value).ok())
        .and_then(|path| OwnedObjectPath::try_from(path).ok())
        .filter(|_| code == 0)
        .ok_or(Reason::PortalError)?;
    let session = Session { path, owner };

    let token = format!("{}_bind{serial}", IDENTITY.id);
    let shortcut = HashMap::from([
        ("description", Value::from(DESCRIPTION)),
        ("preferred_trigger", Value::from(TRIGGER)),
    ]);
    let options = HashMap::from([("handle_token", Value::from(token.as_str()))]);
    let body = (&session.path, vec![(ID, shortcut)], "", options);
    let (code, mut results) =
        portal_request(connection, &session.owner, &token, "BindShortcuts", &body).await?;
    let state = if code != 0 {
        ShortcutState::Denied
    } else {
        results
            .remove("shortcuts")
            .and_then(trigger)
            .map_or(ShortcutState::NotBound, ShortcutState::Bound)
    };
    let session = if matches!(state, ShortcutState::Bound(_)) {
        Some(session)
    } else {
        close(connection, Some(session)).await;
        None
    };
    Ok(Binding { session, state })
}

/// An empty description means that no key is bound.
fn trigger(shortcuts: OwnedValue) -> Option<String> {
    let shortcuts = Vec::<(String, Results)>::try_from(shortcuts).ok()?;
    let (_, mut properties) = shortcuts.into_iter().find(|(id, _)| id == ID)?;
    let text = String::try_from(properties.remove("trigger_description")?).ok()?;
    (!text.is_empty()).then_some(text)
}

async fn portal_owner(connection: &Connection) -> Result<String, Reason> {
    let bus = DBusProxy::new(connection)
        .await
        .map_err(|_| Reason::NoPortal)?;
    let name = PORTAL.try_into().map_err(|_| Reason::NoPortal)?;
    // Fails when nothing can start it. The owner lookup decides.
    _ = bus.start_service_by_name(name, 0).await;
    let name = PORTAL.try_into().map_err(|_| Reason::NoPortal)?;
    let owner = bus
        .get_name_owner(name)
        .await
        .map_err(|_| Reason::NoPortal)?;
    Ok(owner.to_string())
}

fn error_name(error: &zbus::Error) -> &str {
    match error {
        zbus::Error::MethodError(name, ..) => name.as_str(),
        _ => "",
    }
}

fn is_missing(error: &zbus::Error) -> bool {
    matches!(
        error_name(error),
        "org.freedesktop.DBus.Error.UnknownMethod"
            | "org.freedesktop.DBus.Error.UnknownInterface"
            | "org.freedesktop.DBus.Error.UnknownObject"
    )
}

async fn register(connection: &Connection, owner: &str) -> Result<(), Reason> {
    let options = HashMap::<&str, Value>::new();
    let registered = connection
        .call_method(
            Some(owner),
            PATH,
            Some(REGISTRY),
            "Register",
            &(IDENTITY.id, options),
        )
        .await;
    match registered {
        Ok(_) => Ok(()),
        // Older portals have no registry. CreateSession then decides.
        Err(error) if is_missing(&error) => Ok(()),
        Err(_) => Err(Reason::NotRegistered),
    }
}

/// Calls a portal method and waits for its `Response`.
async fn portal_request<B>(
    connection: &Connection,
    owner: &str,
    token: &str,
    method: &str,
    body: &B,
) -> Result<(u32, Results), Reason>
where
    B: Serialize + DynamicType + Sync,
{
    let failed = |_| Reason::PortalError;
    let sender = connection
        .unique_name()
        .ok_or(Reason::PortalError)?
        .trim_start_matches(':')
        .replace('.', "_");
    let rule = MatchRule::builder()
        .msg_type(message::Type::Signal)
        .interface(REQUEST)
        .map_err(failed)?
        .member("Response")
        .map_err(failed)?
        .path(format!("{PATH}/request/{sender}/{token}"))
        .map_err(failed)?
        .build();
    // Listening before the call, so a fast answer is not lost.
    let mut responses = MessageStream::for_match_rule(rule, connection, None)
        .await
        .map_err(failed)?;
    connection
        .call_method(Some(owner), PATH, Some(SHORTCUTS), method, body)
        .await
        .map_err(|error| match error_name(&error) {
            "org.freedesktop.portal.Error.NotAllowed" => Reason::NotRegistered,
            _ if is_missing(&error) => Reason::Unsupported,
            _ => Reason::PortalError,
        })?;
    while let Some(response) = responses.next().await {
        let response = response.map_err(failed)?;
        if sent_by(&response, owner) {
            return response.body().deserialize().map_err(failed);
        }
    }
    Err(Reason::PortalError)
}
