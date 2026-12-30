use super::*;
use reader_core::annotations::Kind;
use reader_core::layout::PageMode;
use reader_core::protocol::OpenError;
use reader_core::selection::{Caret, Selection};
use reader_core::workspace::{Document, NightMode, Tool, Zoom};
use reader_core::{Colors, Destination};

use crate::search::Status;
use crate::settings::Settings;

fn found(desk: &mut Desk, viewer: ViewerId) -> usize {
    let document = desk.document(viewer);
    desk.wait(|state| {
        let search = state.searches.get(&document);
        search.is_some_and(|search| search.status != Status::Running)
    });
    desk.settle();
    desk.state(|state| state.searches[&document].count())
}

#[test]
fn a_click_acts_on_the_viewer_that_was_the_target_when_it_started() {
    let (mut desk, first, second) = Desk::two_viewers();
    let next = desk.position(PANEL, "Next page");
    desk.button(PANEL, next, PointerButton::Primary, true);
    desk.run(Command::FocusViewer(first));
    desk.button(PANEL, next, PointerButton::Primary, false);
    assert_eq!((desk.place(first).0, desk.place(second).0), (1, 2));
}

#[test]
fn a_page_entry_acts_on_the_viewer_that_was_the_target_when_it_started() {
    let (mut desk, first, second) = Desk::two_viewers();
    desk.click(PANEL, "Page");
    desk.run(Command::FocusViewer(first));
    desk.text(PANEL, "7");
    desk.key(PANEL, Key::Enter, NONE);
    assert_eq!((desk.place(first).0, desk.place(second).0), (1, 9));
    // A second click in the focused field takes the new target.
    desk.click(PANEL, "Page");
    desk.run(Command::FocusViewer(second));
    desk.click(PANEL, "Page");
    desk.key(PANEL, Key::A, Modifiers::CTRL | Modifiers::COMMAND);
    desk.text(PANEL, "ii");
    desk.key(PANEL, Key::Enter, NONE);
    assert_eq!((desk.place(first).0, desk.place(second).0), (1, 2));
}

#[test]
fn a_page_entry_takes_labels_and_reports_unknown_pages() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    desk.enter("Page", "II");
    assert_eq!(desk.place(viewer).0, 2);
    desk.enter("Page", "12");
    assert_eq!(desk.place(viewer).0, 12);
    desk.enter("Page", "99");
    assert_eq!(desk.place(viewer).0, 12);
    let error = desk.state(|state| state.error.clone());
    assert_eq!(error.as_deref(), Some("There is no page 99."));
}

/// The controls that Tab reaches. All of them need a name and must fit.
fn names(desk: &mut Desk, width: f32) -> BTreeSet<String> {
    let clickable = [
        Role::Button,
        Role::ComboBox,
        Role::TextInput,
        Role::MultilineTextInput,
        Role::CheckBox,
    ];
    for control in &desk.controls[&PANEL] {
        if clickable.contains(&control.role) {
            assert!(!control.name.is_empty(), "{:?}", control.rect);
            assert!(control.rect.right() <= width, "{} is cut off", control.name);
        }
    }
    let mut reached = BTreeSet::new();
    for _ in 0..90 {
        desk.frame(PANEL, key_event(Key::Tab, NONE));
        desk.frame(PANEL, vec![]);
        let focused = desk.ctx.memory(|memory| memory.focused());
        let info = focused.and_then(|id| desk.ctx.read_response(id));
        let rect = info.map(|response| response.rect);
        let named = desk.controls[&PANEL]
            .iter()
            .filter(|c| Some(c.rect) == rect);
        reached.extend(named.map(|control| control.name.clone()));
    }
    reached
}

#[test]
fn every_control_has_a_name_and_tab_reaches_it() {
    for width in [320.0, 360.0, 440.0] {
        let (mut desk, viewer) = Desk::open("/a.pdf");
        desk.sizes.insert(PANEL, vec2(width, 900.0));
        // One subtab and one viewer need no choice.
        desk.command_key(PANEL, Key::T);
        desk.run(Command::OpenViewer);
        desk.run(Command::FocusViewer(viewer));
        desk.settle();
        desk.enter("Find", "figure");
        found(&mut desk, viewer);
        let mut lists = names(&mut desk, width);
        for section in ["Chapters", "Pages", "Notes"] {
            desk.click(PANEL, section);
            lists.extend(names(&mut desk, width));
        }
        desk.key(PANEL, Key::Escape, NONE);
        super::study::select_words(&mut desk, viewer);
        desk.click(PANEL, "Highlight");
        desk.click(PANEL, "Search Google");
        let mut selection = names(&mut desk, width);
        desk.click(PANEL, "Translate");
        desk.wait(|state| state.translator.key.is_some());
        desk.click(PANEL, "API key");
        desk.text(PANEL, "key");
        selection.extend(names(&mut desk, width));
        desk.click(PANEL, "Save Key");
        desk.wait(|state| state.translator.key.is_some());
        selection.extend(names(&mut desk, width));
        desk.click(PANEL, "Send to DeepL");
        super::study::translated(&mut desk);
        selection.extend(names(&mut desk, width));
        desk.key(PANEL, Key::Escape, NONE);
        desk.click(PANEL, "Note");
        let mut reached = names(&mut desk, width);
        reached.extend(lists);
        for name in [
            "Selected text",
            "Copy",
            "Highlight",
            "Underline",
            "Strike Out",
            "Note",
            "Search Google",
            "Google query",
            "Open in Browser",
            "Cancel",
            "Translate",
            "API key",
            "Keep it only until I quit",
            "Save Key",
            "Target language: English (US)",
            "Send to DeepL",
            "Change Key",
            "Translated text",
            "Copy Translation",
            "Close Translation",
        ] {
            assert!(selection.contains(name), "{name} is not in {selection:?}");
        }
        reached.extend(selection);
        for name in [
            "Menu",
            "Target viewer V1",
            "Target viewer V2",
            "a.pdf",
            "Close a.pdf",
            "Reading",
            "Close Reading",
            "New Subtab",
            "Previous page",
            "Next page",
            "Page",
            "Zoom out",
            "Zoom in",
            "Mode: Select Text",
            "Find",
            "Chapters",
            "Pages",
            "Search results",
            "Notes",
            "Chat",
            "Page i",
            "Next match",
            "Page i, Highlight, Yellow: The samples",
            "Marked text",
            "Note text",
            "Yellow",
            "Orange",
            "Delete",
            "Done",
        ] {
            assert!(reached.contains(name), "{name} is not in {reached:?}");
        }
    }
}

