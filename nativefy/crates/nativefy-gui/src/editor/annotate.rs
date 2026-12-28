//! Underlines, clicks and the popup around the stock `text_editor`.
//!
//! `Content` hides its layout. A mirror of the widget's own editor type gets
//! the same actions and the same bounds, so it has the same layout and scroll
//! position. Only changed and visible lines are shaped in it.

use std::cell::RefCell;
use std::ops::{Deref, Range};

use iced::advanced::graphics::text::Editor as Mirror;
use iced::advanced::graphics::text::cosmic_text;
use iced::advanced::text::editor::Editor as _;
use iced::advanced::text::highlighter::{Highlighter as _, PlainText};
use iced::advanced::text::{LineHeight, Renderer as _, Wrapping};
use iced::advanced::widget::{Operation, Tree, Widget, tree};
use iced::advanced::{Clipboard, Layout, Renderer as _, Shell, layout, mouse, overlay, renderer};
use iced::widget::text_editor::{self, Action, Cursor, Edit, Position, Selection, Status};
use iced::{
    Color, Element, Event, Font, Length, Pixels, Point, Rectangle, Renderer, Size, Theme, Vector,
};

/// Space between the editor border and its text.
pub const PADDING: f32 = 8.0;
pub const POPUP_WIDTH: f32 = 340.0;

/// The widget content with its mirror. Every change goes through here.
pub struct Buffer {
    content: text_editor::Content,
    mirror: RefCell<Mirror>,
}

impl Deref for Buffer {
    type Target = text_editor::Content;

    fn deref(&self) -> &Self::Target {
        &self.content
    }
}

impl Buffer {
    pub fn with_text(text: &str) -> Self {
        // A buffer without a height shapes every line. So set one while it is
        // still empty, then paste. The first layout sets the real size.
        let mut mirror = Mirror::with_text("");
        mirror.update(
            Size::new(f32::INFINITY, 1.0),
            Font::DEFAULT,
            Pixels(16.0),
            LineHeight::default(),
            Wrapping::default(),
            &mut PlainText::new(&()),
        );
        if !text.is_empty() {
            mirror.perform(Action::Edit(Edit::Paste(text.to_owned().into())));
        }
        mirror.move_to(Cursor {
            position: Position { line: 0, column: 0 },
            selection: None,
        });
        Self {
            content: text_editor::Content::with_text(text),
            mirror: RefCell::new(mirror),
        }
    }

    pub fn perform(&mut self, action: Action) {
        self.mirror.get_mut().perform(action.clone());
        self.content.perform(action);
    }

    pub fn move_to(&mut self, cursor: Cursor) {
        self.mirror.get_mut().move_to(cursor);
        self.content.move_to(cursor);
    }

    #[cfg(test)]
    pub fn mirror(&self) -> std::cell::Ref<'_, Mirror> {
        self.mirror.borrow()
    }
}

/// What a finding is called and how it is underlined.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Label {
    Spelling,
    Grammar,
    Clarity,
    Consistency,
}

impl Label {
    pub fn name(self) -> &'static str {
        match self {
            Self::Spelling => "Spelling",
            Self::Grammar => "Grammar",
            Self::Clarity => "Clarity",
            Self::Consistency => "Consistency",
        }
    }

    /// The pattern, so that color is never the only cue.
    pub fn pattern(self) -> &'static str {
        match self {
            Self::Spelling => "wavy underline",
            Self::Grammar => "double underline",
            Self::Clarity => "dotted underline",
            Self::Consistency => "dashed underline",
        }
    }

    pub fn color(self, dark: bool) -> Color {
        let rgb = match (self, dark) {
            (Self::Spelling, false) => (0xC6, 0x28, 0x28),
            (Self::Spelling, true) => (0xFF, 0x7B, 0x72),
            (Self::Grammar, false) => (0x15, 0x65, 0xC0),
            (Self::Grammar, true) => (0x79, 0xC0, 0xFF),
            (Self::Clarity, false) => (0x8A, 0x6D, 0x00),
            (Self::Clarity, true) => (0xF2, 0xCC, 0x60),
            (Self::Consistency, false) => (0xB4, 0x53, 0x09),
            (Self::Consistency, true) => (0xFF, 0xA6, 0x57),
        };
        Color::from_rgb8(rgb.0, rgb.1, rgb.2)
    }

    /// Strokes below `line`, as rectangles.
    fn strokes(self, line: Rectangle) -> Vec<Rectangle> {
        let bottom = line.y + line.height;
        let stroke = |x: f32, y: f32, width: f32, height: f32| Rectangle {
            x,
            y,
            width: width.min(line.x + line.width - x),
            height,
        };
        let repeat = |step: f32| {
            (0..(line.width / step).ceil() as usize).map(move |i| (i, line.x + i as f32 * step))
        };
        match self {
            Self::Spelling => repeat(2.0)
                .map(|(i, x)| {
                    let y = [3.5, 2.5, 1.5, 2.5][i % 4];
                    stroke(x, bottom - y, 2.0, 1.5)
                })
                .collect(),
            Self::Grammar => [4.0, 1.5]
                .map(|y| stroke(line.x, bottom - y, line.width, 1.0))
                .to_vec(),
            Self::Clarity => repeat(4.0)
                .map(|(_, x)| stroke(x, bottom - 2.5, 2.0, 2.0))
                .collect(),
            Self::Consistency => repeat(8.0)
                .map(|(_, x)| stroke(x, bottom - 2.5, 5.0, 2.0))
                .collect(),
        }
    }
}

