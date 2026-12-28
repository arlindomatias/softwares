//! Underlines, hit testing and finding keys around the stock `text_editor`.
//!
//! The stock editor hides its layout, so this widget shapes a second paragraph
//! with the same settings. That only matches while the editor never scrolls by
//! itself: keep it `Shrink` high inside an outer scrollable.
use std::ops::Range;

use iced::advanced::graphics::text::Paragraph;
use iced::advanced::text::{self, Renderer as _, paragraph};
use iced::advanced::widget::{Operation, Tree, Widget, tree};
use iced::advanced::{Clipboard, Layout, Shell, layout, mouse, overlay, renderer};
use iced::keyboard::{self, key::Named};
use iced::{Color, Element, Event, Length, Point, Rectangle, Renderer, Size, Theme, Vector};

pub const TEXT_SIZE: f32 = 16.0;
pub const PADDING: f32 = 8.0;
pub const POPUP_WIDTH: f32 = 260.0;

#[derive(Debug, Clone, PartialEq)]
pub enum Review {
    /// A finding was clicked or reached by keyboard. `anchor` is where its popup goes.
    Show {
        index: usize,
        anchor: Point,
        /// First underlined rectangle, relative to the editor widget.
        underline: Rectangle,
        by_key: bool,
    },
    Dismiss,
}

pub struct Annotated<'a, Message> {
    pub editor: Element<'a, Message>,
    pub source: String,
    pub findings: &'a [Range<usize>],
    pub active: Option<usize>,
    pub popup_open: bool,
    pub on_review: fn(Review) -> Message,
}

#[derive(Default)]
struct State {
    paragraph: paragraph::Plain<Paragraph>,
}

/// Rectangles covering a byte range, one or more per visual line.
///
/// A glyph cluster is never split, so a range inside a ligature or a grapheme
/// covers the whole cluster.
pub fn range_rects(paragraph: &Paragraph, range: &Range<usize>) -> Vec<Rectangle> {
    let buffer = paragraph.buffer();
    let mut starts = Vec::with_capacity(buffer.lines.len());
    let mut offset = 0;

    for line in &buffer.lines {
        starts.push(offset);
        offset += line.text().len() + line.ending().as_str().len();
    }

    buffer
        .layout_runs()
        .filter_map(|run| {
            let base = starts[run.line_i];
            let (left, right) = run
                .glyphs
                .iter()
                .filter(|g| base + g.start < range.end && base + g.end > range.start)
                .fold((f32::MAX, f32::MIN), |(left, right), g| {
                    (left.min(g.x), right.max(g.x + g.w))
                });

            (right > left).then(|| {
                Rectangle::new(
                    Point::new(left, run.line_top),
                    Size::new(right - left, run.line_height),
                )
            })
        })
        .collect()
}

impl<Message> Annotated<'_, Message> {
    /// Finding rectangles relative to the widget origin.
    fn rects(&self, state: &State, index: usize) -> Vec<Rectangle> {
        range_rects(state.paragraph.raw(), &self.findings[index])
            .into_iter()
            .map(|r| r + Vector::new(PADDING, PADDING))
            .collect()
    }

    fn show(&self, state: &State, index: usize, width: f32, by_key: bool) -> Option<Message> {
        let first = *self.rects(state, index).first()?;
        let anchor = Point::new(
            first.x.min(width - POPUP_WIDTH).max(0.0),
            first.y + first.height + 2.0,
        );

        Some((self.on_review)(Review::Show {
            index,
            anchor,
            underline: first,
            by_key,
        }))
    }

    fn hit(&self, state: &State, point: Point) -> Option<usize> {
        (0..self.findings.len()).find(|&i| self.rects(state, i).iter().any(|r| r.contains(point)))
    }
}

