//! Single instance, global shortcut and tray icon on the session bus. Linux only.
//! See docs/PLATFORM_INTEGRATION.md.
#![cfg(target_os = "linux")]

mod access;
mod instance;
mod kwin;
mod logout;
mod portal;
mod tray;
mod wayland;

use std::fmt;
use std::path::PathBuf;
use std::time::Duration;

pub use access::{AccessError, Field, Origin, Selected};
use async_channel::{Receiver, Sender};
pub use wayland::activate;
use zbus::connection::{Builder, Connection};

/// Events not yet read. A caller that falls behind loses the newest.
const QUEUE: usize = 64;

/// Every call to the bus or the portal gives up after this long. The wait for
/// the consent dialog is not a call and has no limit.
const CALL_TIMEOUT: Duration = Duration::from_secs(10);

/// What this process was started with.
#[derive(Clone, Debug, Default)]
pub struct Launch {
    /// A file to open. A relative path is resolved against this process.
    pub open: Option<PathBuf>,
    /// The desktop's permission to raise a window. Usually
    /// `XDG_ACTIVATION_TOKEN`.
    pub activation_token: Option<String>,
    /// `None` uses the session bus of this process.
    pub bus_address: Option<String>,
}

pub enum Start {
    /// Run the application. Keep the `Platform` alive while it runs.
    Run(Platform, Events),
    /// Another instance took the request. Exit now.
    Forwarded,
}

/// A stream of what the desktop asks for. Works with `iced::Task::stream`.
pub type Events = Receiver<Event>;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Event {
    /// The global shortcut was pressed.
    Activated {
        token: Option<String>,
    },
    /// A second launch without a file asks for the window.
    ShowRequested {
        token: Option<String>,
    },
    /// A second launch asks to open a file. The path is absolute and
    /// unchecked beyond that. Treat it as untrusted.
    OpenRequested {
        path: PathBuf,
        token: Option<String>,
    },
    Shortcut(ShortcutState),
    /// Whether a panel shows the tray icon now.
    TrayShown(bool),
    Tray(TrayAction),
}

/// What the user chose in the tray.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TrayAction {
    Open,
    AnalyzeClipboard,
    OpenFile,
    British(bool),
    /// Pause the shortcut, or resume it.
    PauseShortcut,
    Settings,
    About,
    Quit,
}

/// What the tray says.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct TrayState {
    pub british: bool,
    pub shortcut_on: bool,
    pub shortcut_paused: bool,
    pub unsaved: bool,
}

/// The icon as long as it is shown. Dropping it removes it.
pub struct Tray(Sender<TrayState>);

impl Tray {
    pub fn update(&self, state: TrayState) {
        _ = self.0.try_send(state);
    }
}

/// An objection to a logout. Dropping it withdraws it.
pub struct Hold {
    _open: Sender<()>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ShortcutState {
    /// The desktop's own words for the trigger. Display only. A bound shortcut
    /// can still be shadowed by another application.
    Bound(String),
    NotBound,
    Denied,
    Unavailable(Reason),
}

/// Fixed codes. No path or bus error body enters them.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Reason {
    NoSessionBus,
    /// The bus address is not a unix socket.
    RemoteBus,
    /// The running instance did not take the request.
    ForwardFailed,
    NoPortal,
    /// The portal refused the app ID, usually for a missing desktop file.
    NotRegistered,
    /// No backend offers global shortcuts.
    Unsupported,
    PortalError,
    PortalLost,
    BackendLost,
    SessionClosed,
}

impl Reason {
    pub fn code(self) -> &'static str {
        match self {
            Self::NoSessionBus => "no-session-bus",
            Self::RemoteBus => "remote-bus",
            Self::ForwardFailed => "forward-failed",
            Self::NoPortal => "no-portal",
            Self::NotRegistered => "not-registered",
            Self::Unsupported => "unsupported",
            Self::PortalError => "portal-error",
            Self::PortalLost => "portal-lost",
            Self::BackendLost => "backend-lost",
            Self::SessionClosed => "session-closed",
        }
    }
}

impl fmt::Display for Reason {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.code())
    }
}

#[derive(Clone, Copy)]
enum Command {
    Bind,
    Release,
}

#[derive(Clone)]
pub struct Platform {
    // Owns the instance name until the last clone is dropped.
    connection: Option<Connection>,
    commands: Option<Sender<Command>>,
    events: Sender<Event>,
    alone: Option<Reason>,
    bus_address: Option<String>,
}