#[derive(Clone, Debug)]
pub struct Mark {
    /// Bytes of the text, sorted by start.
    pub range: Range<usize>,
    pub label: Label,
}

/// Rectangles of the visible parts of the marks, relative to the text origin.
/// A glyph cluster is never split.
pub fn rects(buffer: &cosmic_text::Buffer, marks: &[Mark]) -> Vec<(usize, Rectangle)> {
    let runs: Vec<_> = buffer.layout_runs().collect();
    let (Some(first), Some(last)) = (runs.first(), runs.last()) else {
        return Vec::new();
    };
    // An unterminated line is joined with LF.
    let width =
        |line: &cosmic_text::BufferLine| line.text().len() + line.ending().as_str().len().max(1);
    let mut start: usize = buffer.lines[..first.line_i].iter().map(width).sum();
    let mut starts = Vec::with_capacity(last.line_i - first.line_i + 1);
    for line in &buffer.lines[first.line_i..=last.line_i] {
        starts.push(start);
        start += width(line);
    }
    let visible: Vec<(usize, &Mark)> = marks
        [..marks.partition_point(|mark| mark.range.start < start)]
        .iter()
        .enumerate()
        .filter(|(_, mark)| mark.range.end >= starts[0])
        .collect();
    let mut found = Vec::new();
    for run in &runs {
        let base = starts[run.line_i - first.line_i];
        for &(index, mark) in &visible {
            let end = mark.range.end.max(mark.range.start + 1);
            let (left, right) = run
                .glyphs
                .iter()
                .filter(|g| base + g.start < end && base + g.end > mark.range.start)
                .fold((f32::MAX, f32::MIN), |(left, right), g| {
                    (left.min(g.x), right.max(g.x + g.w))
                });
            if right > left {
                let rect = Rectangle::new(
                    Point::new(left, run.line_top),
                    Size::new(right - left, run.line_height),
                );
                found.push((index, rect));
            }
        }
    }
    found
}

pub struct Annotated<'a, Message> {
    buffer: &'a Buffer,
    /// The editor, then the popup.
    children: [Element<'a, Message>; 2],
    marks: Vec<Mark>,
    active: Option<usize>,
    popup_open: bool,
    on_show: fn(usize) -> Message,
    on_dismiss: Message,
}

#[derive(Default)]
struct State {
    /// Relative to the widget origin.
    rects: Vec<(usize, Rectangle)>,
    /// Where the popup belongs, if that place is visible.
    anchor: Option<Rectangle>,
}

impl<'a, Message: 'a> Annotated<'a, Message> {
    pub fn new(
        editor: impl Into<Element<'a, Message>>,
        buffer: &'a Buffer,
        marks: Vec<Mark>,
        active: Option<usize>,
        popup: Option<Element<'a, Message>>,
        on_show: fn(usize) -> Message,
        on_dismiss: Message,
    ) -> Self {
        let popup_open = popup.is_some();
        Self {
            buffer,
            children: [
                editor.into(),
                popup.unwrap_or_else(|| iced::widget::Space::new().into()),
            ],
            marks,
            active,
            popup_open,
            on_show,
            on_dismiss,
        }
    }

    fn hit(state: &State, point: Point) -> Option<usize> {
        state
            .rects
            .iter()
            .find(|(_, rect)| rect.contains(point))
            .map(|&(index, _)| index)
    }
}

/// The part of the widget that shows text.
fn text_bounds(size: Size) -> Rectangle {
    Rectangle::new(
        Point::new(PADDING, PADDING),
        Size::new(
            (size.width - 2.0 * PADDING).max(0.0),
            (size.height - 2.0 * PADDING).max(0.0),
        ),
    )
}

