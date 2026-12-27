use super::viewer::{MIDDLE, copied, letter, link, select_tool};
use super::*;
use std::sync::atomic::{AtomicBool, Ordering};

use reader_core::annotations::{Annotation, AnnotationId, Ink, Kind};
use reader_core::workspace::{NightMode, Tool, Zoom};
use reader_core::{Destination, Rotation};

use crate::notes::{AUTOSAVE, PATIENCE};
use crate::translation::Step;

const FIRST_LINE: &str = "The samples were collected at three sites during the same season.";

/// Drags from one letter to another, given as line and column.
fn select(desk: &mut Desk, viewer: ViewerId, from: (u32, usize), to: (u32, usize)) {
    select_tool(desk, viewer);
    let from = letter(desk, viewer, from.0, from.1);
    let to = letter(desk, viewer, to.0, to.1);
    desk.drag(viewport_id(viewer), from, to);
    desk.settle();
}

/// The first two words of the first line.
pub fn select_words(desk: &mut Desk, viewer: ViewerId) {
    select(desk, viewer, (0, 0), (0, 12));
}

fn excerpt(desk: &Desk) -> Option<String> {
    desk.state(|state| state.excerpt.as_ref().map(|e| e.text.clone()))
}

fn notes(desk: &Desk, document: DocumentId) -> Vec<Annotation> {
    desk.state(|state| {
        let annotations = state.workspace.documents[&document].annotations.as_ref();
        let all = annotations.map(|a| a.in_page_order()).unwrap_or_default();
        all.into_iter().cloned().collect()
    })
}

fn loaded(state: &State, document: DocumentId) -> bool {
    state.can_annotate(document).is_ok()
}

fn open(path: &str) -> (Desk, ViewerId, DocumentId) {
    let (mut desk, viewer) = Desk::open(path);
    let document = desk.document(viewer);
    desk.wait(|state| loaded(state, document));
    desk.settle();
    (desk, viewer, document)
}

pub fn set(switch: &AtomicBool, value: bool) {
    switch.store(value, Ordering::Relaxed);
}

fn has(desk: &Desk, name: &str) -> bool {
    desk.control(PANEL, name).is_some()
}

/// Whether the text appears in a label of the panel.
fn says(desk: &Desk, text: &str) -> bool {
    desk.labels.iter().any(|label| label.contains(text))
}

fn saved(state: &State) -> bool {
    !state.saving.waiting && state.saving.failed.is_none()
}

#[test]
fn the_pane_shows_a_selection_when_the_drag_ends() {
    let (mut desk, viewer, _) = open("/a.pdf");
    let window = viewport_id(viewer);
    assert!(!has(&desk, "Selected text") && !has(&desk, "Copy"));
    select_words(&mut desk, viewer);
    assert_eq!(excerpt(&desk).as_deref(), Some("The samples"));
    assert!(says(&desk, "p. i \u{B7} V1") && says(&desk, "a.pdf"));

    let from = letter(&mut desk, viewer, 1, 0);
    let to = letter(&mut desk, viewer, 1, 9);
    desk.button(window, from, PointerButton::Primary, true);
    desk.frame(window, vec![Event::PointerMoved(to)]);
    desk.settle();
    let selection = desk.state(|s| s.workspace.view(viewer).unwrap().0.selection);
    assert_eq!(selection.unwrap().start.index, FIRST_LINE.len() + 1);
    assert_eq!(excerpt(&desk).as_deref(), Some("The samples"));
    desk.button(window, to, PointerButton::Primary, false);
    desk.settle();
    assert_eq!(excerpt(&desk).as_deref(), Some("Figure 4"));

    desk.click(PANEL, "Copy");
    assert_eq!(desk.copied.take().as_deref(), Some("Figure 4"));
    desk.time += 1.0;
    desk.click_at(window, pos2(400.0, 100.0), PointerButton::Primary);
    assert_eq!(excerpt(&desk), None);
    assert!(!has(&desk, "Highlight"));
}

/// The last movement and the release can arrive together.
#[test]
fn a_release_selects_up_to_its_own_position() {
    let (mut desk, viewer, _) = open("/a.pdf");
    let window = viewport_id(viewer);
    select_tool(&mut desk, viewer);
    let from = letter(&mut desk, viewer, 0, 0);
    let to = letter(&mut desk, viewer, 0, 12);
    desk.button(window, from, PointerButton::Primary, true);
    desk.frame(window, vec![Event::PointerMoved(from + (to - from) / 2.0)]);
    desk.button(window, to, PointerButton::Primary, false);
    desk.settle();
    assert_eq!(excerpt(&desk).as_deref(), Some("The samples"));
}

