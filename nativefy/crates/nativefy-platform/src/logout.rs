//! Objects to a logout through the session manager of GNOME. It lists the
//! objection in its logout dialog and drops it when this process ends.

use async_channel::Receiver;
use nativefy_core::IDENTITY;
use zbus::connection::Connection;
use zbus::proxy::{Builder, CacheProperties, MethodFlags};

const NAME: &str = "org.gnome.SessionManager";
const PATH: &str = "/org/gnome/SessionManager";
/// Also covers a restart and a shutdown.
const LOGOUT: u32 = 1;

/// Returns once `dropped` has no sender left.
pub(crate) async fn hold(
    connection: &Connection,
    reason: &str,
    dropped: &Receiver<()>,
) -> zbus::Result<()> {
    let manager: zbus::Proxy = Builder::new(connection)
        .destination(NAME)?
        .path(PATH)?
        .interface(NAME)?
        .cache_properties(CacheProperties::No)
        .build()
        .await?;
    // Never starts the service on another desktop.
    let cookie: Option<u32> = manager
        .call_with_flags(
            "Inhibit",
            MethodFlags::NoAutoStart.into(),
            &(IDENTITY.id, 0_u32, reason, LOGOUT),
        )
        .await?;
    _ = dropped.recv().await;
    if let Some(cookie) = cookie {
        manager.call_method("Uninhibit", &(cookie,)).await?;
    }
    Ok(())
}
