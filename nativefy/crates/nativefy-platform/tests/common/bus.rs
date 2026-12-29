//! A private dbus-daemon. The real session bus is never used.
#![allow(dead_code)]

use std::io::{BufRead, BufReader};
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

use nativefy_platform::{Event, Events, Launch, Platform, Start, start};
use zbus::block_on;
use zbus::connection::{Builder, Connection};
use zbus::fdo::DBusProxy;

pub struct Bus {
    pub daemon: Child,
    pub address: String,
    _folder: tempfile::TempDir,
}

impl Bus {
    pub fn new() -> Self {
        let folder = tempfile::tempdir().unwrap();
        // No service directories, so no real portal can be started.
        let config = folder.path().join("bus.conf");
        let text = format!(
            "<busconfig><type>session</type><listen>unix:dir={}</listen>\
             <auth>EXTERNAL</auth><policy context=\"default\">\
             <allow send_destination=\"*\" eavesdrop=\"true\"/>\
             <allow eavesdrop=\"true\"/><allow own=\"*\"/></policy></busconfig>",
            folder.path().display()
        );
        std::fs::write(&config, text).unwrap();
        let mut daemon = Command::new("dbus-daemon")
            .arg(format!("--config-file={}", config.display()))
            .args(["--nofork", "--print-address"])
            .stdout(Stdio::piped())
            .spawn()
            .expect("these tests need dbus-daemon on PATH");
        let mut address = String::new();
        BufReader::new(daemon.stdout.take().unwrap())
            .read_line(&mut address)
            .unwrap();
        assert!(address.starts_with("unix:"), "dbus-daemon did not start");
        Self {
            daemon,
            address: address.trim().to_owned(),
            _folder: folder,
        }
    }

    pub fn connect(&self) -> Connection {
        block_on(Builder::address(self.address.as_str()).unwrap().build()).unwrap()
    }

    pub fn launch(&self, open: Option<&Path>, token: Option<&str>) -> Start {
        start(Launch {
            open: open.map(Path::to_owned),
            activation_token: token.map(str::to_owned),
            bus_address: Some(self.address.clone()),
        })
    }

    pub fn run(&self) -> (Platform, Events) {
        let Start::Run(platform, events) = self.launch(None, None) else {
            panic!("forwarded");
        };
        assert_eq!(platform.single_instance_failure(), None);
        (platform, events)
    }
}

impl Drop for Bus {
    fn drop(&mut self) {
        _ = self.daemon.kill();
        _ = self.daemon.wait();
    }
}

/// The next event, or a failure after `wait`.
pub fn next(events: &Events, wait: Duration) -> Event {
    let start = Instant::now();
    while start.elapsed() < wait {
        if let Ok(event) = events.try_recv() {
            return event;
        }
        std::thread::sleep(Duration::from_millis(5));
    }
    panic!("no event");
}

/// Waits until a connection has left the bus.
pub fn gone(connection: &Connection, name: &str) {
    let start = Instant::now();
    let bus = block_on(DBusProxy::new(connection)).unwrap();
    while block_on(bus.name_has_owner(name.try_into().unwrap())).unwrap() {
        assert!(start.elapsed() < Duration::from_secs(10), "still there");
        std::thread::sleep(Duration::from_millis(20));
    }
}