#[test]
fn the_pane_follows_the_subtab_and_the_target() {
    let (mut desk, viewer, _) = open("/a.pdf");
    select_words(&mut desk, viewer);
    let first = desk.subtab(viewer);
    desk.command_key(PANEL, Key::T);
    assert_eq!(excerpt(&desk), None);
    assert!(!has(&desk, "Copy"));
    let subtab = first;
    desk.run(Command::ShowSubtab { viewer, subtab });
    desk.settle();
    assert_eq!(excerpt(&desk).as_deref(), Some("The samples"));

    desk.run(Command::OpenViewer);
    let second = desk.target();
    desk.load(second, "/b.pdf");
    assert_eq!(excerpt(&desk), None);
    select(&mut desk, second, (1, 0), (1, 9));
    assert!(says(&desk, "p. i \u{B7} V2") && says(&desk, "b.pdf"));
    desk.click(PANEL, "Target viewer V1");
    assert_eq!(excerpt(&desk).as_deref(), Some("The samples"));
}

#[test]
fn a_selection_over_two_pages_is_one_action() {
    let (mut desk, viewer, document) = open("/a.pdf");
    let window = viewport_id(viewer);
    select_tool(&mut desk, viewer);
    desk.run(Command::GoTo {
        viewer,
        destination: Destination {
            page: 0,
            top: Some(550.0),
        },
    });
    let from = letter(&mut desk, viewer, 23, 0);
    let below = desk.state(|s| s.view(viewer).unwrap().page_rect(1).min);
    desk.wait(|state| state.text(viewer, 1).is_some());
    let to = pos2(from.x + 6.0 * 8.0 / 0.75, below.y + 204.0 / 0.75);
    desk.drag(window, from, to);
    desk.settle();
    assert!(says(&desk, "pp. i\u{2013}ii"));

    desk.click(PANEL, "Underline");
    let made = notes(&desk, document);
    let texts: Vec<_> = made.iter().map(|a| (a.page, a.text.as_str())).collect();
    let last = "See the Appendix for the full list of sites.";
    assert_eq!(texts, [(0, last), (1, "Figure 4")]);
    assert!(made.iter().all(|a| a.kind == Kind::Underline));
    assert!(made.iter().all(|a| a.rects.len() == 1));
    // The same mark twice would only be darker.
    desk.click(PANEL, "Underline");
    assert_eq!(notes(&desk, document).len(), 2);

    desk.command_key(window, Key::Z);
    assert!(notes(&desk, document).is_empty());
    desk.key(
        window,
        Key::Z,
        Modifiers::CTRL | Modifiers::COMMAND | Modifiers::SHIFT,
    );
    assert_eq!(notes(&desk, document), made);
    desk.menu_item("Undo");
    assert!(notes(&desk, document).is_empty());
    desk.command_key(PANEL, Key::Y);
    assert_eq!(notes(&desk, document), made);
}

#[test]
fn marks_are_on_the_text_of_turned_pages() {
    let (mut desk, viewer, document) = open("/a.pdf");
    let window = viewport_id(viewer);
    for turns in 0..4 {
        let rotation = Rotation::new(turns);
        desk.run(Command::SetRotation { viewer, rotation });
        desk.run(Command::SetZoom {
            viewer,
            zoom: Zoom::FitPage,
        });
        select(&mut desk, viewer, (0, 0), (0, 12));
        desk.click(PANEL, "Highlight");
        let made = notes(&desk, document);
        assert_eq!(made.len(), 1, "{turns}");
        let rect = made[0].rects[0];
        assert_eq!((rect.left, rect.right), (72.0, 72.0 + 11.0 * 6.0));
        assert_eq!((rect.top, rect.bottom), (200.0, 209.0));
        // A click there finds it, and beside it nothing.
        let inside = letter(&mut desk, viewer, 0, 5);
        desk.click_at(window, inside, PointerButton::Primary);
        let chosen = desk.state(|state| state.chosen);
        assert_eq!(chosen, Some((document, made[0].id)));
        let outside = letter(&mut desk, viewer, 0, 20);
        desk.click_at(window, outside, PointerButton::Primary);
        assert_eq!(desk.state(|state| state.chosen), None);
        desk.command_key(window, Key::Z);
    }
}

#[test]
fn a_note_stays_with_its_document_when_the_target_changes() {
    let (mut desk, first, second) = Desk::two_viewers();
    let (a, b) = (desk.document(first), desk.document(second));
    desk.wait(|state| loaded(state, a) && loaded(state, b));
    desk.settle();
    select_words(&mut desk, second);
    desk.click(PANEL, "Highlight");
    desk.run(Command::FocusViewer(first));
    select_words(&mut desk, first);
    desk.click(PANEL, "Note");
    desk.text(PANEL, "About a");
    desk.run(Command::FocusViewer(second));
    desk.settle();
    let texts =
        |desk: &Desk, id| -> Vec<String> { notes(desk, id).into_iter().map(|a| a.note).collect() };
    assert_eq!(
        (texts(&desk, a), texts(&desk, b)),
        (vec!["About a".into()], vec!["".into()])
    );
    // Typing goes on in no field.
    desk.text(PANEL, "lost");
    desk.settle();
    assert_eq!(texts(&desk, b), [""]);
    // Back in the first viewer the note is still there to edit.
    desk.run(Command::FocusViewer(first));
    desk.settle();
    desk.click(PANEL, "Note text");
    desk.key(PANEL, Key::End, NONE);
    desk.text(PANEL, "!");
    desk.key(PANEL, Key::Escape, NONE);
    assert_eq!(texts(&desk, a), ["About a!"]);
}