impl Platform {
    /// Puts an icon in the tray. `Event::TrayShown` says whether a panel shows
    /// it, now and after each change. `icon` is a square of RGBA pixels.
    pub fn show_tray(&self, icon: (u32, &'static [u8]), state: TrayState) -> Tray {
        Tray(tray::spawn(
            self.bus_address.clone(),
            icon,
            state,
            self.events.clone(),
        ))
    }

    /// Why other launches will not be forwarded to this process.
    pub fn single_instance_failure(&self) -> Option<Reason> {
        self.alone
    }

    /// Asks the desktop for Ctrl+Alt+A. It may show a consent dialog, so call
    /// it only after a user decision. The answer arrives as
    /// `Event::Shortcut`. A call made while one is pending is ignored.
    pub fn bind_shortcut(&self) {
        match &self.commands {
            Some(commands) => _ = commands.try_send(Command::Bind),
            None => {
                let reason = self.alone.unwrap_or(Reason::NoSessionBus);
                let state = ShortcutState::Unavailable(reason);
                _ = self.events.try_send(Event::Shortcut(state));
            }
        }
    }

    /// Brings this application's window forward on Plasma. `titles` are the
    /// titles it may have right now. Does not wait.
    pub fn raise(&self, titles: Vec<String>) {
        if let Some(connection) = self.connection.clone() {
            std::thread::spawn(move || {
                _ = zbus::block_on(kwin::raise(&connection, &titles));
            });
        }
    }

    /// Asks GNOME to warn before a logout or shutdown ends this program. The
    /// user can still go on. Other desktops lack the service. Does not wait.
    pub fn hold_logout(&self, reason: &'static str) -> Hold {
        let (sender, dropped) = async_channel::bounded(1);
        if let Some(connection) = self.connection.clone() {
            std::thread::spawn(move || {
                _ = zbus::block_on(logout::hold(&connection, reason, &dropped));
            });
        }
        Hold { _open: sender }
    }

    /// Finds the program and field that have the focus now, in less than a
    /// second. Call it before raising the own window. It reads no text.
    pub fn locate(&self) -> impl Future<Output = Origin> + Send + 'static {
        access::locate(self.connection.clone())
    }

    /// Gives the shortcut back. Later presses are not reported. An open
    /// consent dialog stays, but its answer is ignored.
    pub fn release_shortcut(&self) {
        if let Some(commands) = &self.commands {
            _ = commands.try_send(Command::Release);
        }
    }
}

/// Forwards to a running instance or becomes it. Blocks for a few bus round
/// trips, so call it before the window opens. It never fails: without a usable
/// bus the application runs alone.
pub fn start(launch: Launch) -> Start {
    let (events, received) = async_channel::bounded(QUEUE);
    let bus_address = launch.bus_address.clone();
    let alone = |reason, connection: Option<Connection>, events: Sender<Event>| Platform {
        commands: connection.clone().map(|c| portal::spawn(c, events.clone())),
        connection,
        events,
        alone: Some(reason),
        bus_address: bus_address.clone(),
    };
    let platform = zbus::block_on(async {
        let connection = match connect(launch.bus_address.as_deref()).await {
            Ok(connection) => connection,
            Err(reason) => return Some(alone(reason, None, events)),
        };
        match instance::claim(&connection, &events, &launch).await {
            Ok(true) => Some(Platform {
                commands: Some(portal::spawn(connection.clone(), events.clone())),
                connection: Some(connection),
                events,
                alone: None,
                bus_address: bus_address.clone(),
            }),
            Ok(false) => None,
            Err(reason) => Some(alone(reason, Some(connection), events)),
        }
    });
    match platform {
        Some(platform) => Start::Run(platform, received),
        None => Start::Forwarded,
    }
}

async fn connect(address: Option<&str>) -> Result<Connection, Reason> {
    let address = match address {
        Some(address) => address.parse(),
        None => zbus::Address::session(),
    }
    .map_err(|_| Reason::NoSessionBus)?;
    // A TCP or command transport could leave this machine. See docs/SECURITY.md.
    if !matches!(address.transport(), zbus::address::Transport::Unix(_)) {
        return Err(Reason::RemoteBus);
    }
    Builder::address(address)
        .map_err(|_| Reason::NoSessionBus)?
        .method_timeout(CALL_TIMEOUT)
        .build()
        .await
        .map_err(|_| Reason::NoSessionBus)
}
