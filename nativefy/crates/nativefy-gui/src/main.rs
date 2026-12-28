use iced::widget::{container, text_editor};
use iced::{Element, Fill, window};
use nativefy_core::IDENTITY;

fn main() -> iced::Result {
    // No theme is set, so Iced follows the system light or dark preference.
    iced::application(Editor::default, Editor::update, Editor::view)
        .title(IDENTITY.name)
        .window(window_settings())
        .run()
}

fn window_settings() -> window::Settings {
    let mut settings = window::Settings::default();
    #[cfg(target_os = "linux")]
    {
        settings.platform_specific.application_id = IDENTITY.id.to_owned();
    }
    settings
}

#[derive(Default)]
struct Editor {
    content: text_editor::Content,
}

#[derive(Debug, Clone)]
enum Message {
    Edit(text_editor::Action),
}

impl Editor {
    fn update(&mut self, message: Message) {
        match message {
            Message::Edit(action) => self.content.perform(action),
        }
    }

    fn view(&self) -> Element<'_, Message> {
        let editor = text_editor(&self.content)
            .on_action(Message::Edit)
            .height(Fill);

        container(editor).padding(12).into()
    }
}
