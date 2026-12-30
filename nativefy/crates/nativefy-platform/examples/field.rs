//! Finds the focused field, waits, then replaces its selection. For the
//! isolated sessions of probes/desktop only: it prints text.
//!
//! field NEW [WAIT_MS]

#[cfg(target_os = "linux")]
fn main() {
    use nativefy_platform::{Launch, Start, start};
    use std::time::{Duration, Instant};

    let bus = std::env::var("DBUS_SESSION_BUS_ADDRESS").unwrap_or_default();
    assert!(!bus.contains("/run/user/"), "live bus");
    let mut arguments = std::env::args().skip(1);
    let new = arguments.next().expect("the new text");
    let wait = arguments.next().map_or(0, |ms| ms.parse().unwrap());
    let Start::Run(platform, _events) = start(Launch::default()) else {
        panic!("another one runs");
    };
    let begin = Instant::now();
    let origin = zbus::block_on(platform.locate());
    println!(
        "  located in {} ms: app={:?} protected={} field={}",
        begin.elapsed().as_millis(),
        origin.app,
        origin.protected,
        origin.field.is_some()
    );
    let Some(field) = origin.field else { return };
    let selected = zbus::block_on(field.clone().read());
    println!("  read: {:?}", selected.as_ref().map(|s| &s.text));
    let Ok(selected) = selected else { return };
    std::thread::sleep(Duration::from_millis(wait));
    println!(
        "  replace: {:?}",
        zbus::block_on(field.replace(selected, new))
    );
}

#[cfg(not(target_os = "linux"))]
fn main() {}