/// Every way to leave a note keeps it. The store is asked by opening the file again.
#[test]
fn a_note_survives_closing_hiding_and_quitting() {
    type Leave = fn(&mut Desk, ViewerId, DocumentId);
    let leave: [(&str, Leave); 5] = [
        ("close", |desk, _, id| desk.run(Command::CloseDocument(id))),
        ("subtab", |desk, viewer, _| {
            desk.run(Command::CloseSubtab(desk.subtab(viewer)));
        }),
        ("hide", |desk, _, _| desk.run(Command::ClosePanel)),
        ("quit", |desk, _, _| desk.run(Command::Quit)),
        ("focus", |desk, _, _| {
            desk.frame(PANEL, vec![Event::WindowFocused(false)]);
        }),
    ];
    for (name, leave) in leave {
        let (mut desk, viewer, document) = open("/a.pdf");
        select_words(&mut desk, viewer);
        desk.click(PANEL, "Note");
        desk.text(PANEL, "Keep me");
        assert_eq!(notes(&desk, document)[0].note, "", "{name}");
        leave(&mut desk, viewer, document);
        desk.wait(saved);
        assert!(desk.state(|state| state.draft.is_none()), "{name}");
        desk.run(Command::CloseDocument(document));
        let viewer = desk.target();
        desk.load(viewer, "/a.pdf");
        let document = desk.document(viewer);
        desk.wait(|state| loaded(state, document));
        assert_eq!(notes(&desk, document)[0].note, "Keep me", "{name}");
    }
}

#[test]
fn a_note_field_keeps_the_undo_keys() {
    let (mut desk, viewer, document) = open("/a.pdf");
    select_words(&mut desk, viewer);
    desk.click(PANEL, "Note");
    desk.text(PANEL, "One");
    desk.command_key(PANEL, Key::Z);
    assert_eq!(notes(&desk, document).len(), 1);
    desk.text(PANEL, "Two");
    desk.key(PANEL, Key::Escape, NONE);
    let note = notes(&desk, document)[0].note.clone();
    assert!(note.ends_with("Two"));
    // Now the keys undo the note, and then the highlight.
    desk.command_key(PANEL, Key::Z);
    assert_eq!(notes(&desk, document)[0].note, "");
    desk.command_key(PANEL, Key::Z);
    assert!(notes(&desk, document).is_empty());
    assert!(desk.state(|state| state.chosen_in(Some(viewer)).is_none()));
}

#[test]
fn the_chosen_annotation_changes_its_color_and_is_deleted() {
    let (mut desk, viewer, document) = open("/a.pdf");
    let window = viewport_id(viewer);
    select_words(&mut desk, viewer);
    desk.click(PANEL, "Strike Out");
    let place = letter(&mut desk, viewer, 0, 5);
    desk.click_at(window, place, PointerButton::Primary);
    assert!(says(&desk, "Strike out"));
    desk.click(PANEL, "Note text");
    desk.text(PANEL, "Why?");
    desk.click(PANEL, "Green");
    let made = notes(&desk, document);
    assert_eq!((made[0].ink, made[0].note.as_str()), (Ink::Green, "Why?"));
    desk.click(PANEL, "Delete");
    assert!(notes(&desk, document).is_empty());
    assert!(!has(&desk, "Note text"));
    desk.command_key(window, Key::Z);
    assert_eq!(notes(&desk, document), made);
    desk.click(PANEL, "Done");
    assert!(!has(&desk, "Note text"));
}

#[test]
fn a_link_wins_over_an_annotation_and_a_drag_over_it_pans() {
    let (mut desk, viewer, document) = open("/a.pdf");
    let window = viewport_id(viewer);
    select(&mut desk, viewer, (1, 0), (1, 20));
    desk.click(PANEL, "Highlight");
    let chosen = |desk: &Desk| desk.state(|state| state.chosen);
    let place = letter(&mut desk, viewer, 1, 15);
    desk.run(Command::SetTool {
        viewer,
        tool: Tool::Hand,
    });
    desk.drag(window, place, place - vec2(0.0, 80.0));
    assert_eq!((desk.place(viewer), chosen(&desk)), ((1, 60.0), None));
    desk.click_at(window, place - vec2(0.0, 80.0), PointerButton::Primary);
    assert_eq!(
        chosen(&desk),
        Some((document, notes(&desk, document)[0].id))
    );
    let place = link(&mut desk, viewer);
    desk.click_at(window, place, PointerButton::Primary);
    assert_eq!(desk.place(viewer).0, 8);
}

