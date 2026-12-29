//! The default panic hook prints the message. A message from any crate may
//! quote the manuscript. Only the place is printed.

use std::io::{self, Write};

pub fn install() {
    std::panic::set_hook(Box::new(|info| {
        // Dependencies are built from absolute paths. Only the file name stays.
        let at = info.location().map_or_else(String::new, |place| {
            let file = place.file().rsplit(['/', '\\']).next().unwrap_or_default();
            format!(" at {file}:{}", place.line())
        });
        // A closed stderr must not cause a second panic.
        let _ = writeln!(io::stderr(), "nativefy: panic{at}");
    }));
}
