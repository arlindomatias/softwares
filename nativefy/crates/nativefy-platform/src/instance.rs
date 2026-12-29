//! One instance per user. The session bus admits its own user only, and each
//! request is checked for that again.

use std::ffi::OsString;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::PathBuf;

use async_channel::Sender;
use zbus::connection::Connection;
use zbus::fdo::{self, DBusProxy, RequestNameFlags, RequestNameReply};
use zbus::message::Header;

use crate::{Event, Launch, Reason};

// A bus name needs a dot, which the app ID does not have.
pub(crate) const NAME: &str = "nativefy.Instance";
const PATH: &str = "/nativefy/Instance";
const INTERFACE: &str = "nativefy.Instance1";

const MAX_PATH: usize = 4096;
const MAX_TOKEN: usize = 512;

struct Instance {
    events: Sender<Event>,
}

#[zbus::interface(name = "nativefy.Instance1")]
impl Instance {
    async fn activate(
        &self,
        token: &str,
        #[zbus(header)] header: Header<'_>,
        #[zbus(connection)] connection: &Connection,
    ) -> fdo::Result<()> {
        same_user(connection, &header).await?;
        self.deliver(Event::ShowRequested {
            token: valid_token(token),
        })
    }

    /// The path travels as bytes, so any file name survives.
    async fn open(
        &self,
        path: Vec<u8>,
        token: &str,
        #[zbus(header)] header: Header<'_>,
        #[zbus(connection)] connection: &Connection,
    ) -> fdo::Result<()> {
        same_user(connection, &header).await?;
        let path = valid_path(path).ok_or_else(|| fdo::Error::InvalidArgs("path".into()))?;
        self.deliver(Event::OpenRequested {
            path,
            token: valid_token(token),
        })
    }
}

impl Instance {
    fn deliver(&self, event: Event) -> fdo::Result<()> {
        self.events
            .try_send(event)
            .map_err(|_| fdo::Error::LimitsExceeded("busy".into()))
    }
}

async fn same_user(connection: &Connection, header: &Header<'_>) -> fdo::Result<()> {
    let refused = || fdo::Error::AccessDenied("user".into());
    let sender = header.sender().ok_or_else(refused)?.to_owned();
    let user = DBusProxy::new(connection)
        .await?
        .get_connection_unix_user(sender.into())
        .await?;
    if user == rustix::process::geteuid().as_raw() {
        Ok(())
    } else {
        Err(refused())
    }
}

fn valid_path(bytes: Vec<u8>) -> Option<PathBuf> {
    let valid = bytes.len() <= MAX_PATH && bytes.first() == Some(&b'/') && !bytes.contains(&0);
    valid.then(|| OsString::from_vec(bytes).into())
}

fn valid_token(token: &str) -> Option<String> {
    let valid =
        !token.is_empty() && token.len() <= MAX_TOKEN && !token.chars().any(char::is_control);
    valid.then(|| token.to_owned())
}

/// `true` when this process is now the instance, `false` when another one took
/// the request.
pub(crate) async fn claim(
    connection: &Connection,
    events: &Sender<Event>,
    launch: &Launch,
) -> Result<bool, Reason> {
    let failed = |_| Reason::ForwardFailed;
    // Served before the name exists, so no early request is lost.
    let instance = Instance {
        events: events.clone(),
    };
    connection
        .object_server()
        .at(PATH, instance)
        .await
        .map_err(failed)?;
    let path = launch
        .open
        .as_ref()
        .filter(|path| !path.as_os_str().is_empty())
        .and_then(|path| std::path::absolute(path).ok())
        .map(|path| path.as_os_str().as_bytes().to_vec())
        .filter(|bytes| bytes.len() <= MAX_PATH);
    let token = launch.activation_token.as_deref().unwrap_or("");
    let token = valid_token(token).unwrap_or_default();

    // The owner may exit between the two steps, so try again.
    for _ in 0..3 {
        match connection
            .request_name_with_flags(NAME, RequestNameFlags::DoNotQueue.into())
            .await
        {
            Ok(RequestNameReply::PrimaryOwner | RequestNameReply::AlreadyOwner) => return Ok(true),
            Ok(_) | Err(zbus::Error::NameTaken) => {}
            Err(error) => return Err(failed(error)),
        }
        let destination = Some(NAME);
        let interface = Some(INTERFACE);
        let sent = match &path {
            Some(path) => {
                connection
                    .call_method(destination, PATH, interface, "Open", &(path, &token))
                    .await
            }
            None => {
                connection
                    .call_method(destination, PATH, interface, "Activate", &(&token,))
                    .await
            }
        };
        match sent {
            Ok(_) => return Ok(false),
            Err(zbus::Error::MethodError(name, ..))
                if matches!(
                    name.as_str(),
                    "org.freedesktop.DBus.Error.ServiceUnknown"
                        | "org.freedesktop.DBus.Error.NameHasNoOwner"
                        | "org.freedesktop.DBus.Error.NoReply"
                ) => {}
            Err(error) => return Err(failed(error)),
        }
    }
    Err(Reason::ForwardFailed)
}

#[cfg(test)]
mod tests {
    use super::{MAX_PATH, MAX_TOKEN, valid_path, valid_token};

    #[test]
    fn a_path_is_absolute_bounded_and_without_nul() {
        for bad in [&b""[..], b"notes.txt", b"./a", b"/a\0b"] {
            assert_eq!(valid_path(bad.to_vec()), None, "{bad:?}");
        }
        assert!(valid_path(b"/tmp/a b \xff.txt".to_vec()).is_some());
        let mut longest = vec![b'a'; MAX_PATH];
        longest[0] = b'/';
        assert!(valid_path(longest.clone()).is_some());
        longest.push(b'a');
        assert_eq!(valid_path(longest), None);
    }

    #[test]
    fn a_token_is_short_printable_text() {
        assert_eq!(valid_token("kwin-12"), Some("kwin-12".into()));
        assert_eq!(valid_token(""), None);
        assert_eq!(valid_token("a\nb"), None);
        assert_eq!(valid_token(&"a".repeat(MAX_TOKEN + 1)), None);
    }
}
