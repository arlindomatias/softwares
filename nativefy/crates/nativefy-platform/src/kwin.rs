//! Raises the window on Plasma. KWin refuses that to a client without an
//! activation token, and its shortcut portal sends none. KWin offers KRunner
//! an interface that activates a window by its title.

use std::collections::HashMap;

use zbus::connection::Connection;
use zbus::zvariant::OwnedValue;

const NAME: &str = "org.kde.KWin";
const PATH: &str = "/WindowsRunner";
const RUNNER: &str = "org.kde.krunner1";

/// Identifier, title, icon, kind, relevance and properties.
type Found = (
    String,
    String,
    String,
    i32,
    f64,
    HashMap<String, OwnedValue>,
);

/// Other desktops lack the service, which changes nothing.
pub(crate) async fn raise(connection: &Connection, titles: &[String]) -> zbus::Result<()> {
    for title in titles {
        let reply = connection
            .call_method(Some(NAME), PATH, Some(RUNNER), "Match", &(title,))
            .await?;
        let found: Vec<Found> = reply.body().deserialize()?;
        // KWin also returns similar titles. Those are other windows.
        if let Some((id, ..)) = found.iter().find(|window| window.1 == *title) {
            connection
                .call_method(Some(NAME), PATH, Some(RUNNER), "Run", &(id, ""))
                .await?;
            return Ok(());
        }
    }
    Ok(())
}
