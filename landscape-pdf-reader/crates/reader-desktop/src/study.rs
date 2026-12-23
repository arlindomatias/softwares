//! The lowest part of the panel: the selected text or the chosen annotation, and
//! what can be done with it.

use eframe::egui::{
    self, Button, Id, Key, Label, Response, RichText, Role, ScrollArea, Sense, Stroke, StrokeKind,
    TextEdit, Vec2, WidgetInfo,
};
use reader_core::annotations::{AnnotationId, Ink, Kind};
use reader_core::selection::Selection;
use reader_core::{DocumentId, SubtabId};

use crate::notes::{Draft, pages_label};
use crate::overlay;
use crate::panel::{Cx, set_name};
use crate::sections::kind_name;
use crate::state::file_name;
use crate::web;

/// Height that the lists above keep, if the window is high enough.
const LISTS: f32 = 200.0;
const EXCERPT: f32 = 84.0;
const NOTE: f32 = 72.0;

#[derive(Default)]
pub struct Study {
    query: Option<Query>,
    /// The height that everything needed in the last frame.
    wanted: f32,
}

/// A search that waits for its confirmation, and the selection it came from.
struct Query {
    subtab: SubtabId,
    selection: Selection,
    text: String,
}

/// Each note has its own field, so undo in one never brings text of another.
pub fn note_field(chosen: (DocumentId, AnnotationId)) -> Id {
    Id::unique(("note", chosen))
}

impl Study {
    /// The part of the free height that this part takes.
    pub fn height(&self, free: f32) -> f32 {
        self.wanted.min((free - LISTS).max(free / 2.0))
    }

    pub fn show(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        cx.state.update_excerpt(cx.target);
        let same = |query: &Query| {
            let excerpt = cx.state.excerpt.as_ref();
            excerpt.is_some_and(|e| (e.subtab, e.selection) == (query.subtab, query.selection))
        };
        if !self.query.as_ref().is_some_and(same) {
            self.query = None;
        }
        let area = ScrollArea::vertical()
            .id_salt("study")
            .auto_shrink([false, true])
            .show(ui, |ui| {
                ui.separator();
                let written = self.contents(ui, cx);
                // The window lost the keyboard, or the note is not shown any more.
                let left = ui.input(|i| i.events.contains(&egui::Event::WindowFocused(false)));
                if cx.state.draft.is_some() && (left || !written) {
                    cx.update(|state| state.finish_note());
                }
            });
        let wanted = area.content_size.y + ui.spacing().item_spacing.y;
        if wanted != self.wanted {
            self.wanted = wanted;
            ui.ctx().request_repaint();
        }
    }

    /// Returns whether the note that is being written was shown.
    fn contents(&mut self, ui: &mut egui::Ui, cx: &mut Cx) -> bool {
        if cx.state.chosen_in(cx.target).is_some() {
            return annotation(ui, cx);
        }
        if cx.state.excerpt.is_some() {
            self.selection(ui, cx);
        } else {
            ui.weak("Select text to copy, mark or search it.");
        }
        false
    }

    fn selection(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        let Some(excerpt) = &cx.state.excerpt else {
            return;
        };
        let (document, selection) = (excerpt.document, excerpt.selection);
        let pages = (selection.start.page, selection.end.page);
        let complete = excerpt.complete;
        title(ui, cx, "Selection", document, pages);
        if complete {
            read_only(ui, "Selected text", &excerpt.text, EXCERPT);
        } else {
            ui.weak("Reading the text...");
        }

        let allowed = cx.state.can_annotate(document);
        let ready = complete && !excerpt.text.is_empty();
        let mut search = false;
        ui.horizontal_wrapped(|ui| {
            if ui.add_enabled(ready, Button::new("Copy")).clicked() {
                ui.ctx().copy_text(excerpt.text.clone());
            }
            let mark = |ui: &mut egui::Ui, text| {
                let button = ui.add_enabled(ready && allowed.is_ok(), Button::new(text));
                let reason = allowed.err().unwrap_or("The text is loading.");
                button.on_disabled_hover_text(reason).clicked()
            };
            for (kind, text) in [
                (Kind::Highlight, "Highlight"),
                (Kind::Underline, "Underline"),
                (Kind::StrikeOut, "Strike Out"),
            ] {
                if mark(ui, text) {
                    cx.jobs.push(Box::new(move |shared, ctx| {
                        shared.update(ctx, |state| state.mark(document, selection, kind).0);
                    }));
                }
            }
            if mark(ui, "Note") {
                cx.jobs.push(Box::new(move |shared, ctx| {
                    shared.write_note(ctx, document, |state| {
                        state.mark(document, selection, Kind::Highlight)
                    });
                }));
            }
            search = ui
                .add_enabled(ready, Button::new("Search Google"))
                .clicked();
        });
        if let Err(reason) = allowed {
            ui.weak(reason);
        }
        if search {
            self.query = Some(Query {
                subtab: excerpt.subtab,
                selection,
                text: web::query(&excerpt.text),
            });
        }
        self.search(ui, cx, search);
    }