#[test]
fn a_point_note_is_added_where_the_menu_opened() {
    let (mut desk, viewer, document) = open("/plain.pdf");
    let window = viewport_id(viewer);
    desk.command_key(window, Key::R);
    desk.run(Command::ClosePanel);
    desk.click_at(window, MIDDLE, PointerButton::Secondary);
    let expected = desk.state(|state| state.page_point(viewer, MIDDLE).unwrap());
    desk.click(window, "Add Note Here");
    desk.settle();
    assert!(desk.state(|state| state.workspace.panel_visible));
    desk.text(PANEL, "A point");
    desk.key(PANEL, Key::Escape, NONE);
    let made = notes(&desk, document);
    assert_eq!(
        (made.len(), made[0].kind, made[0].page),
        (1, Kind::Point, expected.0)
    );
    let rect = made[0].rects[0];
    assert_eq!((rect.left, rect.top), (expected.1.x, expected.1.y));
    assert_eq!((rect.left, rect.top), (rect.right, rect.bottom));
    assert_eq!(made[0].note, "A point");
    desk.click(PANEL, "Done");
    desk.click_at(window, MIDDLE + vec2(5.0, 5.0), PointerButton::Primary);
    assert_eq!(desk.state(|s| s.chosen), Some((document, made[0].id)));

    desk.run(Command::SetZoom {
        viewer,
        zoom: Zoom::Factor(0.5),
    });
    desk.settle();
    // Beside the pages there is nothing to add a note to.
    desk.click_at(window, pos2(2.0, 5.0), PointerButton::Secondary);
    assert!(desk.control(window, "Add Note Here").is_none());
}

#[test]
fn the_notes_list_goes_to_places_and_deletes() {
    let (mut desk, viewer, document) = open("/a.pdf");
    for (page, line) in [(6, 2), (0, 0)] {
        let destination = Destination { page, top: None };
        desk.run(Command::GoTo {
            viewer,
            destination,
        });
        select(&mut desk, viewer, (line, 0), (line, 8));
        desk.click(PANEL, "Highlight");
    }
    desk.click(PANEL, "Notes");
    let rows = |desk: &Desk| -> Vec<String> {
        let controls = desk.controls[&PANEL].iter();
        let mut rows: Vec<_> = controls.filter(|c| c.name.contains(", Yellow:")).collect();
        // The window lists its controls in no fixed order.
        rows.sort_by(|a, b| a.rect.top().total_cmp(&b.rect.top()));
        rows.iter().map(|c| c.name.clone()).collect()
    };
    let names = rows(&desk);
    assert_eq!(names.len(), 2);
    assert!(names[0].starts_with("Page i, Highlight, Yellow:"));
    assert!(names[1].starts_with("Page 5, Highlight, Yellow:"));
    desk.click(PANEL, &names[1]);
    assert_eq!(desk.place(viewer).0, 7);
    assert_eq!(
        desk.state(|s| s.chosen.unwrap().1),
        notes(&desk, document)[1].id
    );
    let subtab = desk.subtab(viewer);
    desk.menu(PANEL, &names[0], "Open in New Subtab");
    assert_ne!(desk.subtab(viewer), subtab);
    assert_eq!(desk.place(viewer), (1, 200.0));
    desk.menu(PANEL, &names[1], "Open in New Viewer");
    let second = desk.target();
    assert_ne!(second, viewer);
    assert_eq!(desk.place(second).0, 7);
    desk.menu(PANEL, &names[1], "Delete");
    assert_eq!(rows(&desk).len(), 1);
    assert_eq!(notes(&desk, document).len(), 1);
}

#[test]
fn thousands_of_notes_build_only_the_rows_on_screen() {
    let (mut desk, viewer, document) = open("/long-many.pdf");
    desk.click(PANEL, "Notes");
    assert_eq!(notes(&desk, document).len(), 5000);
    let rows = desk.controls[&PANEL].iter();
    let rows = rows.filter(|c| c.role == Role::ListBoxOption).count();
    assert!((3..60).contains(&rows), "{rows}");
    let drawn = desk.state(|s| s.notes[&document].on_page(100).len());
    assert_eq!(drawn, 24);
    // The list follows an annotation that is clicked on a page.
    desk.run(Command::GoTo {
        viewer,
        destination: Destination {
            page: 150,
            top: None,
        },
    });
    select_tool(&mut desk, viewer);
    let place = letter(&mut desk, viewer, 0, 10);
    desk.click_at(viewport_id(viewer), place, PointerButton::Primary);
    assert_eq!(
        desk.state(|s| s.chosen),
        Some((document, AnnotationId(3600)))
    );
    let row = desk.controls[&PANEL].iter();
    assert!(row.into_iter().any(|c| c.name.starts_with("Page 149,")));
}

#[test]
fn every_viewer_of_the_document_is_repainted() {
    let (mut desk, first, document) = open("/a.pdf");
    desk.command_key(PANEL, Key::T);
    desk.menu(PANEL, "Page i, V1", "Move to New Viewer");
    let second = desk.target();
    select_words(&mut desk, second);
    let selection = desk.state(|s| s.excerpt.as_ref().unwrap().selection);
    let effects = desk
        .shared
        .lock()
        .mark(document, selection, Kind::Highlight)
        .0;
    for viewer in [first, second] {
        let effect = reader_core::workspace::Effect::RepaintViewer(viewer);
        assert!(effects.contains(&effect));
    }
}

