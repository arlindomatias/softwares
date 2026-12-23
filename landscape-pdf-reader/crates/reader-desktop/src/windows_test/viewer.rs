use super::*;
use reader_core::layout::PageMode;
use reader_core::workspace::{MAX_ZOOM, MIN_ZOOM, NightMode, Tool, Zoom};
use reader_core::{Colors, Destination, Rotation};

const MIDDLE: Pos2 = pos2(400.0, 500.0);

fn set_mode(desk: &mut Desk, viewer: ViewerId, mode: PageMode, zoom: Zoom) {
    desk.run(Command::SetPageMode { viewer, mode });
    desk.run(Command::SetZoom { viewer, zoom });
    desk.settle();
}

/// The middle of the first link to Figure 4 on the first visible page.
fn link(desk: &mut Desk, viewer: ViewerId) -> Pos2 {
    desk.wait(|state| {
        let (subtab, document) = state.workspace.view(viewer).unwrap();
        let key = (subtab.document, document.revision, subtab.anchor.page);
        matches!(state.links.get(&key), Some(Some(_)))
    });
    desk.state(|state| {
        let (subtab, document) = state.workspace.view(viewer).unwrap();
        let page = subtab.anchor.page;
        let links = &state.links[&(subtab.document, document.revision, page)];
        let mut links = links.as_ref().unwrap().iter();
        let rect = links.find(|link| link.text == "Figure 4").unwrap().rect;
        let rect = subtab
            .layout
            .rotation()
            .rect(rect, document.pages[page as usize]);
        state.view(viewer).unwrap().part_rect(page, rect).center()
    })
}

#[test]
fn keys_scroll_and_zoom() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    desk.key(window, Key::ArrowDown, NONE);
    assert_eq!(desk.place(viewer), (1, 30.0));
    desk.key(window, Key::End, NONE);
    assert_eq!(desk.place(viewer), (12, 117.0));
    desk.key(window, Key::Home, NONE);
    assert_eq!(desk.place(viewer), (1, 0.0));
    desk.key(window, Key::PageDown, NONE);
    assert_eq!(desk.place(viewer), (1, 608.0));
    desk.command_key(window, Key::Plus);
    assert_eq!(desk.zoom(viewer), 1.25);
    assert_eq!(desk.place(viewer), (1, 608.0));
    desk.command_key(window, Key::Minus);
    assert_eq!(desk.zoom(viewer), 1.0);
    desk.command_key(window, Key::R);
    let rotation = desk.state(|s| s.workspace.view(viewer).unwrap().0.layout.rotation());
    assert_eq!(rotation, Rotation::new(1));
}

#[test]
fn the_wheel_scrolls_and_zooms_around_the_pointer_with_ctrl() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    let pointer = pos2(500.0, 300.0);
    desk.frame(window, vec![Event::PointerMoved(pointer)]);
    desk.wheel(window, MouseWheelUnit::Point, -200.0, NONE);
    desk.coast(window);
    assert_eq!(desk.place(viewer), (1, 150.0));
    let below = |desk: &Desk| desk.state(|s| s.view(viewer).unwrap().page_at(pointer).unwrap());
    let before = below(&desk);
    let ctrl = Modifiers::CTRL | Modifiers::COMMAND;
    desk.wheel(window, MouseWheelUnit::Point, 150.0, ctrl);
    desk.coast(window);
    assert!(desk.zoom(viewer) > 1.3, "{}", desk.zoom(viewer));
    let after = below(&desk);
    assert_eq!(before.0, after.0);
    // The page was centered before, so only its height is free to stay.
    assert!((before.1.y - after.1.y).abs() < 2.0, "{before:?} {after:?}");
}

#[test]
fn one_page_modes_turn_at_the_edges() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    set_mode(&mut desk, viewer, PageMode::Single, Zoom::Factor(1.0));
    desk.key(window, Key::PageDown, NONE);
    assert_eq!(desk.place(viewer), (1, 117.0));
    desk.key(window, Key::PageDown, NONE);
    assert_eq!(desk.place(viewer), (2, 0.0));
    // Backwards the end of the page comes first.
    desk.key(window, Key::PageUp, NONE);
    assert_eq!(desk.place(viewer), (1, 117.0));

    set_mode(&mut desk, viewer, PageMode::Facing, Zoom::FitPage);
    desk.frame(window, vec![Event::PointerMoved(MIDDLE)]);
    desk.coast(window);
    for _ in 0..10 {
        desk.wheel(window, MouseWheelUnit::Point, -120.0, NONE);
    }
    desk.coast(window);
    assert_eq!(desk.place(viewer), (3, 0.0), "one flick turns one row");
    desk.wheel(window, MouseWheelUnit::Line, -1.0, NONE);
    desk.wheel(window, MouseWheelUnit::Line, -1.0, NONE);
    desk.coast(window);
    assert_eq!(desk.place(viewer), (7, 0.0), "each notch turns one row");
    desk.wheel(window, MouseWheelUnit::Line, 1.0, NONE);
    desk.coast(window);
    assert_eq!(desk.place(viewer), (5, 0.0));
}