#[test]
fn typing_never_triggers_a_viewer_shortcut() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    desk.click(PANEL, "Find");
    let subtab = desk.subtab(viewer);
    let ctrl = Modifiers::CTRL | Modifiers::COMMAND;
    for (key, modifiers) in [
        (Key::W, ctrl),
        (Key::T, ctrl),
        (Key::R, ctrl),
        (Key::Num0, ctrl),
        (Key::End, NONE),
        (Key::PageDown, NONE),
        (Key::Space, NONE),
        (Key::F3, NONE),
    ] {
        desk.key(PANEL, key, modifiers);
    }
    assert_eq!(
        (desk.subtab(viewer), desk.place(viewer)),
        (subtab, (1, 0.0))
    );
    assert_eq!(desk.zoom(viewer), 1.0);
    // Without a text field the shortcuts work in the panel too.
    desk.key(PANEL, Key::Escape, NONE);
    desk.key(PANEL, Key::T, ctrl);
    assert_ne!(desk.subtab(viewer), subtab);
}

#[test]
fn tab_menus_work_with_the_keyboard() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    desk.command_key(PANEL, Key::T);
    let id = eframe::egui::Id::unique(("subtab", desk.subtab(viewer)));
    // The focus belongs to the window drawn last.
    desk.frame(PANEL, vec![]);
    desk.ctx.memory_mut(|memory| memory.request_focus(id));
    desk.settle();
    desk.key(PANEL, Key::F10, Modifiers::SHIFT);
    assert!(desk.control(PANEL, "Rename").is_some());
    desk.click(PANEL, "Rename");
    desk.text(PANEL, "Main text");
    desk.key(PANEL, Key::Enter, NONE);
    assert!(desk.control(PANEL, "Main text, V1").is_some());
}

#[test]
fn subtabs_have_default_names() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    desk.command_key(PANEL, Key::T);
    assert!(desk.control(PANEL, "Reading").is_some());
    desk.enter("Page", "4");
    assert!(desk.control(PANEL, "Page 4, V1").is_some());
    let first = desk.state(|s| *s.workspace.subtabs.keys().next().unwrap());
    desk.run(Command::CloseSubtab(first));
    desk.settle();
    // It is the only one now, so its tab is not shown.
    assert!(desk.control(PANEL, "Page 4, V1").is_none());
    let last = desk.subtab(viewer);
    assert_eq!(desk.state(|state| state.subtab_name(last)), "Page 4");
    assert_eq!(desk.place(viewer).0, 6);
}

#[test]
fn closing_a_document_in_two_viewers_asks_first() {
    let (mut desk, first) = Desk::open("/a.pdf");
    desk.menu(PANEL, "a.pdf", "Open in New Viewer");
    assert_eq!(desk.state(|s| s.workspace.viewers.len()), 2);
    let document = desk.document(first);
    desk.click(PANEL, "Close a.pdf");
    assert_eq!(desk.state(|s| s.workspace.documents.len()), 1);
    desk.click(PANEL, "Cancel");
    desk.menu(PANEL, "a.pdf", "Close");
    desk.click(PANEL, "Close Document");
    desk.state(|state| {
        assert!(state.workspace.documents.is_empty());
        assert!(state.links.keys().all(|(id, ..)| *id != document));
        assert!(state.searches.is_empty());
    });
}

#[test]
fn a_hidden_document_opens_in_a_new_viewer_at_its_last_subtab() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let subtab = desk.subtab(viewer);
    desk.load(viewer, "/b.pdf");
    desk.menu(PANEL, "a.pdf", "Move to New Viewer");
    let second = desk.target();
    assert_ne!(viewer, second);
    assert_eq!(desk.subtab(second), subtab);
    assert_eq!(desk.state(|s| s.workspace.subtabs.len()), 2);
}

#[test]
fn without_a_viewer_tabs_and_open_bring_one_back() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let subtab = desk.subtab(viewer);
    desk.run(Command::CloseViewer(viewer));
    desk.settle();
    desk.click(PANEL, "a.pdf");
    assert_eq!(desk.subtab(desk.target()), subtab);

    desk.run(Command::CloseViewer(desk.target()));
    desk.settle();
    let file = std::env::temp_dir().join(format!("reader-panel-{}.pdf", std::process::id()));
    std::fs::write(&file, "").unwrap();
    desk.menu_item("Open");
    assert_eq!(desk.state(|state| state.choose_file), Some(None));
    let files = [file.clone()].into_iter();
    desk.shared.open_dropped(&desk.ctx, files);
    desk.wait(|state| state.workspace.documents.len() == 2);
    let _ = std::fs::remove_file(&file);
    let viewer = desk.target();
    assert_ne!(desk.subtab(viewer), subtab);
}

#[test]
fn chapters_follow_the_page_and_open_places() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let long = "Collection of the samples at the three sites";
    desk.click(PANEL, long);
    assert_eq!(desk.place(viewer), (5, 300.0));
    desk.menu(PANEL, "Results", "Open in New Subtab");
    assert_eq!(desk.place(viewer).0, 7);
    assert!(desk.control(PANEL, "Results, V1").is_some());

    // The triangle closes the chapter. Moving on opens it again.
    desk.click(PANEL, "Methods");
    desk.click(PANEL, "Methods");
    let list = |desk: &Desk| desk.control(PANEL, long).is_some();
    assert!(list(&desk));
    let triangle = desk.control(PANEL, "Methods").unwrap().rect;
    let triangle = pos2(triangle.left() + 12.0, triangle.center().y);
    desk.click_at(PANEL, triangle, PointerButton::Primary);
    assert!(!list(&desk));
    desk.run(Command::GoTo {
        viewer,
        destination: reader_core::Destination {
            page: 5,
            top: Some(500.0),
        },
    });
    desk.settle();
    assert!(list(&desk) && desk.control(PANEL, "Wet season").is_some());
}

#[test]
fn a_pdf_without_chapters_offers_its_pages() {
    let (mut desk, viewer) = Desk::open("/plain.pdf");
    desk.click(PANEL, "Show Pages");
    desk.click(PANEL, "Page 5");
    assert_eq!(desk.place(viewer).0, 5);
}

#[test]
fn only_thumbnails_on_screen_are_kept_waiting() {
    let (mut desk, viewer) = Desk::open("/long.pdf");
    desk.click(PANEL, "Chapters");
    desk.click(PANEL, "Pages");
    desk.wait(|state| !state.tiles.pages_pending() && !state.tiles.thumbnails_missing());
    let shown = |desk: &Desk| desk.state(|state| state.tiles.thumbnails());
    let first = shown(&desk);
    assert!((6..=24).contains(&first.len()), "{}", first.len());
    desk.key(viewport_id(viewer), Key::End, NONE);
    let last = shown(&desk);
    assert!(last.iter().any(|tile| tile.page == 599));
    assert!(first.iter().all(|tile| !last.contains(tile)));
}