#[test]
fn notes_cannot_change_before_they_are_loaded() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let document = desk.document(viewer);
    desk.wait(|state| loaded(state, document));
    set(&desk.faults.hold, true);
    desk.load(viewer, "/b.pdf");
    let document = desk.document(viewer);
    select_words(&mut desk, viewer);
    assert!(says(&desk, "The notes are loading."));
    desk.click(PANEL, "Highlight");
    desk.click(PANEL, "Copy");
    assert_eq!(desk.copied.take().as_deref(), Some("The samples"));
    set(&desk.faults.hold, false);
    desk.wait(|state| loaded(state, document));
    desk.settle();
    assert!(notes(&desk, document).is_empty());
    desk.click(PANEL, "Highlight");
    assert_eq!(notes(&desk, document).len(), 1);
}

#[test]
fn a_failed_load_and_a_failed_save_can_be_retried() {
    let (mut desk, viewer, _) = open("/a.pdf");
    set(&desk.faults.loads, true);
    desk.load(viewer, "/b.pdf");
    let document = desk.document(viewer);
    desk.wait(|state| state.notes[&document].error.is_some());
    desk.settle();
    assert!(says(
        &desk,
        "The notes of b.pdf did not load: database is locked"
    ));
    set(&desk.faults.loads, false);
    desk.click(PANEL, "Retry loading the notes");
    desk.wait(|state| loaded(state, document));
    desk.settle();
    assert!(!has(&desk, "Retry loading the notes"));

    set(&desk.faults.saves, true);
    select_words(&mut desk, viewer);
    desk.click(PANEL, "Highlight");
    desk.click(PANEL, "Underline");
    desk.wait(|state| state.saving.failed.as_ref().is_some_and(|f| f.0 == 2));
    desk.settle();
    assert!(says(
        &desk,
        "Not saved: 2 changes to your notes. database or disk is full"
    ));
    desk.click(PANEL, "Retry saving");
    desk.wait(|state| !state.saving.waiting);
    assert!(desk.state(|state| state.saving.failed.is_some()));
    set(&desk.faults.saves, false);
    desk.settle();
    desk.click(PANEL, "Retry saving");
    desk.wait(saved);
    desk.settle();
    assert!(!has(&desk, "Retry saving"));
    assert_eq!(notes(&desk, document).len(), 2);
}

#[test]
fn quitting_with_unsaved_edits_asks_after_one_retry() {
    let (mut desk, viewer, document) = open("/a.pdf");
    let quitting = |state: &State| state.quitting;
    let asking = |state: &State| state.leaving.as_ref().is_some_and(|l| l.asking);
    set(&desk.faults.saves, true);
    select_words(&mut desk, viewer);
    desk.click(PANEL, "Note");
    desk.text(PANEL, "Unsaved");
    desk.run(Command::ClosePanel);
    desk.run(Command::Quit);
    desk.wait(asking);
    desk.settle();
    assert!(desk.state(|state| state.workspace.panel_visible && !state.quitting));
    assert!(says(&desk, "2 changes to your notes could not be saved"));
    desk.click(PANEL, "Cancel");
    assert!(desk.state(|state| state.leaving.is_none() && !state.quitting));
    assert_eq!(notes(&desk, document)[0].note, "Unsaved");

    // The retry works when the disk has space again.
    set(&desk.faults.saves, false);
    desk.run(Command::Quit);
    desk.wait(quitting);

    let (mut desk, viewer, _) = open("/full.pdf");
    select_words(&mut desk, viewer);
    desk.click(PANEL, "Highlight");
    desk.run(Command::CloseViewer(viewer));
    // Closing the last window quits too.
    desk.run(Command::ClosePanel);
    desk.wait(asking);
    desk.settle();
    desk.click(PANEL, "Quit Anyway");
    assert!(desk.state(quitting));
}

#[test]
fn quitting_waits_for_a_slow_store_and_says_so() {
    let (mut desk, viewer, _) = open("/a.pdf");
    select_words(&mut desk, viewer);
    set(&desk.faults.hold, true);
    desk.click(PANEL, "Highlight");
    desk.run(Command::Quit);
    desk.settle();
    assert!(!says(&desk, "Saving your notes"));
    std::thread::sleep(PATIENCE);
    desk.settle();
    assert!(says(&desk, "Saving your notes"));
    assert!(!desk.state(|state| state.quitting));
    set(&desk.faults.hold, false);
    desk.wait(|state| state.quitting);
    desk.shared.lock().close_store();
    desk.store.take().unwrap().join().unwrap();
}

#[test]
fn a_store_that_stopped_does_not_keep_the_reader_open() {
    let (mut desk, _, _) = open("/a.pdf");
    desk.shared.lock().close_store();
    desk.store.take().unwrap().join().unwrap();
    desk.wait(|state| state.saving.lost);
    assert!(desk.state(|state| state.notes.is_empty()));
    desk.run(Command::Quit);
    assert!(desk.state(|state| state.quitting));
}

