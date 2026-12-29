mod editor;
mod panic;

use std::io::{self, Write};
use std::process::ExitCode;

use iced::window;
use nativefy_core::IDENTITY;
use nativefy_settings::Dirs;

use editor::Editor;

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
    iced::application(
        || {
            let (mut editor, task) = Editor::boot(Dirs::from_env());
            let reports = editor.start_analysis();
            (editor, iced::Task::batch([task, reports]))
        },
        Editor::update,
        Editor::view,
    )
    .title(Editor::title)
    // `None` follows the system light or dark preference.
    .theme(Editor::theme)
    .subscription(Editor::subscription)
    .window(window_settings())
    .run()
}

fn window_settings() -> window::Settings {
    let mut settings = window::Settings {
        // Unsaved work is checked first.
        exit_on_close_request: false,
        ..window::Settings::default()
    };
    #[cfg(target_os = "linux")]
    {
        settings.platform_specific.application_id = IDENTITY.id.to_owned();
    }
    settings
}