#[test]
fn search_results_are_listed_followed_and_kept() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    // The shortcut works from the viewer.
    desk.command_key(viewport_id(viewer), Key::F);
    desk.text(PANEL, "figure 4");
    desk.key(PANEL, Key::Enter, NONE);
    assert_eq!(found(&mut desk, viewer), 44);
    assert_eq!(desk.place(viewer), (1, 0.0));
    let current = |desk: &Desk, viewer| {
        let document = desk.document(viewer);
        desk.state(|state| state.searches[&document].current)
    };
    // Enter again goes on. The first match is already visible.
    desk.key(PANEL, Key::Enter, NONE);
    assert_eq!(current(&desk, viewer), Some((0, 0)));
    assert_eq!(desk.place(viewer), (1, 0.0));
    desk.key(PANEL, Key::Escape, NONE);
    desk.click(PANEL, "Previous match");
    assert_eq!(current(&desk, viewer), Some((11, 3)));
    let visible = |desk: &Desk| desk.state(|state| state.view(viewer).unwrap().visible_pages());
    assert!(visible(&desk).contains(&11));
    desk.key(viewport_id(viewer), Key::F3, NONE);
    assert_eq!(current(&desk, viewer), Some((0, 0)));

    let searched = desk.document(viewer);
    desk.load(viewer, "/b.pdf");
    desk.enter("Find", "nothing like this");
    assert_eq!(found(&mut desk, viewer), 0);
    desk.key(PANEL, Key::Escape, NONE);
    desk.click(PANEL, "a.pdf");
    assert_eq!(desk.document(viewer), searched);
    assert_eq!(found(&mut desk, viewer), 44);
    let row = "Figure 4 shows the change in concentration over time.";
    desk.click(PANEL, row);
    assert!(desk.control(PANEL, "Page i").is_some());
}

#[test]
fn a_match_is_shown_on_a_rotated_single_page() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let mode = PageMode::Single;
    desk.run(Command::SetPageMode { viewer, mode });
    let zoom = Zoom::Factor(3.0);
    desk.run(Command::SetZoom { viewer, zoom });
    desk.command_key(viewport_id(viewer), Key::R);
    desk.enter("Find", "list of sites");
    found(&mut desk, viewer);
    for _ in 0..12 {
        desk.key(viewport_id(viewer), Key::F3, NONE);
        desk.state(|state| {
            let (subtab, document) = state.workspace.view(viewer).unwrap();
            let search = &state.searches[&subtab.document];
            let place = search.current.unwrap();
            let rect = search.get(place).unwrap().rects[0];
            let size = document.pages[place.0 as usize];
            let rect = subtab.layout.rotation().rect(rect, size);
            assert!(
                state.view(viewer).unwrap().shows(place.0, rect),
                "{place:?}"
            );
        });
    }
}

#[test]
fn a_search_that_is_replaced_says_so() {
    let (mut desk, first, second) = Desk::two_viewers();
    let shared = Arc::clone(&desk.shared);
    let ctx = desk.ctx.clone();
    shared.update(&ctx, |state| {
        state.find(first, "the");
        state.find(second, "the")
    });
    found(&mut desk, second);
    let document = desk.document(first);
    let status = desk.state(|state| state.searches[&document].status);
    assert_eq!(status, Status::Stopped);
}

#[test]
fn layout_controls_change_only_the_target() {
    let (mut desk, first, second) = Desk::two_viewers();
    for item in ["Continuous", "Fit page", "Rotate", "Day"] {
        assert!(desk.control(PANEL, item).is_none(), "{item}");
    }
    for item in ["Fit width", "Facing pages", "Fit page", "Rotate"] {
        desk.view_item(item);
    }
    desk.click(PANEL, "Mode: Hand");
    let looks = |viewer| {
        desk.state(|state| {
            let subtab = state.workspace.view(viewer).unwrap().0;
            let turned = subtab.layout.rotation() != Default::default();
            (subtab.layout.mode(), subtab.zoom, subtab.tool, turned)
        })
    };
    assert_eq!(
        looks(second),
        (PageMode::Facing, Zoom::FitPage, Tool::SelectText, true)
    );
    assert_eq!(
        looks(first),
        (PageMode::Continuous, Zoom::Factor(1.0), Tool::Hand, false)
    );
    desk.click(PANEL, "Mode: Select Text");
    assert!(desk.control(PANEL, "Mode: Hand").is_some());
    for (item, night) in [
        ("Night", NightMode::On),
        ("Night, original pages", NightMode::OriginalPages),
        ("Day", NightMode::Off),
    ] {
        desk.view_item(item);
        assert_eq!(desk.state(|state| state.workspace.night), night);
    }
}

#[test]
fn a_shortcut_switches_between_hand_and_select_text() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let tool = |desk: &Desk| desk.state(|state| state.workspace.view(viewer).unwrap().0.tool);
    for window in [PANEL, viewport_id(viewer)] {
        desk.command_key(window, Key::M);
        assert_eq!(tool(&desk), Tool::SelectText);
        desk.command_key(window, Key::M);
        assert_eq!(tool(&desk), Tool::Hand);
    }
}

#[test]
fn a_shortcut_switches_between_day_and_night() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let night = |desk: &Desk| desk.state(|state| state.workspace.night);
    for window in [PANEL, viewport_id(viewer)] {
        desk.command_key(window, Key::I);
        assert_eq!(night(&desk), NightMode::On);
        desk.command_key(window, Key::I);
        assert_eq!(night(&desk), NightMode::Off);
    }
    desk.run(Command::SetNightMode(NightMode::OriginalPages));
    desk.command_key(PANEL, Key::I);
    assert_eq!(night(&desk), NightMode::Off);
}