#[test]
fn notes_of_an_earlier_version_wait_for_a_decision() {
    let (mut desk, viewer, document) = open("/replaced.pdf");
    assert!(says(
        &desk,
        "3 notes from an earlier version of replaced.pdf."
    ));
    assert!(notes(&desk, document).is_empty());
    desk.click(PANEL, "Show Them");
    let row = "Page 1, Strike out, Pink: Check this again text of an annotation";
    desk.click(PANEL, row);
    assert_eq!(desk.place(viewer).0, 3);

    // The store sends them again when it cannot keep the decision.
    set(&desk.faults.reviews, true);
    for button in ["Keep Separate", "Attach to This File"] {
        desk.click(PANEL, button);
        desk.wait(|state| state.error.is_some());
        desk.wait(|state| state.notes[&document].review.len() == 3);
        desk.wait(|state| loaded(state, document));
        desk.shared.lock().error = None;
        desk.settle();
    }
    set(&desk.faults.reviews, false);
    desk.click(PANEL, "Attach to This File");
    desk.wait(|state| state.notes[&document].order.len() == 3);
    desk.settle();
    assert!(!has(&desk, "Keep Separate"));

    let (mut desk, _, document) = open("/replaced.pdf");
    desk.click(PANEL, "Keep Separate");
    desk.wait(|state| loaded(state, document));
    desk.settle();
    assert!(!has(&desk, "Keep Separate"));
    assert!(notes(&desk, document).is_empty());
    desk.run(Command::CloseDocument(document));
    let viewer = desk.target();
    desk.load(viewer, "/replaced.pdf");
    let document = desk.document(viewer);
    desk.wait(|state| loaded(state, document));
    assert!(desk.state(|state| state.notes[&document].review.is_empty()));
}

#[test]
fn a_google_search_needs_a_second_action() {
    let opened = |url: &str| crate::web::OPENED.lock().unwrap().iter().any(|u| u == url);
    let (mut desk, viewer, _) = open("/a.pdf");
    select(&mut desk, viewer, (0, 4), (0, 27));
    let url = "https://www.google.com/search?q=samples%20were%20collected";
    desk.click(PANEL, "Search Google");
    assert!(says(&desk, "google.com in your browser"));
    std::thread::sleep(Duration::from_millis(50));
    assert!(!opened(url));
    // The query has the focus and can be edited.
    desk.key(PANEL, Key::End, NONE);
    desk.text(PANEL, " p\u{e3}o & more");
    desk.key(PANEL, Key::Enter, NONE);
    let edited = format!("{url}%20p%C3%A3o%20%26%20more");
    let start = Instant::now();
    while !opened(&edited) {
        assert!(start.elapsed() < Duration::from_secs(10));
    }
    assert!(!has(&desk, "Google query"));

    desk.click(PANEL, "Search Google");
    desk.key(PANEL, Key::End, NONE);
    desk.text(PANEL, " fail");
    desk.click(PANEL, "Open in Browser");
    desk.wait(|state| state.error.is_some());
    let error = desk.state(|state| state.error.clone().unwrap());
    assert!(error.starts_with("The browser could not be opened") && !error.contains("samples"));

    // A new selection drops a query that was not sent.
    desk.click(PANEL, "Search Google");
    select(&mut desk, viewer, (1, 0), (1, 9));
    assert!(!has(&desk, "Google query"));
    assert!(!opened(url));
    assert_eq!(
        copied(&mut desk, viewport_id(viewer)).as_deref(),
        Some("Figure 4")
    );
}

/// The panel at its narrowest, with everything open.
#[test]
fn the_sections_and_the_pane_share_a_small_panel() {
    for size in [vec2(320.0, 900.0), vec2(320.0, 600.0)] {
        let (mut desk, viewer, _) = open("/replaced.pdf");
        desk.sizes.insert(PANEL, size);
        desk.run(Command::SetNightMode(NightMode::On));
        for section in ["Pages", "Notes", "Search results"] {
            desk.settle();
            desk.click(PANEL, section);
        }
        select(&mut desk, viewer, (0, 0), (9, 5));
        desk.click(PANEL, "Search Google");
        desk.settle();
        let button = desk.control(PANEL, "Copy").unwrap().rect;
        assert!(button.bottom() <= size.y, "{button:?}");
        let list = desk.control(PANEL, "Chapters").unwrap().rect;
        assert!(list.bottom() < button.top());
        for control in &desk.controls[&PANEL] {
            let bar = control.role == Role::ScrollBar;
            assert!(bar || control.rect.right() <= size.x, "{}", control.name);
        }
    }
}

fn step<T>(desk: &Desk, read: impl FnOnce(Option<&Step>) -> T) -> T {
    desk.state(|state| read(state.translation().map(|t| &t.step)))
}

pub fn translated(desk: &mut Desk) {
    desk.wait(|state| {
        let step = state.translation().map(|t| &t.step);
        matches!(step, Some(Step::Done { .. } | Step::Failed(_)))
    });
    desk.settle();
}

