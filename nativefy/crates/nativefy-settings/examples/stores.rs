//! Drives both stores for fault tests. It touches only the folder given.
//!
//! stores add DIR PREFIX   adds terms and prints each one once it is stored
//! stores set DIR          switches the settings until it is killed
//! stores check DIR        opens both stores, prints them and tries to change them

use std::io::Write;
use std::path::Path;

use nativefy_settings::{Dialect, PreferencesStore, TermStore, Theme};

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let dir = Path::new(&args[1]);
    let mut out = std::io::stdout();
    match args[0].as_str() {
        "add" => {
            for number in 0.. {
                let term = format!("{}{number}", args[2]);
                match TermStore::open(dir).add(&term) {
                    Ok(_) => writeln!(out, "{term}").unwrap(),
                    Err(error) => {
                        println!("error {error:?}");
                        return;
                    }
                }
            }
        }
        "set" => loop {
            let mut store = PreferencesStore::open(dir);
            let mut new = store.preferences().clone();
            (new.theme, new.dialect) = match new.theme {
                Theme::Light => (Theme::Dark, Dialect::EnUs),
                _ => (Theme::Light, Dialect::EnGb),
            };
            store.save(new).unwrap();
        },
        "check" => {
            let mut store = PreferencesStore::open(dir);
            println!("prefs {:?} {:?}", store.problem(), store.preferences());
            let same = store.preferences().clone();
            println!("save {:?}", store.save(same));
            let mut terms = TermStore::open(dir);
            println!("terms {:?} {:?}", terms.problem(), terms.list());
            println!("add {:?}", terms.add("added"));
        }
        other => panic!("mode {other}"),
    }
}