impl<Message> Widget<Message, Theme, Renderer> for Annotated<'_, Message> {
    fn tag(&self) -> tree::Tag {
        tree::Tag::of::<State>()
    }

    fn state(&self) -> tree::State {
        tree::State::new(State::default())
    }

    fn children(&self) -> Vec<Tree> {
        vec![Tree::new(&self.editor)]
    }

    fn diff(&self, tree: &mut Tree) {
        tree.diff_children(&[&self.editor]);
    }

    fn size(&self) -> Size<Length> {
        self.editor.as_widget().size()
    }

    fn layout(
        &mut self,
        tree: &mut Tree,
        renderer: &Renderer,
        limits: &layout::Limits,
    ) -> layout::Node {
        let child = self
            .editor
            .as_widget_mut()
            .layout(&mut tree.children[0], renderer, limits);

        tree.state
            .downcast_mut::<State>()
            .paragraph
            .update(text::Text {
                content: &self.source,
                bounds: Size::new(child.size().width - 2.0 * PADDING, f32::INFINITY),
                size: TEXT_SIZE.into(),
                line_height: text::LineHeight::default(),
                font: renderer.default_font(),
                align_x: text::Alignment::Default,
                align_y: iced::alignment::Vertical::Top,
                shaping: text::Shaping::Advanced,
                wrapping: text::Wrapping::Word,
            });

        layout::Node::with_children(child.size(), vec![child])
    }

    fn update(
        &mut self,
        tree: &mut Tree,
        event: &Event,
        layout: Layout<'_>,
        cursor: mouse::Cursor,
        renderer: &Renderer,
        clipboard: &mut dyn Clipboard,
        shell: &mut Shell<'_, Message>,
        viewport: &Rectangle,
    ) {
        let width = layout.bounds().width;

        // Finding keys work with or without editor focus.
        if let Event::Keyboard(keyboard::Event::KeyPressed {
            key: keyboard::Key::Named(named),
            modifiers,
            ..
        }) = event
        {
            let state = tree.state.downcast_ref::<State>();
            let count = self.findings.len();

            match named {
                Named::F8 if count > 0 => {
                    let index = match (self.active, modifiers.shift()) {
                        (None, false) => 0,
                        (None, true) => count - 1,
                        (Some(i), false) => (i + 1) % count,
                        (Some(i), true) => (i + count - 1) % count,
                    };

                    if let Some(message) = self.show(state, index, width, true) {
                        shell.publish(message);
                        shell.capture_event();
                        return;
                    }
                }
                Named::Escape if self.popup_open => {
                    shell.publish((self.on_review)(Review::Dismiss));
                    shell.capture_event();
                    return;
                }
                _ => {}
            }
        }

        self.editor.as_widget_mut().update(
            &mut tree.children[0],
            event,
            layout.children().next().expect("editor layout"),
            cursor,
            renderer,
            clipboard,
            shell,
            viewport,
        );

        // The editor still gets the click, so the caret lands where the user aimed.
        if let Event::Mouse(mouse::Event::ButtonPressed(mouse::Button::Left)) = event
            && let Some(point) = cursor.position_in(layout.bounds())
        {
            let state = tree.state.downcast_ref::<State>();

            match self.hit(state, point) {
                Some(index) => {
                    if let Some(message) = self.show(state, index, width, false) {
                        shell.publish(message);
                    }
                }
                None if self.popup_open => shell.publish((self.on_review)(Review::Dismiss)),
                None => {}
            }
        }
    }

    fn draw(
        &self,
        tree: &Tree,
        renderer: &mut Renderer,
        theme: &Theme,
        style: &renderer::Style,
        layout: Layout<'_>,
        cursor: mouse::Cursor,
        viewport: &Rectangle,
    ) {
        use iced::advanced::Renderer as _;

        self.editor.as_widget().draw(
            &tree.children[0],
            renderer,
            theme,
            style,
            layout.children().next().expect("editor layout"),
            cursor,
            viewport,
        );

        let state = tree.state.downcast_ref::<State>();
        let origin = layout.position() - Point::ORIGIN;
        let color = theme.palette().danger;

        // A new layer keeps the quads above the editor text.
        renderer.with_layer(*viewport, |renderer| {
            for index in 0..self.findings.len() {
                for rect in self.rects(state, index) {
                    let rect = rect + origin;

                    if self.active == Some(index) {
                        renderer.fill_quad(
                            renderer::Quad {
                                bounds: rect,
                                ..renderer::Quad::default()
                            },
                            Color { a: 0.2, ..color },
                        );
                    }

                    renderer.fill_quad(
                        renderer::Quad {
                            bounds: Rectangle {
                                y: rect.y + rect.height - 2.0,
                                height: 2.0,
                                ..rect
                            },
                            ..renderer::Quad::default()
                        },
                        color,
                    );
                }
            }
        });
    }

    fn mouse_interaction(
        &self,
        tree: &Tree,
        layout: Layout<'_>,
        cursor: mouse::Cursor,
        viewport: &Rectangle,
        renderer: &Renderer,
    ) -> mouse::Interaction {
        let state = tree.state.downcast_ref::<State>();

        if cursor
            .position_in(layout.bounds())
            .and_then(|point| self.hit(state, point))
            .is_some()
        {
            return mouse::Interaction::Pointer;
        }

        self.editor.as_widget().mouse_interaction(
            &tree.children[0],
            layout.children().next().expect("editor layout"),
            cursor,
            viewport,
            renderer,
        )
    }

    fn operate(
        &mut self,
        tree: &mut Tree,
        layout: Layout<'_>,
        renderer: &Renderer,
        operation: &mut dyn Operation,
    ) {
        self.editor.as_widget_mut().operate(
            &mut tree.children[0],
            layout.children().next().expect("editor layout"),
            renderer,
            operation,
        );
    }

    fn overlay<'b>(
        &'b mut self,
        tree: &'b mut Tree,
        layout: Layout<'b>,
        renderer: &Renderer,
        viewport: &Rectangle,
        translation: Vector,
    ) -> Option<overlay::Element<'b, Message, Theme, Renderer>> {
        self.editor.as_widget_mut().overlay(
            &mut tree.children[0],
            layout.children().next().expect("editor layout"),
            renderer,
            viewport,
            translation,
        )
    }
}

impl<'a, Message: 'a> From<Annotated<'a, Message>> for Element<'a, Message> {
    fn from(widget: Annotated<'a, Message>) -> Self {
        Element::new(widget)
    }
}
