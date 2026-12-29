//! Manual check against a desktop. Only run inside the isolated harness.
//! Usage: desktop [--bind] [FILE]. A `bind` line on stdin binds again.

use nativefy_platform::{Launch, Start, start};

fn main() {
    let mut args: Vec<_> = std::env::args_os().skip(1).collect();
    let bind = args.first().is_some_and(|arg| arg == "--bind");
    if bind {
        args.remove(0);
    }
    let launch = Launch {
        open: args.pop().map(Into::into),
        activation_token: std::env::var("XDG_ACTIVATION_TOKEN").ok(),
        bus_address: None,
    };
    let Start::Run(platform, events) = start(launch) else {
        println!("forwarded");
        return;
    };
    println!(
        "running, instance: {:?}",
        platform.single_instance_failure()
    );
    if bind {
        platform.bind_shortcut();
    }
    std::thread::spawn(move || {
        for line in std::io::stdin().lines().map_while(Result::ok) {
            if line == "bind" {
                platform.bind_shortcut();
            }
        }
        // The platform lives as long as the process.
        std::thread::park();
    });
    while let Ok(event) = events.recv_blocking() {
        println!("{event:?}");
    }
}