#[test]
fn fits_follow_the_window_and_keep_the_position() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    desk.run(Command::GoTo {
        viewer,
        destination: reader_core::Destination {
            page: 6,
            top: Some(300.0),
        },
    });
    desk.command_key(window, Key::Num2);
    let wide = desk.zoom(viewer);
    desk.sizes.insert(window, vec2(450.0, 700.0));
    desk.settle();
    assert!((desk.zoom(viewer) / wide - 0.5).abs() < 0.01);
    assert_eq!(desk.place(viewer), (7, 300.0));
}

#[test]
fn the_tool_and_space_decide_what_a_drag_does() {
    let (mut desk, viewer) = Desk::open("/plain.pdf");
    let window = viewport_id(viewer);
    let up = MIDDLE - vec2(0.0, 80.0);
    desk.drag(window, MIDDLE, up);
    assert_eq!(desk.place(viewer), (1, 60.0));
    desk.run(Command::SetTool {
        viewer,
        tool: Tool::SelectText,
    });
    desk.drag(window, MIDDLE, up);
    assert_eq!(desk.place(viewer), (1, 60.0));
    let space = key_event(Key::Space, NONE);
    desk.frame(window, vec![space[0].clone()]);
    desk.drag(window, MIDDLE, up);
    desk.frame(window, vec![space[1].clone()]);
    assert_eq!(desk.place(viewer), (1, 120.0));
    let tool = desk.state(|s| s.workspace.view(viewer).unwrap().0.tool);
    assert_eq!(tool, Tool::SelectText);
    desk.drag(window, MIDDLE, up);
    assert_eq!(desk.place(viewer), (1, 120.0));
}

#[test]
fn a_click_follows_a_link_but_a_drag_pans() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    for tool in [Tool::Hand, Tool::SelectText] {
        desk.run(Command::SetTool { viewer, tool });
        desk.settle();
        let place = link(&mut desk, viewer);
        desk.click_at(window, place, PointerButton::Primary);
        assert_eq!(desk.place(viewer), (8, 0.0));
        desk.key(window, Key::ArrowLeft, Modifiers::ALT);
        assert_eq!(desk.place(viewer), (1, 0.0));
    }
    desk.run(Command::SetTool {
        viewer,
        tool: Tool::Hand,
    });
    let place = link(&mut desk, viewer);
    desk.drag(window, place, place - vec2(0.0, 80.0));
    assert_eq!(desk.place(viewer), (1, 60.0));
}

#[test]
fn links_are_found_on_rotated_pages() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    desk.command_key(viewport_id(viewer), Key::R);
    desk.command_key(viewport_id(viewer), Key::Num2);
    let place = link(&mut desk, viewer);
    desk.click_at(viewport_id(viewer), place, PointerButton::Primary);
    assert_eq!(desk.place(viewer).0, 8);
}

/// Steps 1 to 5 of the plan, with the page numbers of the fake document.
#[test]
fn a_figure_opens_beside_the_text_and_both_stay_independent() {
    let (mut desk, first) = Desk::open("/a.pdf");
    let window = viewport_id(first);
    desk.enter("Page", "3");
    desk.key(window, Key::ArrowDown, NONE);
    let reading = desk.subtab(first);
    let before = desk.anchor(first);
    assert_eq!(desk.place(first), (5, 30.0));

    let place = link(&mut desk, first);
    desk.click_at(window, place, PointerButton::Secondary);
    desk.click(window, "Open Link in New Subtab");
    assert_eq!(desk.place(first), (8, 0.0));
    assert!(desk.control(PANEL, "Figure 4, V1").is_some());

    desk.menu(PANEL, "Figure 4, V1", "Move to New Viewer");
    let second = desk.target();
    assert_ne!(first, second);
    assert_eq!((desk.subtab(first), desk.anchor(first)), (reading, before));
    assert_eq!(desk.place(second), (8, 0.0));

    desk.click(PANEL, "Zoom in");
    assert_eq!((desk.zoom(first), desk.zoom(second)), (1.0, 1.25));

    desk.click_at(window, place, PointerButton::Secondary);
    desk.click(window, "Open Link in New Viewer");
    assert_eq!(desk.state(|s| s.workspace.viewers.len()), 3);
    assert_eq!((desk.subtab(first), desk.anchor(first)), (reading, before));
}