#[test]
fn settings_change_in_their_window_and_survive_a_restart() {
    let folder = std::env::temp_dir().join(format!("reader-settings-{}", std::process::id()));
    let path = folder.join("settings.json");
    let (mut desk, _) = Desk::open("/a.pdf");
    desk.shared.lock().keep_settings(path.clone());
    assert_eq!(desk.state(|state| state.settings), Settings::default());
    desk.menu_item("Settings");
    for name in [
        "Scrolling with Shift and an arrow",
        "Scrolling with Shift and the wheel",
    ] {
        let sliders = desk.controls[&PANEL].iter();
        let slider = sliders.filter(|c| c.role == Role::Slider && c.name == name);
        let rect = slider.map(|c| c.rect).next().unwrap();
        let place = rect.left_center() + vec2(70.0, 0.0);
        desk.click_at(PANEL, place, PointerButton::Primary);
    }
    desk.click(PANEL, "Show the scroll bar of the page");
    desk.click(PANEL, "Close");
    assert!(
        desk.control(PANEL, "Show the scroll bar of the page")
            .is_none()
    );
    let chosen = desk.state(|state| state.settings);
    assert!(chosen.arrow_boost > 5 && chosen.wheel_boost > 2 && chosen.scroll_bar);

    let start = Instant::now();
    let restarted = || {
        let next = Desk::new(false);
        next.shared.lock().keep_settings(path.clone());
        next.state(|state| state.settings)
    };
    while restarted() != chosen {
        assert!(start.elapsed() < Duration::from_secs(10));
    }
    std::fs::write(
        &path,
        r#"{"arrow_boost": 900, "wheel_boost": 0, "wheel_speed": 3.0}"#,
    )
    .unwrap();
    let limited = restarted();
    assert_eq!((limited.arrow_boost, limited.wheel_boost), (20, 1));
    std::fs::remove_dir_all(folder).unwrap();
}

/// Wayland cannot move the focus, so the focused window passes its keys on.
#[test]
fn keys_reach_the_other_window_on_wayland() {
    keys_reach_the_other_window(true);
}

#[test]
fn keys_reach_the_other_window_when_x11_refuses_the_focus() {
    keys_reach_the_other_window(false);
}

#[test]
fn keys_typed_while_the_focus_moves_stay_in_order() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    desk.command_key(window, Key::F);
    desk.text(window, "fig");
    desk.frame(
        PANEL,
        vec![Event::WindowFocused(true), Event::Text("ure".into())],
    );
    desk.key(PANEL, Key::Enter, NONE);
    assert_eq!(found(&mut desk, viewer), 44);
}

fn keys_reach_the_other_window(wayland: bool) {
    let mut desk = Desk::new(wayland);
    let viewer = desk.target();
    desk.load(viewer, "/a.pdf");
    let window = viewport_id(viewer);
    desk.command_key(window, Key::F);
    desk.text(window, "figure");
    desk.key(window, Key::Enter, NONE);
    assert_eq!(found(&mut desk, viewer), 44);
    desk.key(window, Key::End, NONE);
    assert_eq!(desk.place(viewer), (1, 0.0), "the text field has the keys");
    desk.key(window, Key::F6, NONE);
    desk.key(window, Key::End, NONE);
    assert_eq!(desk.place(viewer).0, 12);
    // Escape in Find also returns to the page.
    desk.command_key(window, Key::F);
    desk.key(window, Key::Escape, NONE);
    desk.key(window, Key::Home, NONE);
    assert_eq!(desk.place(viewer).0, 1);
    desk.key(window, Key::End, NONE);

    // From the panel to the viewer and back.
    desk.click_at(PANEL, pos2(430.0, 890.0), PointerButton::Primary);
    desk.key(PANEL, Key::Escape, NONE);
    desk.key(PANEL, Key::F6, NONE);
    desk.key(PANEL, Key::Home, NONE);
    assert_eq!(desk.place(viewer), (1, 0.0));
    desk.key(PANEL, Key::F6, NONE);
    desk.key(PANEL, Key::ArrowDown, NONE);
    assert_eq!(desk.place(viewer), (1, 0.0));

    // A hidden panel can keep the focus. Its keys act on the viewer.
    desk.run(Command::ClosePanel);
    desk.key(PANEL, Key::ArrowDown, NONE);
    assert_eq!(desk.place(viewer), (1, 30.0));
}

#[test]
fn the_fonts_have_every_icon_and_the_letters_of_papers() {
    let (desk, _) = Desk::open("/a.pdf");
    let font = eframe::egui::FontId::default();
    for code in 0xF0000..=0xF0011 {
        let icon = char::from_u32(code).unwrap();
        assert!(
            desk.ctx.fonts_mut(|fonts| fonts.has_glyph(&font, icon)),
            "{code:x}"
        );
    }
    let letters = "a\u{e7}\u{e3}o \u{e9}\u{fc}\u{f1} \u{3b1}\u{3b2}\u{3a9} \u{25A0}\u{201C}";
    assert!(desk.ctx.fonts_mut(|fonts| fonts.has_glyphs(&font, letters)));
}

/// The list that is shown. Its title is a label.
fn section(desk: &Desk) -> Vec<&str> {
    let names = ["Chapters", "Pages", "Notes", "Search results", "Chat"];
    let shown = |name: &&str| desk.labels.iter().any(|label| label == name);
    names.into_iter().filter(shown).collect()
}

#[test]
fn each_icon_of_the_sidebar_shows_its_section_alone() {
    let (mut desk, _) = Desk::open("/a.pdf");
    assert_eq!(section(&desk), ["Chapters"]);
    for name in ["Pages", "Notes", "Search results", "Chat", "Chapters"] {
        desk.click(PANEL, name);
        assert_eq!(section(&desk), [name]);
        // A second click changes nothing.
        desk.click(PANEL, name);
        assert_eq!(section(&desk), [name]);
        assert_eq!(
            desk.control(PANEL, "Introduction").is_some(),
            name == "Chapters"
        );
    }
}

#[test]
fn the_keyboard_chooses_a_section() {
    let (mut desk, _) = Desk::open("/a.pdf");
    for (key, name) in [(Key::Enter, "Pages"), (Key::Space, "Notes")] {
        let rect = desk.control(PANEL, name).unwrap().rect;
        for _ in 0..90 {
            desk.frame(PANEL, key_event(Key::Tab, NONE));
            desk.frame(PANEL, vec![]);
            let focused = desk.ctx.memory(|memory| memory.focused());
            let response = focused.and_then(|id| desk.ctx.read_response(id));
            if response.is_some_and(|response| response.rect == rect) {
                break;
            }
        }
        desk.key(PANEL, key, NONE);
        assert_eq!(section(&desk), [name]);
    }
}

#[test]
fn subtabs_and_viewers_show_only_when_there_is_a_choice() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let has = |desk: &Desk, name| desk.control(PANEL, name).is_some();
    let choices = |desk: &Desk| (has(desk, "New Subtab"), has(desk, "Target viewer V1"));
    assert!(has(&desk, "a.pdf"));
    assert_eq!(choices(&desk), (false, false));
    desk.command_key(PANEL, Key::T);
    assert_eq!(choices(&desk), (true, false));
    desk.run(Command::OpenViewer);
    let second = desk.target();
    desk.run(Command::FocusViewer(viewer));
    desk.settle();
    assert_eq!(choices(&desk), (true, true));
    desk.run(Command::CloseViewer(second));
    desk.run(Command::CloseSubtab(desk.subtab(viewer)));
    desk.settle();
    assert_eq!(choices(&desk), (false, false));

    // The only subtab can still get a name from the menu.
    desk.click(PANEL, "Menu");
    let entries = desk.controls[&PANEL].iter();
    let mut entries = entries.filter(|c| c.name.starts_with("Navigation"));
    let name = entries.next().unwrap().name.clone();
    desk.click(PANEL, &name);
    desk.click(PANEL, "Rename Subtab");
    assert!(has(&desk, "Subtab name"));
    desk.text(PANEL, "Main text");
    desk.key(PANEL, Key::Enter, NONE);
    let subtab = desk.subtab(viewer);
    assert_eq!(desk.state(|state| state.subtab_name(subtab)), "Main text");
    assert!(!has(&desk, "Subtab name"));
}

