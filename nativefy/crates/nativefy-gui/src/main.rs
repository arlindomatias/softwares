mod editor;
mod logo;
mod panic;

use std::io::{self, Write};
use std::path::PathBuf;
use std::process::ExitCode;

use iced::window;
use nativefy_core::IDENTITY;
use nativefy_platform::{Launch, Start};
use nativefy_settings::Dirs;

use editor::{Editor, Message};

fn main() -> ExitCode {
    // First, so that no panic can print text.
    panic::install();
    let Err(error) = run() else {
        return ExitCode::SUCCESS;
    };
    // The error bodies come from the system and are not printed.
    let part = match error {
        iced::Error::ExecutorCreationFailed(_) => "executor",
        iced::Error::WindowCreationFailed(_) => "window",
        iced::Error::GraphicsCreationFailed(_) => "graphics",
    };
    let _ = writeln!(io::stderr(), "nativefy: could not start the {part}");
    ExitCode::FAILURE
}

fn run() -> iced::Result {
    let open = std::env::args_os()
        .nth(1)
        .filter(|path| !path.is_empty())
        .map(PathBuf::from);
    let launch = Launch {
        open: open.clone(),
        activation_token: std::env::var("XDG_ACTIVATION_TOKEN").ok(),
        bus_address: None,
    };
    let Start::Run(platform, events) = nativefy_platform::start(launch) else {
        // The running window took the request.
        return Ok(());
    };
    iced::application(
        move || {
            let (mut editor, task) = Editor::launch(Dirs::from_env(), open.clone());
            let reports = editor.start_analysis();
            editor.connect(platform.clone());
            let desktop = iced::Task::stream(events.clone()).map(Message::Desktop);
            (editor, iced::Task::batch([task, reports, desktop]))
        },
        Editor::update,
        Editor::view,
    )
    .title(Editor::title)
    // `None` follows the system light or dark preference.
    .theme(Editor::theme)
    .scale_factor(Editor::scale)
    .subscription(Editor::subscription)
    .window(window_settings())
    .run()
}

fn window_settings() -> window::Settings {
    let mut settings = window::Settings {
        // Unsaved work is checked first.
        exit_on_close_request: false,
        // X11 uses this. Wayland takes the icon from the desktop file.
        icon: logo::icon(),
        ..window::Settings::default()
    };
    #[cfg(target_os = "linux")]
    {
        settings.platform_specific.application_id = IDENTITY.id.to_owned();
    }
    settings
}
