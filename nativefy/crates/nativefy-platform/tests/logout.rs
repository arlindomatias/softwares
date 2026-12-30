//! The objection to a logout against a mock session manager on a private bus.
#![cfg(target_os = "linux")]

#[path = "common/bus.rs"]
mod bus;

use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use bus::Bus;
use zbus::{block_on, interface};

type Calls = Arc<Mutex<Vec<String>>>;

struct Manager(Calls);

#[interface(name = "org.gnome.SessionManager")]
impl Manager {
    fn inhibit(&self, app: &str, window: u32, reason: &str, flags: u32) -> u32 {
        let mut calls = self.0.lock().unwrap();
        calls.push(format!("hold {app} {window} {reason} {flags}"));
        7
    }

    fn uninhibit(&self, cookie: u32) {
        self.0.lock().unwrap().push(format!("release {cookie}"));
    }
}

fn wait_for(calls: &Calls, count: usize) -> Vec<String> {
    let start = Instant::now();
    while calls.lock().unwrap().len() < count {
        assert!(start.elapsed() < Duration::from_secs(10), "no call");
        std::thread::sleep(Duration::from_millis(5));
    }
    calls.lock().unwrap().clone()
}

#[test]
fn a_hold_lasts_until_it_is_dropped() {
    let bus = Bus::new();
    let calls = Calls::default();
    let server = bus.connect();
    let manager = Manager(Arc::clone(&calls));
    block_on(
        server
            .object_server()
            .at("/org/gnome/SessionManager", manager),
    )
    .unwrap();
    block_on(server.request_name("org.gnome.SessionManager")).unwrap();
    let (platform, _events) = bus.run();

    let hold = platform.hold_logout("There is unsaved text.");
    let held = "hold nativefy 0 There is unsaved text. 1";
    assert_eq!(wait_for(&calls, 1), [held]);
    std::thread::sleep(Duration::from_millis(200));
    assert_eq!(calls.lock().unwrap().len(), 1, "still held");
    drop(hold);
    assert_eq!(wait_for(&calls, 2), [held, "release 7"]);

    // Dropped at once, it is still released.
    drop(platform.hold_logout("There is unsaved text."));
    assert_eq!(wait_for(&calls, 4)[2..], [held, "release 7"]);
}

#[test]
fn a_desktop_without_the_service_changes_nothing() {
    let bus = Bus::new();
    let (platform, _events) = bus.run();
    drop(platform.hold_logout("There is unsaved text."));
}