#[test]
fn the_footer_shows_the_chapter_and_the_share_read() {
    let says = |desk: &Desk, text: &str| desk.labels.iter().any(|label| label == text);
    let (mut desk, viewer) = Desk::open("/a.pdf");
    // The list has the chapters too, but not as labels.
    assert!(says(&desk, "8% read") && !says(&desk, "Methods"));
    desk.click(PANEL, "Methods");
    let share = |page: u32| format!("{}% read", (f64::from(page) / 0.12).round());
    let page = desk.place(viewer).0;
    assert!(says(&desk, "Methods") && says(&desk, &share(page)));
    desk.key(viewport_id(viewer), Key::End, NONE);
    assert!(says(&desk, "100% read"));

    let (mut desk, viewer) = Desk::open("/plain.pdf");
    let shares = |desk: &Desk| {
        let labels = desk.labels.iter();
        labels.filter(|label| label.ends_with("% read")).count()
    };
    assert!(shares(&desk) > 0);
    assert!(!says(&desk, crate::look::icons::CHAPTER));
    desk.key(viewport_id(viewer), Key::End, NONE);
    assert!(says(&desk, "100% read"));

    let mut desk = Desk::new(false);
    desk.settle();
    assert_eq!(shares(&desk), 0);
}

#[test]
fn shortcuts_start_an_entry_for_the_viewer_they_came_from() {
    let (mut desk, first, second) = Desk::two_viewers();
    let (first_window, second_window) = (viewport_id(first), viewport_id(second));
    for (window, viewer) in [(first_window, first), (second_window, second)] {
        desk.click_at(window, pos2(5.0, 500.0), PointerButton::Primary);
        desk.command_key(window, Key::F);
        desk.text(window, "figure");
        desk.key(window, Key::Enter, NONE);
        assert_eq!(found(&mut desk, viewer), 44);
    }
    // F6 back to a field that kept the focus.
    desk.click_at(first_window, pos2(5.0, 500.0), PointerButton::Primary);
    desk.key(first_window, Key::F6, NONE);
    desk.text(first_window, " 4");
    desk.key(first_window, Key::Enter, NONE);
    found(&mut desk, first);
    let queries = desk.state(|state| {
        let searches = state.searches.values();
        searches.map(|s| s.query.clone()).collect::<Vec<_>>()
    });
    assert_eq!(queries, ["figure 4", "figure"]);
}

#[test]
fn a_panel_that_closes_while_it_gets_keys_gives_them_back() {
    for wayland in [true, false] {
        let mut desk = Desk::new(wayland);
        let viewer = desk.target();
        desk.load(viewer, "/a.pdf");
        let window = viewport_id(viewer);
        desk.command_key(window, Key::F);
        desk.run(Command::ClosePanel);
        desk.key(window, Key::ArrowDown, NONE);
        assert_eq!(desk.place(viewer), (1, 30.0));
    }
}

#[test]
fn a_key_is_released_in_the_window_that_got_the_press() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    let down = |desk: &Desk, window| desk.ctx.input_for(window, |i| i.key_down(Key::Space));
    let space = key_event(Key::Space, NONE);
    desk.frame(window, vec![space[0].clone()]);
    assert!(down(&desk, window));
    desk.key(window, Key::F6, NONE);
    desk.frame(window, vec![space[1].clone()]);
    assert!(!down(&desk, window));

    // A press that was passed on takes its release along.
    desk.frame(window, vec![space[0].clone()]);
    desk.frame(PANEL, vec![]);
    assert!(down(&desk, PANEL));
    desk.key(window, Key::F6, NONE);
    desk.frame(window, vec![space[1].clone()]);
    desk.frame(PANEL, vec![]);
    assert!(!down(&desk, PANEL));
}

#[test]
fn a_new_worker_shows_the_same_place() {
    let (mut desk, first, second) = Desk::two_viewers();
    desk.run(Command::GoTo {
        viewer: first,
        destination: Destination {
            page: 6,
            top: Some(100.0),
        },
    });
    desk.settle();
    let before = desk.anchor(first);
    let document = desk.document(first);
    desk.shared
        .update(&desk.ctx, |state| state.find(first, "crash"));
    desk.wait(|state| state.workspace.documents[&document].revision.0 == 2);
    desk.wait(|state| {
        let ready = |d: &Document| d.state == DocumentState::Ready;
        state.workspace.documents.values().all(ready) && state.tiles.cached(Colors::Original)
    });
    assert_eq!(desk.anchor(first), before);
    let error = desk.state(|state| state.error.clone().unwrap());
    assert_eq!(error, "a.pdf stopped the PDF worker. It was started again.");
    assert!(!desk.state(|state| state.worker_lost));

    // The same document again. The other one goes on.
    let other = desk.document(second);
    desk.shared
        .update(&desk.ctx, |state| state.find(first, "crash"));
    let failed = DocumentState::Failed(OpenError::Crashed);
    desk.wait(|state| state.workspace.documents[&document].state == failed);
    desk.wait(|state| state.workspace.documents[&other].state == DocumentState::Ready);

    // The reader can open it again and finds the same place.
    desk.load(first, "/a.pdf");
    assert_eq!(desk.anchor(first), before);
}

#[test]
fn a_file_that_always_crashes_is_given_up() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    desk.run(Command::Open {
        viewer,
        path: "/crash.pdf".into(),
    });
    let failed = DocumentState::Failed(OpenError::Crashed);
    desk.wait(|state| {
        let mut documents = state.workspace.documents.values();
        documents.any(|document| document.state == failed)
    });
    desk.wait(|state| {
        let mut documents = state.workspace.documents.values();
        documents.any(|document| document.state == DocumentState::Ready)
    });
    desk.settle();
    assert!(
        desk.labels
            .iter()
            .any(|l| l.contains("stopped the PDF worker twice"))
    );
}