fn enter_key(desk: &mut Desk, key: &str) {
    desk.click(PANEL, "API key");
    desk.text(PANEL, key);
    desk.key(PANEL, Key::Enter, NONE);
    desk.wait(|state| state.translator.key.is_some());
    desk.settle();
}

fn ask(desk: &mut Desk) {
    desk.click(PANEL, "Translate");
    desk.wait(|state| state.translator.key.is_some());
    desk.settle();
}

fn sent(desk: &Desk) -> Vec<(String, String)> {
    desk.sent.texts.lock().unwrap().clone()
}

#[test]
fn a_text_is_translated_only_after_the_user_sends_it() {
    let (mut desk, viewer, document) = open("/a.pdf");
    select_words(&mut desk, viewer);
    assert!(desk.state(|state| state.translator.key.is_none()));
    ask(&mut desk);
    assert!(says(&desk, "to DeepL: 11 characters") && says(&desk, "may keep the text"));
    assert!(!has(&desk, "Send to DeepL"));
    enter_key(&mut desk, "good");
    assert!(sent(&desk).is_empty());

    desk.click(PANEL, "Send to DeepL");
    translated(&mut desk);
    assert_eq!(sent(&desk), [("The samples".into(), "EN-US".into())]);
    assert!(says(&desk, "Translated from EN by DeepL"));
    desk.click(PANEL, "Copy Translation");
    assert_eq!(desk.copied.take().as_deref(), Some("[EN-US] The samples"));
    // The other buttons still act on the original.
    desk.click(PANEL, "Copy");
    assert_eq!(desk.copied.take().as_deref(), Some("The samples"));
    desk.click(PANEL, "Highlight");
    assert_eq!(notes(&desk, document)[0].text, "The samples");

    // Another language asks again and sends nothing.
    desk.click(PANEL, "Target language: English (US)");
    desk.click(PANEL, "Portuguese (Brazil)");
    assert!(step(&desk, |step| step == Some(&Step::Asking)));
    assert_eq!(sent(&desk).len(), 1);
    desk.click(PANEL, "Send to DeepL");
    translated(&mut desk);
    assert_eq!(sent(&desk)[1].1, "PT-BR");
    desk.click(PANEL, "Close Translation");
    assert!(!has(&desk, "Translated text"));
}

#[test]
fn a_translation_stays_with_its_selection() {
    let (mut desk, first, second) = Desk::two_viewers();
    select_words(&mut desk, first);
    ask(&mut desk);
    enter_key(&mut desk, "good");
    set(&desk.sent.hold, true);
    desk.click(PANEL, "Send to DeepL");
    assert!(says(&desk, "Waiting for DeepL"));
    // The answer comes while another viewer is the target.
    desk.run(Command::FocusViewer(second));
    select(&mut desk, second, (1, 0), (1, 9));
    set(&desk.sent.hold, false);
    desk.wait(|state| {
        let current = state.translator.current.as_ref();
        matches!(current.unwrap().step, Step::Done { .. })
    });
    desk.settle();
    assert!(!has(&desk, "Translated text"));
    desk.run(Command::FocusViewer(first));
    desk.settle();
    assert!(has(&desk, "Translated text"));

    select(&mut desk, first, (0, 0), (0, 2));
    assert!(!has(&desk, "Translated text"));
    let document = desk.document(first);
    desk.run(Command::CloseDocument(document));
    assert!(desk.state(|state| state.translator.current.is_none()));
}

#[test]
fn a_refused_key_can_be_replaced_and_removed() {
    let (mut desk, viewer, _) = open("/a.pdf");
    select_words(&mut desk, viewer);
    ask(&mut desk);
    enter_key(&mut desk, "wrong");
    desk.click(PANEL, "Send to DeepL");
    translated(&mut desk);
    assert!(says(&desk, "DeepL refused the key"));
    enter_key(&mut desk, "good");
    assert!(!has(&desk, "API key"));
    // Nothing is sent again without a click.
    assert_eq!(sent(&desk).len(), 1);
    desk.click(PANEL, "Send to DeepL");
    translated(&mut desk);
    assert!(has(&desk, "Translated text"));
    desk.click(PANEL, "Change Key");
    desk.click(PANEL, "Remove Key");
    desk.wait(|state| state.translator.key.is_some());
    desk.settle();
    assert!(has(&desk, "API key") && !has(&desk, "Remove Key"));
}

#[test]
fn closing_a_translation_cancels_it() {
    let (mut desk, viewer, _) = open("/a.pdf");
    select_words(&mut desk, viewer);
    ask(&mut desk);
    enter_key(&mut desk, "good");
    set(&desk.sent.hold, true);
    desk.click(PANEL, "Send to DeepL");
    desk.click(PANEL, "Close Translation");
    set(&desk.sent.hold, false);
    let canceled = Arc::clone(&desk.sent);
    desk.wait(|_| *canceled.canceled.lock().unwrap() == [1]);
    desk.settle();
    assert!(step(&desk, |step| step.is_none()));
}