    /// The query is edited here first. Only the button or Enter sends it.
    fn search(&mut self, ui: &mut egui::Ui, cx: &mut Cx, opened: bool) {
        let Some(query) = &mut self.query else {
            return;
        };
        let edit = TextEdit::singleline(&mut query.text)
            .id(Id::unique("google"))
            .char_limit(web::MAX_LETTERS)
            .desired_width(f32::INFINITY);
        let response = ui.add(edit);
        set_name(&response, "Google query");
        if opened {
            response.request_focus();
        }
        let key = |key| response.lost_focus() && ui.input(|i| i.key_pressed(key));
        let (mut send, mut close) = (key(Key::Enter), key(Key::Escape));
        let some = !query.text.trim().is_empty();
        ui.horizontal_wrapped(|ui| {
            let button = ui.add_enabled(some, Button::new("Open in Browser"));
            send |= button.clicked();
            close |= ui.button("Cancel").clicked();
        });
        ui.weak("This sends the query to google.com in your browser.");
        if send && some {
            let text = std::mem::take(&mut query.text);
            cx.jobs
                .push(Box::new(move |shared, ctx| shared.search_web(ctx, &text)));
            close = true;
        }
        if close {
            self.query = None;
        }
    }
}

/// What is shown below: its pages, its viewer and its file.
fn title(ui: &mut egui::Ui, cx: &Cx, name: &str, document: DocumentId, pages: (u32, u32)) {
    let Some(shown) = cx.state.workspace.documents.get(&document) else {
        return;
    };
    let badge = cx.target.and_then(|viewer| cx.state.badges.get(&viewer));
    let badge = badge.map_or_else(String::new, |badge| format!(" \u{B7} V{badge}"));
    let pages = pages_label(shown, pages.0, pages.1);
    ui.horizontal(|ui| {
        ui.strong(name);
        ui.label(format!("{pages}{badge}"));
        ui.add(Label::new(RichText::new(file_name(&shown.path)).weak()).truncate());
    });
}

/// Text that scrolls when it is long. The keyboard reaches it too.
fn read_only(ui: &mut egui::Ui, name: &str, mut text: &str, height: f32) {
    ScrollArea::vertical()
        .id_salt(name)
        .max_height(height)
        .auto_shrink([false, true])
        .show(ui, |ui| {
            let edit = TextEdit::multiline(&mut text)
                .desired_rows(1)
                .desired_width(f32::INFINITY);
            set_name(&ui.add(edit), name);
        });
}

/// A color to choose. A frame marks the current one.
fn swatch(ui: &mut egui::Ui, ink: Ink, name: &str, chosen: bool) -> Response {
    let (rect, response) = ui.allocate_exact_size(Vec2::splat(22.0), Sense::click());
    response.widget_info(|| WidgetInfo::selected(Role::Button, ui.is_enabled(), chosen, name));
    let edge = ui.visuals().strong_text_color();
    let width = if response.has_focus() || response.hovered() {
        2.0
    } else {
        1.0
    };
    if chosen || response.has_focus() {
        let frame = Stroke::new(width, edge);
        ui.painter()
            .rect_stroke(rect, 4.0, frame, StrokeKind::Inside);
    }
    let fill = overlay::color(ink);
    ui.painter().rect_filled(rect.shrink(4.0), 2.0, fill);
    response
}

/// Returns whether the field of the note that is being written was shown.
fn annotation(ui: &mut egui::Ui, cx: &mut Cx) -> bool {
    let Some((document, annotation)) = cx.state.chosen_in(cx.target) else {
        return false;
    };
    let annotation = annotation.clone();
    let id = annotation.id;
    let name = kind_name(annotation.kind);
    title(ui, cx, name, document, (annotation.page, annotation.page));
    if !annotation.text.is_empty() {
        read_only(ui, "Marked text", &annotation.text, EXCERPT / 2.0);
    }
    let allowed = cx.state.can_annotate(document);

    let draft = cx.state.draft.as_ref();
    let draft = draft.filter(|draft| (draft.document, draft.id) == (document, id));
    let mut text = draft.map_or_else(|| annotation.note.clone(), |draft| draft.text.clone());
    let response = ScrollArea::vertical()
        .id_salt("note")
        .max_height(NOTE)
        .auto_shrink([false, true])
        .show(ui, |ui| {
            let edit = TextEdit::multiline(&mut text)
                .id(note_field((document, id)))
                .hint_text("Write a note")
                .desired_rows(3)
                .desired_width(f32::INFINITY);
            ui.add_enabled(allowed.is_ok(), edit)
        })
        .inner;
    set_name(&response, "Note text");
    if response.changed() {
        cx.state.draft = Some(Draft { document, id, text });
    }
    if response.lost_focus() {
        cx.update(|state| state.finish_note());
    }

    ui.horizontal_wrapped(|ui| {
        for (ink, name) in overlay::INKS {
            let response = ui
                .add_enabled_ui(allowed.is_ok(), |ui| {
                    swatch(ui, ink, name, annotation.ink == ink)
                })
                .inner;
            if response.on_hover_text(name).clicked() {
                cx.update(move |state| state.set_ink(document, id, ink));
            }
        }
        let delete = ui.add_enabled(allowed.is_ok(), Button::new("Delete"));
        if delete.clicked() {
            cx.update(move |state| state.delete(document, id));
        }
        if ui.button("Done").clicked() {
            cx.update(|state| state.choose(None));
        }
    });
    if let Err(reason) = allowed {
        ui.weak(reason);
    }
    true
}