#[test]
fn a_restart_opens_the_same_documents() {
    let (mut desk, first, second) = Desk::two_viewers();
    desk.sizes.insert(viewport_id(second), vec2(700.0, 500.0));
    desk.run(Command::GoTo {
        viewer: second,
        destination: Destination {
            page: 8,
            top: Some(60.0),
        },
    });
    desk.settle();
    let session = desk.state(State::session);
    let places = [desk.anchor(first), desk.anchor(second)];

    let mut next = Desk::new(false);
    next.shared
        .update(&next.ctx, |state| state.restore(session.clone()));
    let viewers: Vec<_> = next.state(|s| s.workspace.viewers.keys().copied().collect());
    assert_eq!(next.target(), viewers[1]);
    assert_eq!(
        next.state(|state| state.first_sizes[&viewers[1]]),
        vec2(700.0, 500.0)
    );
    next.sizes
        .insert(viewport_id(viewers[1]), vec2(700.0, 500.0));
    next.wait(|state| {
        let mut documents = state.workspace.documents.values();
        documents.all(|d| d.state == DocumentState::Ready && d.annotations.is_some())
    });
    next.settle();
    assert_eq!([next.anchor(viewers[0]), next.anchor(viewers[1])], places);
}

#[test]
fn a_file_from_another_program_opens_as_a_tab() {
    let folder = std::env::temp_dir().join(format!("outside-{}", std::process::id()));
    std::fs::create_dir_all(&folder).unwrap();
    let file = folder.join("new.pdf");
    std::fs::write(&file, "").unwrap();
    let (mut desk, first, second) = Desk::two_viewers();
    let old = desk.document(first);
    let open = |desk: &mut Desk| {
        desk.shared.open_from_outside(&desk.ctx, &file, None);
        desk.settle();
    };
    open(&mut desk);
    let new = desk.document(second);
    assert_eq!(desk.state(|state| state.workspace.documents.len()), 3);

    // Again from another window. The one that shows the file is used.
    desk.run(Command::FocusViewer(first));
    open(&mut desk);
    assert_eq!(desk.target(), second);
    assert_eq!([desk.document(first), desk.document(second)], [old, new]);

    // Without a window it gets a new one.
    desk.run(Command::CloseViewer(first));
    desk.run(Command::CloseViewer(second));
    open(&mut desk);
    let viewer = desk.target();
    assert_eq!(desk.document(viewer), new);

    std::fs::remove_dir_all(&folder).unwrap();
    open(&mut desk);
    let error = desk.state(|state| state.error.clone().unwrap());
    assert!(error.contains("new.pdf"));
}

#[test]
fn a_password_opens_a_protected_document() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    desk.run(Command::ClosePanel);
    desk.run(Command::Open {
        viewer,
        path: "/protected.pdf".into(),
    });
    let failed = |desk: &mut Desk, error: OpenError| {
        let failed = DocumentState::Failed(error);
        desk.wait(|state| state.workspace.view(viewer).unwrap().1.state == failed);
        desk.settle();
    };
    failed(&mut desk, OpenError::PasswordRequired);
    assert!(desk.state(|state| state.workspace.panel_visible));
    // The field has the keyboard.
    desk.text(PANEL, "wrong");
    desk.key(PANEL, Key::Enter, NONE);
    failed(&mut desk, OpenError::WrongPassword);
    let said = "protected.pdf: the password is wrong";
    assert!(desk.labels.iter().any(|label| label == said));
    desk.text(PANEL, "secret");
    desk.click(PANEL, "Unlock");
    let ready = |state: &State| {
        state
            .workspace
            .view(viewer)
            .unwrap()
            .1
            .annotations
            .is_some()
    };
    desk.wait(ready);
    desk.settle();
    assert!(!desk.labels.iter().any(|label| label == "PDF password"));

    // A new worker needs no second question.
    desk.shared
        .update(&desk.ctx, |state| state.find(viewer, "crash"));
    desk.wait(|state| state.worker_lost || state.error.is_some());
    desk.wait(|state| {
        let document = state.workspace.view(viewer).unwrap().1;
        document.revision.0 == 4 && document.state == DocumentState::Ready
    });

    // Marked text and names are not stored.
    let document = desk.document(viewer);
    desk.run(Command::SetTool {
        viewer,
        tool: Tool::SelectText,
    });
    desk.wait(|state| state.text(viewer, 0).is_some());
    let caret = |index| Caret { page: 0, index };
    let selected = Selection::new(caret(0), caret(9)).unwrap();
    desk.shared.update(&desk.ctx, |state| {
        state.mark(document, selected, Kind::Highlight).0
    });
    desk.settle();
    desk.state(|state| {
        let shown = &state.workspace.documents[&document];
        let notes = shown.annotations.as_ref().unwrap().in_page_order();
        assert_eq!(notes.len(), 1);
        assert!(notes[0].text.is_empty());
    });
}

#[test]
fn a_click_outside_closes_a_menu() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    let left = || vec![Event::WindowFocused(false)];
    desk.submenu("View");
    assert!(desk.control(PANEL, "Fit page").is_some());
    desk.click_at(PANEL, pos2(300.0, 700.0), PointerButton::Primary);
    assert!(desk.control(PANEL, "Fit page").is_none());
    desk.click(PANEL, "Menu");
    assert!(desk.control(PANEL, "Settings").is_some());
    desk.click_at(PANEL, pos2(300.0, 700.0), PointerButton::Primary);
    assert!(desk.control(PANEL, "Settings").is_none());
    // Another window or program gets the click.
    desk.click(PANEL, "Menu");
    desk.frame(PANEL, left());
    desk.settle();
    assert!(desk.control(PANEL, "Settings").is_none());
    // Not every system reports the focus.
    desk.click(PANEL, "Menu");
    desk.click_at(window, pos2(5.0, 5.0), PointerButton::Primary);
    assert!(desk.control(PANEL, "Settings").is_none());
    let place = pos2(5.0, 5.0);
    desk.click_at(window, place, PointerButton::Secondary);
    // The panel can report late that the viewer took the focus.
    desk.frame(PANEL, left());
    desk.settle();
    assert!(desk.control(window, "Show Control Panel").is_some());
    desk.frame(window, left());
    desk.settle();
    assert!(desk.control(window, "Show Control Panel").is_none());
    desk.click_at(window, place, PointerButton::Secondary);
    desk.click_at(PANEL, pos2(300.0, 700.0), PointerButton::Primary);
    assert!(desk.control(window, "Show Control Panel").is_none());
}