#[test]
fn clicks_and_keys_target_the_viewer_but_hovering_does_not() {
    let (mut desk, first, second) = Desk::two_viewers();
    let window = viewport_id(first);
    desk.frame(window, vec![Event::PointerMoved(MIDDLE)]);
    assert_eq!(desk.target(), second);
    desk.click_at(window, MIDDLE, PointerButton::Primary);
    assert_eq!(desk.target(), first);
    desk.run(Command::FocusViewer(second));
    desk.key(window, Key::ArrowDown, NONE);
    assert_eq!(desk.target(), first);
}

#[test]
fn the_shortcut_and_the_context_menu_show_the_panel() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    let visible = |desk: &Desk| desk.state(|state| state.workspace.panel_visible);
    let modifiers = Modifiers::CTRL | Modifiers::COMMAND | Modifiers::SHIFT;
    desk.run(Command::ClosePanel);
    assert!(!visible(&desk));
    desk.key(window, Key::P, modifiers);
    assert!(visible(&desk));
    desk.run(Command::ClosePanel);
    desk.click_at(window, pos2(5.0, 5.0), PointerButton::Secondary);
    desk.click(window, "Show Control Panel");
    assert!(visible(&desk));
}

#[test]
fn subtab_shortcuts_switch_add_and_close() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    let first = desk.subtab(viewer);
    desk.command_key(window, Key::T);
    let second = desk.subtab(viewer);
    assert_ne!(first, second);
    desk.command_key(window, Key::Tab);
    assert_eq!(desk.subtab(viewer), first);
    let modifiers = Modifiers::CTRL | Modifiers::COMMAND | Modifiers::SHIFT;
    desk.key(window, Key::Tab, modifiers);
    assert_eq!(desk.subtab(viewer), second);
    // A subtab in another viewer is skipped.
    desk.run(Command::MoveToNewViewer(first));
    desk.command_key(window, Key::Tab);
    assert_eq!(desk.subtab(viewer), second);
    desk.command_key(window, Key::W);
    assert_eq!(desk.state(|s| s.workspace.subtabs.len()), 1);
}

#[test]
fn every_visible_tile_arrives_at_every_zoom_and_in_the_night() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let settled = |state: &State| {
        let missing = state.tiles.pages_pending();
        !missing && state.tiles.cached(state.colors())
    };
    for zoom in [0.3, 2.0, 5.0] {
        let zoom = Zoom::Factor(zoom);
        desk.run(Command::SetZoom { viewer, zoom });
        desk.settle();
        desk.wait(settled);
    }
    let before = desk.anchor(viewer);
    desk.run(Command::SetNightMode(NightMode::OriginalPages));
    assert_eq!(desk.state(State::colors), Colors::Original);
    assert_eq!(desk.ctx.theme(), eframe::egui::Theme::Dark);
    desk.run(Command::SetNightMode(NightMode::On));
    desk.settle();
    desk.wait(settled);
    assert_eq!(desk.state(State::colors), Colors::Night);
    assert_eq!(desk.anchor(viewer), before);
}

#[test]
fn zooming_past_the_limits_keeps_the_position() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    let destination = Destination {
        page: 5,
        top: Some(100.0),
    };
    for (zoom, wheel) in [(MIN_ZOOM, -1.0), (MAX_ZOOM, 1.0)] {
        desk.run(Command::GoTo {
            viewer,
            destination,
        });
        let zoom = Zoom::Factor(zoom);
        desk.run(Command::SetZoom { viewer, zoom });
        desk.settle();
        let before = desk.anchor(viewer);
        desk.frame(window, vec![Event::PointerMoved(MIDDLE)]);
        desk.wheel(window, MouseWheelUnit::Line, wheel, Modifiers::CTRL);
        desk.coast(window);
        let after = desk.anchor(viewer);
        assert_eq!(after.page, before.page);
        assert!((after.y - before.y).abs() < 0.01, "{before:?} {after:?}");
    }
}

#[test]
fn a_link_menu_keeps_its_document_when_the_viewer_changes() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    let (document, reading) = (desk.document(viewer), desk.subtab(viewer));
    desk.load(viewer, "/b.pdf");
    desk.run(Command::ShowSubtab {
        viewer,
        subtab: reading,
    });
    desk.settle();
    let place = link(&mut desk, viewer);
    desk.click_at(window, place, PointerButton::Secondary);
    desk.click(PANEL, "b.pdf");
    assert_ne!(desk.document(viewer), document);
    desk.click(window, "Open Link in New Subtab");
    assert_eq!(desk.document(viewer), document);
    assert_eq!(desk.place(viewer), (8, 0.0));
}
