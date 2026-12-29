//! A window that keeps its widget state between events, as the runtime does.

use iced::advanced::renderer::Headless;
use iced::advanced::widget::Operation as _;
use iced::advanced::{clipboard, mouse, renderer, widget};
use iced::futures::executor::block_on;
use iced::{Event, Point, Rectangle, Size};
use iced_test::Selector as _;
use iced_test::runtime::UserInterface;
use iced_test::runtime::user_interface::Cache;

use crate::editor::{Editor, Message};

pub struct Screen {
    renderer: iced::Renderer,
    cache: Cache,
    pub size: Size,
}

impl Screen {
    pub fn new(width: f32, height: f32) -> Self {
        let renderer = block_on(<iced::Renderer as Headless>::new(
            iced::Font::with_name("Fira Sans"),
            16.into(),
            None,
        ))
        .expect("a headless renderer");
        Self {
            renderer,
            cache: Cache::default(),
            size: Size::new(width, height),
        }
    }

    /// The area and color of the first quad of the last frame.
    pub fn backdrop(&mut self) -> (Rectangle, iced::Background) {
        let (quad, color) = &self.renderer.layers()[0].quads[0];
        (quad.bounds, *color)
    }

    /// Where the widget with this id is.
    pub fn bounds(&mut self, editor: &Editor, id: &'static str) -> Rectangle {
        let cache = std::mem::take(&mut self.cache);
        let mut ui = UserInterface::build(editor.view(), self.size, cache, &mut self.renderer);
        let mut find = iced_test::selector::id(id).find();
        ui.operate(&self.renderer, &mut widget::operation::black_box(&mut find));
        self.cache = ui.into_cache();
        let widget::operation::Outcome::Some(Some(target)) = find.finish() else {
            panic!("no widget {id}");
        };
        iced_test::selector::Bounded::bounds(&target)
    }

    /// One frame. Events go to the widgets and the operations run on them.
    pub fn frame(
        &mut self,
        editor: &Editor,
        at: Option<Point>,
        events: &[Event],
        operations: &mut Vec<Box<dyn widget::Operation>>,
    ) -> Vec<Message> {
        let cache = std::mem::take(&mut self.cache);
        let mut ui = UserInterface::build(editor.view(), self.size, cache, &mut self.renderer);
        for mut operation in operations.drain(..) {
            ui.operate(&self.renderer, operation.as_mut());
        }
        let cursor = at.map_or(mouse::Cursor::Unavailable, mouse::Cursor::Available);
        let mut messages = Vec::new();
        let (_, statuses) = ui.update(
            events,
            cursor,
            &mut self.renderer,
            &mut clipboard::Null,
            &mut messages,
        );
        // Keys nothing took reach the window, as in the subscription.
        for (event, status) in events.iter().zip(statuses) {
            if let Event::Keyboard(iced::keyboard::Event::KeyPressed {
                key,
                physical_key,
                modifiers,
                ..
            }) = event
                && status == iced::event::Status::Ignored
            {
                messages.extend(crate::editor::shortcut(key, *physical_key, *modifiers));
            }
        }
        ui.draw(
            &mut self.renderer,
            &editor.theme().unwrap_or(iced::Theme::Light),
            &renderer::Style::default(),
            cursor,
        );
        self.cache = ui.into_cache();
        messages
    }
}