#[test]
fn the_navigation_submenu_holds_the_subtab_and_viewer_entries() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let entries = [
        "New Subtab",
        "Close Subtab",
        "Next Subtab",
        "Previous Subtab",
        "Rename Subtab",
        "Open Subtab in New Viewer",
        "Move Subtab to New Viewer",
        "New Viewer",
        "Go to Viewer F6",
    ];
    let menu_item = |desk: &Desk, name: &str| {
        let tab_button = desk.position(PANEL, "Zoom in").y;
        let entry = format!("{name} Ctrl+");
        let mut controls = desk.controls[&PANEL].iter();
        controls
            .any(|c| (c.name == name || c.name.starts_with(&entry)) && c.rect.top() > tab_button)
    };
    for width in [368.0, 417.0, 500.0] {
        desk.sizes.insert(PANEL, vec2(width, 584.0));
        desk.settle();
        desk.click(PANEL, "Menu");
        for entry in entries {
            assert!(!menu_item(&desk, entry), "{entry}");
        }
        let submenu = desk.controls[&PANEL].iter();
        let submenu = submenu.map(|c| c.name.clone());
        let submenu = submenu.filter(|name| name.starts_with("Navigation"));
        let submenu: Vec<_> = submenu.collect();
        desk.click(PANEL, &submenu[0]);
        for entry in entries {
            let entry_control = desk.controls[&PANEL].iter().rev();
            let mut entry_control =
                entry_control.filter(|c| c.name.starts_with(entry) && c.rect.right() <= width);
            assert!(entry_control.next().is_some(), "{entry} at {width}");
        }
        // It opens beside the entry, so a straight way down reaches the others.
        let button = desk.control(PANEL, &submenu[0]).unwrap().rect;
        let first = desk
            .control(PANEL, "New Subtab Ctrl+T")
            .unwrap()
            .rect
            .left_center();
        assert!(
            (first.y - button.center().y).abs() < 5.0,
            "{first} {button}"
        );
        let x = button.left() + 30.0;
        assert!(first.x > x + 20.0, "{first} {button}");
        for y in [button.center().y, desk.position(PANEL, "Shortcuts").y] {
            desk.frame(PANEL, vec![Event::PointerMoved(pos2(x, y))]);
            desk.frame(PANEL, vec![]);
        }
        let place = pos2(x, desk.position(PANEL, "Shortcuts").y);
        desk.click_at(PANEL, place, PointerButton::Primary);
        desk.settle();
        desk.click(PANEL, "Close");
    }
    desk.click(PANEL, "Menu");
    let name = desk.controls[&PANEL]
        .iter()
        .find(|c| c.name.starts_with("Navigation"));
    let name = name.unwrap().name.clone();
    desk.click(PANEL, &name);
    desk.click(PANEL, "Move Subtab to New Viewer");
    assert_ne!(desk.target(), viewer);
}

#[test]
fn view_is_a_submenu_that_fits_a_narrow_panel() {
    let (mut desk, _) = Desk::open("/a.pdf");
    desk.sizes.insert(PANEL, vec2(368.0, 584.0));
    desk.settle();
    for name in ["Open", "View"] {
        assert!(desk.control(PANEL, name).is_none(), "{name}");
    }
    desk.submenu("View");
    for item in [
        "Single page",
        "Continuous",
        "Facing pages",
        "Continuous facing",
        "Fit page",
        "Fit width",
        "Rotate",
        "Day",
        "Night",
        "Night, original pages",
    ] {
        let rect = desk.control(PANEL, item).unwrap().rect;
        assert!(rect.right() <= 368.0 && rect.bottom() <= 584.0, "{item}");
    }
}

#[test]
fn many_tabs_stay_on_one_row_with_the_menu_and_the_viewers() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    desk.sizes.insert(PANEL, vec2(368.0, 900.0));
    let long = "/a paper with a very long name about river water.pdf";
    for path in ["/b.pdf", "/c.pdf", "/d.pdf", "/e.pdf", long] {
        desk.load(viewer, path);
    }
    let rect = |desk: &Desk, name: &str| desk.control(PANEL, name).unwrap().rect;
    let in_view = |desk: &Desk, tab: &str, right: f32| {
        let (menu, tab) = (rect(desk, "Menu"), rect(desk, tab));
        assert!((menu.center().y - tab.center().y).abs() < 2.0, "{tab}");
        assert!(
            tab.left() >= menu.right() && tab.right() <= right,
            "{tab} {right}"
        );
    };
    in_view(&desk, &long[1..], 360.0);
    assert!(rect(&desk, "a.pdf").right() < rect(&desk, "Menu").right());

    // Two viewers take space from the tabs, and stay at the right.
    desk.run(Command::OpenViewer);
    let second = desk.target();
    desk.run(Command::FocusViewer(viewer));
    desk.settle();
    let badges = |desk: &Desk| ["V1", "V2"].map(|v| rect(desk, &format!("Target viewer {v}")));
    let [first, last] = badges(&desk);
    assert!((last.right() - 360.0).abs() < 2.0, "{last}");
    in_view(&desk, &long[1..], first.left());
    let documents = desk.state(|state| {
        let documents = state.workspace.documents.iter();
        documents.map(|(id, _)| *id).collect::<Vec<_>>()
    });
    desk.run(Command::ShowDocument {
        viewer,
        document: documents[0],
    });
    desk.settle();
    in_view(&desk, "a.pdf", first.left());

    // The bar below the tabs moves them. It shows only when they do not fit.
    let start = rect(&desk, "a.pdf");
    let handle = pos2(rect(&desk, "Menu").right() + 15.0, start.bottom() + 5.0);
    desk.drag(PANEL, handle, handle + vec2(200.0, 0.0));
    desk.settle();
    in_view(&desk, &long[1..], first.left());
    desk.drag(PANEL, handle + vec2(130.0, 0.0), handle - vec2(100.0, 0.0));
    desk.settle();
    assert_eq!(rect(&desk, "a.pdf"), start);

    // The wheel moves the tabs only. The keyboard brings a hidden one back.
    let menu = rect(&desk, "Menu");
    let over = desk.position(PANEL, "a.pdf");
    desk.frame(PANEL, vec![Event::PointerMoved(over)]);
    desk.wheel(PANEL, MouseWheelUnit::Point, -120.0, NONE);
    desk.coast(PANEL);
    assert!(rect(&desk, "a.pdf").left() < over.x - 60.0);
    assert_eq!(rect(&desk, "Menu"), menu);
    assert_eq!(badges(&desk), [first, last]);
    desk.click(PANEL, "Menu");
    desk.key(PANEL, Key::Escape, NONE);
    let reached = (0..20).any(|_| {
        desk.frame(PANEL, key_event(Key::Tab, NONE));
        desk.frame(PANEL, vec![]);
        let focused = desk.ctx.memory(|memory| memory.focused());
        let focused = focused.and_then(|id| desk.ctx.read_response(id));
        focused.is_some_and(|focused| focused.rect == rect(&desk, "a.pdf"))
    });
    assert!(reached);
    desk.settle();
    in_view(&desk, "a.pdf", first.left());
    desk.run(Command::CloseViewer(second));
    desk.settle();
    in_view(&desk, "a.pdf", 360.0);
}