#[test]
fn a_typed_key_is_never_shown_or_kept_after_closing() {
    let (mut desk, viewer, _) = open("/a.pdf");
    select_words(&mut desk, viewer);
    ask(&mut desk);
    desk.click(PANEL, "API key");
    desk.text(PANEL, "secret");
    desk.settle();
    assert!(!says(&desk, "secret"));
    desk.click(PANEL, "Close Translation");
    ask(&mut desk);
    desk.click(PANEL, "Save Key");
    // The field is empty again, so there is nothing to save.
    assert!(
        desk.state(|state| state.translator.key == Some(reader_core::services::KeyStatus::Missing))
    );
}

#[test]
fn a_note_is_stored_while_it_is_written() {
    let (mut desk, viewer, document) = open("/a.pdf");
    select_words(&mut desk, viewer);
    desk.click(PANEL, "Note");
    desk.wait(saved);
    for text in ["A long", " note"] {
        desk.text(PANEL, text);
        assert!(
            desk.shared
                .lock()
                .autosave()
                .is_some_and(|wait| wait <= AUTOSAVE)
        );
        assert!(desk.state(|state| !state.saving.waiting));
        std::thread::sleep(AUTOSAVE);
        desk.shared.autosave(&desk.ctx);
        desk.wait(saved);
        assert_eq!(desk.shared.lock().autosave(), None);
    }
    // The program ends without a chance to finish. The store has the text.
    let stored = desk.state(|state| state.draft.as_ref().unwrap().stored.clone());
    assert_eq!(stored.as_deref(), Some("A long note"));
    desk.shared.lock().draft = None;
    desk.shared.lock().load_notes(document);
    desk.wait(|state| {
        let annotations = state.workspace.documents[&document].annotations.as_ref();
        annotations.is_some_and(|a| a.in_page_order()[0].note == "A long note")
    });
}

#[test]
fn a_stored_draft_is_one_step_to_undo() {
    let (mut desk, viewer, document) = open("/a.pdf");
    select_words(&mut desk, viewer);
    desk.click(PANEL, "Note");
    for text in ["One", " two"] {
        desk.text(PANEL, text);
        std::thread::sleep(AUTOSAVE);
        desk.shared.autosave(&desk.ctx);
    }
    desk.click(PANEL, "Done");
    assert_eq!(notes(&desk, document)[0].note, "One two");
    desk.run(Command::Undo(document));
    assert_eq!(notes(&desk, document)[0].note, "");
    desk.run(Command::Undo(document));
    assert!(notes(&desk, document).is_empty());
}

#[test]
fn each_viewer_shows_its_own_selection_or_annotation() {
    let (mut desk, first, _) = open("/a.pdf");
    select_words(&mut desk, first);
    desk.click(PANEL, "Highlight");
    desk.command_key(PANEL, Key::T);
    desk.menu(PANEL, "Page i, V1", "Move to New Viewer");
    let second = desk.target();
    select(&mut desk, second, (1, 0), (1, 9));
    let place = letter(&mut desk, first, 0, 5);
    desk.click_at(viewport_id(first), place, PointerButton::Primary);
    assert_eq!(desk.target(), first);
    assert!(has(&desk, "Delete") && !has(&desk, "Copy"));
    desk.run(Command::FocusViewer(second));
    desk.settle();
    assert_eq!(excerpt(&desk).as_deref(), Some("Figure 4"));
    assert!(has(&desk, "Copy") && !has(&desk, "Delete"));
}

#[test]
fn notes_do_not_change_while_a_decision_is_stored() {
    let (mut desk, viewer, document) = open("/replaced.pdf");
    select_words(&mut desk, viewer);
    set(&desk.faults.reviews, true);
    set(&desk.faults.hold, true);
    desk.click(PANEL, "Keep Separate");
    desk.click(PANEL, "Highlight");
    assert!(notes(&desk, document).is_empty());
    set(&desk.faults.hold, false);
    desk.wait(|state| state.error.is_some() && loaded(state, document));
    desk.settle();
    desk.click(PANEL, "Highlight");
    assert_eq!(notes(&desk, document).len(), 1);
}

#[test]
fn quitting_works_while_a_note_is_written() {
    let (mut desk, viewer, document) = open("/a.pdf");
    select_words(&mut desk, viewer);
    desk.click(PANEL, "Note");
    desk.text(PANEL, "Kept");
    desk.command_key(PANEL, Key::Q);
    desk.wait(|state| state.quitting);
    assert_eq!(notes(&desk, document)[0].note, "Kept");
}

#[test]
fn a_locked_password_store_is_asked_again() {
    let (mut desk, viewer, _) = open("/a.pdf");
    let unavailable = |state: &State| {
        use reader_core::services::KeyStatus::Unavailable;
        matches!(state.translator.key, Some(Unavailable(_)))
    };
    set(&desk.sent.locked, true);
    select_words(&mut desk, viewer);
    desk.shared.lock().ask_translation();
    desk.wait(unavailable);
    set(&desk.sent.locked, false);
    desk.shared.lock().ask_translation();
    desk.wait(|state| state.translator.key == Some(reader_core::services::KeyStatus::Missing));
}
