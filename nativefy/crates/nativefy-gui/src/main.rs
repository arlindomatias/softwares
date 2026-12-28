mod editor;

use iced::window;
use nativefy_core::IDENTITY;
use nativefy_settings::Dirs;

use editor::Editor;

fn main() -> iced::Result {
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