/// The names of the open documents in the order of the tabs, on screen too.
fn tab_order(desk: &Desk) -> String {
    let names = desk.state(|state| {
        let workspace = &state.workspace;
        let paths = workspace.tabs().iter();
        let paths = paths.map(|id| workspace.documents[id].path.display().to_string());
        paths.map(|path| path[1..].to_owned()).collect::<Vec<_>>()
    });
    let places = names
        .iter()
        .map(|name| desk.control(PANEL, name).unwrap().rect.left());
    assert!(places.is_sorted(), "{names:?}");
    names.iter().map(|name| &name[..1]).collect()
}

#[test]
fn tabs_are_dragged_to_another_place() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    for path in ["/b.pdf", "/c.pdf"] {
        desk.load(viewer, path);
    }
    let shown = desk.document(viewer);
    assert_eq!(tab_order(&desk), "abc");
    let tab = |desk: &Desk, name| desk.position(PANEL, name);
    let (a, c) = (tab(&desk, "a.pdf"), tab(&desk, "c.pdf"));
    desk.drag(PANEL, a, c + vec2(15.0, 0.0));
    desk.settle();
    assert_eq!(tab_order(&desk), "bca");
    let (b, a) = (tab(&desk, "b.pdf"), tab(&desk, "a.pdf"));
    desk.drag(PANEL, a, b - vec2(15.0, 0.0));
    desk.settle();
    assert_eq!(tab_order(&desk), "abc");
    // A short drag goes back to the same place, and no drag shows another PDF.
    let b = tab(&desk, "b.pdf");
    desk.drag(PANEL, b, b + vec2(30.0, 0.0));
    desk.settle();
    assert_eq!(tab_order(&desk), "abc");
    assert_eq!(desk.document(viewer), shown);

    // Escape cancels.
    let (a, c) = (tab(&desk, "a.pdf"), tab(&desk, "c.pdf"));
    let end = c + vec2(15.0, 0.0);
    desk.button(PANEL, a, PointerButton::Primary, true);
    desk.frame(PANEL, vec![Event::PointerMoved(c)]);
    desk.frame(PANEL, vec![Event::PointerMoved(end)]);
    desk.frame(PANEL, key_event(Key::Escape, NONE));
    desk.frame(PANEL, vec![]);
    desk.button(PANEL, end, PointerButton::Primary, false);
    desk.settle();
    assert_eq!(tab_order(&desk), "abc");

    // The menu does the same.
    desk.menu(PANEL, "a.pdf", "Move Right");
    assert_eq!(tab_order(&desk), "bac");
    desk.menu(PANEL, "a.pdf", "Move Right");
    assert_eq!(tab_order(&desk), "bca");
    desk.menu(PANEL, "a.pdf", "Move Right");
    assert_eq!(tab_order(&desk), "bca");
    desk.key(PANEL, Key::Escape, NONE);
    desk.menu(PANEL, "c.pdf", "Move Left");
    assert_eq!(tab_order(&desk), "cba");
}

#[test]
fn a_tab_held_at_the_edge_scrolls_the_row() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    desk.sizes.insert(PANEL, vec2(368.0, 900.0));
    for path in ["/b.pdf", "/c.pdf", "/d.pdf", "/e.pdf", "/f.pdf", "/g.pdf"] {
        desk.load(viewer, path);
    }
    let first = desk.state(|state| state.workspace.tabs()[0]);
    desk.run(Command::ShowDocument {
        viewer,
        document: first,
    });
    desk.settle();
    let start = desk.position(PANEL, "a.pdf");
    let edge = pos2(356.0, start.y);
    desk.button(PANEL, start, PointerButton::Primary, true);
    desk.frame(PANEL, vec![Event::PointerMoved(edge)]);
    (0..120).for_each(|_| desk.frame(PANEL, vec![]));
    assert!(desk.control(PANEL, "g.pdf").unwrap().rect.right() <= 361.0);
    desk.button(PANEL, edge, PointerButton::Primary, false);
    desk.settle();
    assert_eq!(tab_order(&desk), "bcdefga");
    // The current tab stays in view.
    assert!(desk.control(PANEL, "a.pdf").unwrap().rect.right() <= 361.0);
}

#[test]
fn an_empty_panel_offers_to_open_a_file() {
    let mut desk = Desk::new(false);
    desk.settle();
    for section in ["Chapters", "Pages", "Notes", "Search results", "Chat"] {
        desk.click(PANEL, section);
        assert!(desk.control(PANEL, "Open").is_some(), "{section}");
    }
    desk.click(PANEL, "Chapters");
    let open = desk.position(PANEL, "Open");
    assert!((open.x - 244.0).abs() < 5.0, "{open}");
    assert!(open.y > 300.0 && open.y < 700.0, "{open}");
    desk.click(PANEL, "Open");
    assert!(desk.state(|state| state.choose_file.is_some()));
    desk.load(desk.target(), "/a.pdf");
    assert!(desk.control(PANEL, "Open").is_none());
}

#[test]
fn the_menu_shows_the_shortcuts_and_the_properties() {
    let mut desk = Desk::new(false);
    desk.settle();
    desk.menu_item("Document Properties");
    assert!(desk.control(PANEL, "Close").is_none());
    desk.key(PANEL, Key::Escape, NONE);

    let says = |desk: &Desk, text: &str| desk.labels.iter().any(|label| label == text);
    desk.load(desk.target(), "/a.pdf");
    desk.menu_item("Shortcuts");
    assert!(says(&desk, "Hide or show the Control Panel") && says(&desk, "Ctrl+H"));
    desk.click(PANEL, "Close");
    assert!(!says(&desk, "Hide or show the Control Panel"));

    desk.menu_item("Document Properties");
    desk.wait(|state| matches!(state.properties, Some((_, _, Some(_)))));
    desk.settle();
    for text in [
        "a.pdf",
        "1.2 MB",
        "River water",
        "Ana Lima",
        "2024-01-15 10:30 (UTC-03:00)",
        "12",
        "216 x 279 mm",
    ] {
        assert!(says(&desk, text), "{text} is not in {:?}", desk.labels);
    }
    assert!(!says(&desk, "Subject"));
    // The window grows when the answer replaces the shorter text.
    let close = desk.control(PANEL, "Close").unwrap().rect;
    assert!(close.top() > 580.0, "{close:?}");
    let document = desk.document(desk.target());
    desk.run(Command::CloseDocument(document));
    desk.settle();
    assert!(desk.control(PANEL, "Close").is_none());
}