impl<'a, Message: Clone + 'a> Widget<Message, Theme, Renderer> for Annotated<'a, Message> {
    fn tag(&self) -> tree::Tag {
        tree::Tag::of::<State>()
    }

    fn state(&self) -> tree::State {
        tree::State::new(State::default())
    }

    fn children(&self) -> Vec<Tree> {
        self.children.iter().map(Tree::new).collect()
    }

    fn diff(&self, tree: &mut Tree) {
        tree.diff_children(&self.children);
    }

    fn size(&self) -> Size<Length> {
        self.children[0].as_widget().size()
    }

    fn layout(
        &mut self,
        tree: &mut Tree,
        renderer: &Renderer,
        limits: &layout::Limits,
    ) -> layout::Node {
        let child =
            self.children[0]
                .as_widget_mut()
                .layout(&mut tree.children[0], renderer, limits);
        let size = child.size();
        let text = text_bounds(size);

        // As the editor does in its own layout.
        let mut mirror = self.buffer.mirror.borrow_mut();
        mirror.update(
            text.size(),
            renderer.default_font(),
            renderer.default_size(),
            LineHeight::default(),
            Wrapping::default(),
            &mut PlainText::new(&()),
        );
        let offset = Vector::new(text.x, text.y);
        let state = tree.state.downcast_mut::<State>();
        state.rects = rects(mirror.buffer(), &self.marks)
            .into_iter()
            .map(|(index, rect)| (index, rect + offset))
            .filter(|(_, rect)| rect.intersects(&text))
            .collect();
        state.anchor = self.active.and_then(|active| {
            state
                .rects
                .iter()
                .find(|(index, _)| *index == active)
                .map(|&(_, rect)| rect)
                .or_else(|| {
                    // A finding without glyphs. The caret stands at its start.
                    let Selection::Caret(caret) = mirror.selection() else {
                        return None;
                    };
                    let line = Rectangle::new(caret + offset, Size::new(1.0, 20.0));
                    line.intersects(&text).then_some(line)
                })
        });

        layout::Node::with_children(size, vec![child])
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
        self.children[0].as_widget_mut().update(
            &mut tree.children[0],
            event,
            layout.children().next().expect("editor layout"),
            cursor,
            renderer,
            clipboard,
            shell,
            viewport,
        );

        // The editor also gets the click, so the caret lands where aimed.
        if let Event::Mouse(mouse::Event::ButtonPressed(mouse::Button::Left)) = event
            && let Some(point) = cursor.position_in(layout.bounds())
        {
            match Self::hit(tree.state.downcast_ref(), point) {
                Some(index) => shell.publish((self.on_show)(index)),
                None if self.popup_open => shell.publish(self.on_dismiss.clone()),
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
        // The tiny-skia renderer lets partly visible lines of an editor spill
        // out of it. It masks them only under a clip smaller than the text, and
        // that clip also cuts the editor's own frame. So the frame is drawn here.
        let bounds = layout.bounds();
        let editor = tree.children[0]
            .state
            .downcast_ref::<text_editor::State<PlainText>>();
        let status = if editor.is_focused() {
            Status::Focused {
                is_hovered: cursor.is_over(bounds),
            }
        } else if cursor.is_over(bounds) {
            Status::Hovered
        } else {
            Status::Active
        };
        let look = text_editor::default(theme, status);
        renderer.fill_quad(
            renderer::Quad {
                bounds,
                ..renderer::Quad::default()
            },
            look.background,
        );
        if let Some(inside) = (text_bounds(bounds.size()) + (bounds.position() - Point::ORIGIN))
            .shrink(0.5)
            .intersection(viewport)
        {
            renderer.with_layer(inside, |renderer| {
                self.children[0].as_widget().draw(
                    &tree.children[0],
                    renderer,
                    theme,
                    style,
                    layout.children().next().expect("editor layout"),
                    cursor,
                    viewport,
                );
            });
        }
        renderer.fill_quad(
            renderer::Quad {
                bounds,
                border: look.border,
                ..renderer::Quad::default()
            },
            Color::TRANSPARENT,
        );

        let state = tree.state.downcast_ref::<State>();
        let origin = layout.position() - Point::ORIGIN;
        let dark = theme.extended_palette().is_dark;
        let Some(clip) = (text_bounds(layout.bounds().size()) + origin).intersection(viewport)
        else {
            return;
        };

        // A new layer keeps the quads above the text.
        renderer.with_layer(clip, |renderer| {
            let mut quad = |bounds: Rectangle, color: Color| {
                renderer.fill_quad(
                    renderer::Quad {
                        bounds,
                        ..renderer::Quad::default()
                    },
                    color,
                );
            };
            for &(index, rect) in &state.rects {
                let label = self.marks[index].label;
                let color = label.color(dark);
                let rect = rect + origin;
                if self.active == Some(index) {
                    quad(rect, Color { a: 0.18, ..color });
                }
                for stroke in label.strokes(rect) {
                    quad(stroke, color);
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
        if cursor
            .position_in(layout.bounds())
            .and_then(|point| Self::hit(tree.state.downcast_ref(), point))
            .is_some()
        {
            return mouse::Interaction::Pointer;
        }
        self.children[0].as_widget().mouse_interaction(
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
        self.children[0].as_widget_mut().operate(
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
        _renderer: &Renderer,
        _viewport: &Rectangle,
        translation: Vector,
    ) -> Option<overlay::Element<'b, Message, Theme, Renderer>> {
        let anchor = tree.state.downcast_ref::<State>().anchor?;
        if !self.popup_open {
            return None;
        }
        Some(overlay::Element::new(Box::new(Popup {
            content: &mut self.children[1],
            tree: &mut tree.children[1],
            anchor: anchor + (layout.position() - Point::ORIGIN) + translation,
            right: layout.bounds().x + layout.bounds().width + translation.x,
        })))
    }
}

impl<'a, Message: Clone + 'a> From<Annotated<'a, Message>> for Element<'a, Message> {
    fn from(widget: Annotated<'a, Message>) -> Self {
        Element::new(widget)
    }
}

/// Below its anchor, or above it when there is no room.
struct Popup<'a, 'b, Message> {
    content: &'b mut Element<'a, Message>,
    tree: &'b mut Tree,
    anchor: Rectangle,
    /// The editor's right edge. The panel beside it stays visible.
    right: f32,
}

impl<Message> overlay::Overlay<Message, Theme, Renderer> for Popup<'_, '_, Message> {
    fn layout(&mut self, renderer: &Renderer, bounds: Size) -> layout::Node {
        let limits = layout::Limits::new(
            Size::ZERO,
            Size::new(POPUP_WIDTH.min(bounds.width).min(self.right), bounds.height),
        );
        let node = self
            .content
            .as_widget_mut()
            .layout(self.tree, renderer, &limits);
        let size = node.size();
        let below = self.anchor.y + self.anchor.height + 4.0;
        let above = self.anchor.y - size.height - 4.0;
        let y = if below + size.height <= bounds.height || above < 0.0 {
            below.min(bounds.height - size.height).max(0.0)
        } else {
            above
        };
        let x = self
            .anchor
            .x
            .min(self.right.min(bounds.width) - size.width)
            .max(0.0);
        node.move_to(Point::new(x, y))
    }

    fn draw(
        &self,
        renderer: &mut Renderer,
        theme: &Theme,
        style: &renderer::Style,
        layout: Layout<'_>,
        cursor: mouse::Cursor,
    ) {
        self.content.as_widget().draw(
            self.tree,
            renderer,
            theme,
            style,
            layout,
            cursor,
            &layout.bounds(),
        );
    }

    fn operate(&mut self, layout: Layout<'_>, renderer: &Renderer, operation: &mut dyn Operation) {
        self.content
            .as_widget_mut()
            .operate(self.tree, layout, renderer, operation);
    }

    fn update(
        &mut self,
        event: &Event,
        layout: Layout<'_>,
        cursor: mouse::Cursor,
        renderer: &Renderer,
        clipboard: &mut dyn Clipboard,
        shell: &mut Shell<'_, Message>,
    ) {
        self.content.as_widget_mut().update(
            self.tree,
            event,
            layout,
            cursor,
            renderer,
            clipboard,
            shell,
            &layout.bounds(),
        );
        // Nothing below the popup gets a click or the wheel.
        if matches!(event, Event::Mouse(_)) && cursor.is_over(layout.bounds()) {
            shell.capture_event();
        }
    }

    fn mouse_interaction(
        &self,
        layout: Layout<'_>,
        cursor: mouse::Cursor,
        renderer: &Renderer,
    ) -> mouse::Interaction {
        if !cursor.is_over(layout.bounds()) {
            return mouse::Interaction::None;
        }
        let inner = self.content.as_widget().mouse_interaction(
            self.tree,
            layout,
            cursor,
            &layout.bounds(),
            renderer,
        );
        if inner == mouse::Interaction::None {
            mouse::Interaction::Idle
        } else {
            inner
        }
    }
}
