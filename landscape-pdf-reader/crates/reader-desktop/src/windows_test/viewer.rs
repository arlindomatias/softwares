use super::*;
use crate::fake::WEB_LINK;
use reader_core::layout::PageMode;
use reader_core::workspace::{MAX_ZOOM, MIN_ZOOM, NightMode, Tool, Zoom};
use reader_core::{Colors, Destination, Rotation};

pub const MIDDLE: Pos2 = pos2(400.0, 500.0);

fn set_mode(desk: &mut Desk, viewer: ViewerId, mode: PageMode, zoom: Zoom) {
    desk.run(Command::SetPageMode { viewer, mode });
    desk.run(Command::SetZoom { viewer, zoom });
    desk.settle();
}

/// The middle of the first link to Figure 4 on the first visible page.
pub fn link(desk: &mut Desk, viewer: ViewerId) -> Pos2 {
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
fn side_arrows_turn_the_page() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    for mode in [PageMode::Continuous, PageMode::Single] {
        set_mode(&mut desk, viewer, mode, Zoom::Factor(1.0));
        desk.key(window, Key::Home, NONE);
        desk.key(window, Key::ArrowDown, NONE);
        desk.key(window, Key::ArrowRight, NONE);
        assert_eq!(desk.place(viewer), (2, 0.0));
        desk.key(window, Key::ArrowLeft, NONE);
        assert_eq!(desk.place(viewer), (1, 0.0));
        desk.key(window, Key::ArrowLeft, NONE);
        assert_eq!(desk.place(viewer), (1, 0.0));
        desk.key(window, Key::End, NONE);
        let end = desk.place(viewer);
        desk.key(window, Key::ArrowRight, NONE);
        assert_eq!(desk.place(viewer), end);
    }
    set_mode(&mut desk, viewer, PageMode::Facing, Zoom::FitPage);
    desk.key(window, Key::Home, NONE);
    desk.key(window, Key::ArrowRight, NONE);
    assert_eq!(desk.place(viewer), (3, 0.0));

    // A wide page moves sideways until its edge.
    set_mode(&mut desk, viewer, PageMode::Single, Zoom::Factor(3.0));
    desk.key(window, Key::Home, NONE);
    let mut presses = 0;
    while desk.place(viewer).0 == 1 {
        desk.key(window, Key::ArrowRight, NONE);
        presses += 1;
        assert!(presses < 100);
    }
    assert!(presses > 2, "{presses}");
    assert_eq!(desk.place(viewer), (2, 0.0));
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
    desk.wheel(window, MouseWheelUnit::Line, 1.0, Modifiers::SHIFT);
    desk.coast(window);
    assert_eq!(desk.place(viewer), (3, 0.0), "Shift still turns one row");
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
    assert!(!visible(&desk));
    for (window, shown) in [(window, true), (PANEL, false), (window, true)] {
        desk.command_key(window, Key::H);
        assert_eq!(visible(&desk), shown);
    }
    desk.click(PANEL, "Find");
    desk.command_key(PANEL, Key::H);
    assert!(visible(&desk));
    desk.key(PANEL, Key::Escape, NONE);
    desk.menu_item("Hide Control Panel");
    desk.click_at(window, pos2(5.0, 5.0), PointerButton::Secondary);
    desk.click(window, "Show Control Panel");
    assert!(visible(&desk));
    // Without a viewer nothing would be left on the screen.
    desk.run(Command::CloseViewer(viewer));
    desk.command_key(PANEL, Key::H);
    assert!(visible(&desk) && !desk.state(|state| state.quitting));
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
    let other = desk.subtab(viewer);
    desk.run(Command::ShowSubtab {
        viewer,
        subtab: reading,
    });
    desk.settle();
    let place = link(&mut desk, viewer);
    desk.click_at(window, place, PointerButton::Secondary);
    // A click in the panel would close the menu.
    desk.run(Command::ShowSubtab {
        viewer,
        subtab: other,
    });
    desk.settle();
    assert_ne!(desk.document(viewer), document);
    desk.click(window, "Open Link in New Subtab");
    assert_eq!(desk.document(viewer), document);
    assert_eq!(desk.place(viewer), (8, 0.0));
}

/// The middle left edge of a letter of the first visible page.
pub fn letter(desk: &mut Desk, viewer: ViewerId, line: u32, column: usize) -> Pos2 {
    desk.settle();
    desk.wait(|state| {
        let page = state.workspace.view(viewer).unwrap().0.anchor.page;
        state.text(viewer, page).is_some()
    });
    desk.state(|state| {
        let (subtab, document) = state.workspace.view(viewer).unwrap();
        let page = subtab.anchor.page;
        let glyphs = state.text(viewer, page).unwrap().iter();
        let rect = glyphs.filter(|g| g.line == line).nth(column).unwrap().rect;
        let mut rect = rect.unwrap();
        rect.right = rect.left + 0.1;
        let size = document.pages[page as usize];
        let rect = subtab.layout.rotation().rect(rect, size);
        state.view(viewer).unwrap().part_rect(page, rect).center()
    })
}

pub fn select_tool(desk: &mut Desk, viewer: ViewerId) {
    let tool = Tool::SelectText;
    desk.run(Command::SetTool { viewer, tool });
}

pub fn copied(desk: &mut Desk, window: ViewportId) -> Option<String> {
    desk.frame(window, vec![Event::Copy]);
    desk.copied.take()
}

#[test]
fn a_drag_selects_text_that_can_be_copied() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    select_tool(&mut desk, viewer);
    assert_eq!(copied(&mut desk, window), None);
    let (from, to) = (
        letter(&mut desk, viewer, 0, 4),
        letter(&mut desk, viewer, 1, 9),
    );
    desk.drag(window, to, from);
    let expected = "samples were collected at three sites during the same season.\nFigure 4";
    assert_eq!(copied(&mut desk, window).as_deref(), Some(expected));
    assert_eq!(desk.place(viewer), (1, 0.0));

    desk.menu(window, "Page", "Copy");
    assert_eq!(desk.copied.take().as_deref(), Some(expected));
    // Another subtab has its own selection.
    let first = desk.subtab(viewer);
    desk.command_key(window, Key::T);
    assert_eq!(copied(&mut desk, window), None);
    desk.run(Command::ShowSubtab {
        viewer,
        subtab: first,
    });
    assert_eq!(copied(&mut desk, window).as_deref(), Some(expected));
    desk.click_at(window, pos2(400.0, 100.0), PointerButton::Primary);
    assert_eq!(copied(&mut desk, window), None);
}

#[test]
fn text_is_selected_on_turned_pages_and_across_pages() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    select_tool(&mut desk, viewer);
    desk.command_key(window, Key::R);
    let from = letter(&mut desk, viewer, 1, 0);
    let to = letter(&mut desk, viewer, 1, 9);
    desk.drag(window, from, to);
    assert_eq!(copied(&mut desk, window).as_deref(), Some("Figure 4"));

    let turn = Rotation::default();
    desk.run(Command::SetRotation {
        viewer,
        rotation: turn,
    });
    desk.run(Command::GoTo {
        viewer,
        destination: Destination {
            page: 0,
            top: Some(550.0),
        },
    });
    let from = letter(&mut desk, viewer, 23, 0);
    let below = desk.state(|s| s.view(viewer).unwrap().page_rect(1).min);
    let line = (200.0 + 4.0) * reader_core::workspace::PIXELS_PER_POINT as f32;
    desk.wait(|state| state.text(viewer, 1).is_some());
    desk.drag(
        window,
        from,
        pos2(from.x + 6.0 * 8.0 / 0.75, below.y + line),
    );
    let expected = "See the Appendix for the full list of sites.\nFigure 4";
    assert_eq!(copied(&mut desk, window).as_deref(), Some(expected));
}

#[test]
fn a_page_without_text_says_so() {
    let (mut desk, viewer) = Desk::open("/plain.pdf");
    select_tool(&mut desk, viewer);
    desk.settle();
    desk.wait(|state| state.text(viewer, 0).is_some());
    desk.drag(viewport_id(viewer), MIDDLE, MIDDLE + vec2(50.0, 50.0));
    let error = desk.state(|state| state.error.clone());
    assert_eq!(error.as_deref(), Some("Page 1 has no text to select."));
}

#[test]
fn a_selection_below_the_window_scrolls() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    select_tool(&mut desk, viewer);
    let from = letter(&mut desk, viewer, 0, 0);
    desk.button(window, from, PointerButton::Primary, true);
    let below = pos2(400.0, 950.0);
    desk.frame(window, vec![Event::PointerMoved(below)]);
    (0..60).for_each(|_| desk.frame(window, vec![]));
    desk.button(window, below, PointerButton::Primary, false);
    assert!(desk.place(viewer).0 > 1 || desk.place(viewer).1 > 300.0);
    let text = copied(&mut desk, window).unwrap();
    assert!(text.starts_with("The samples") && text.lines().count() > 20);
}

#[test]
fn plus_and_minus_zoom_without_ctrl_except_while_typing() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    for window in [viewport_id(viewer), PANEL] {
        desk.key(window, Key::Plus, Modifiers::SHIFT);
        assert_eq!(desk.zoom(viewer), 1.25);
        desk.key(window, Key::Minus, NONE);
        assert_eq!(desk.zoom(viewer), 1.0);
    }
    desk.click(PANEL, "Find");
    desk.key(PANEL, Key::Plus, NONE);
    assert_eq!(desk.zoom(viewer), 1.0);
}

#[test]
fn shift_makes_the_arrows_faster() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    desk.key(window, Key::ArrowDown, NONE);
    assert_eq!(desk.place(viewer), (1, 30.0));
    desk.key(window, Key::ArrowDown, Modifiers::SHIFT);
    assert_eq!(desk.place(viewer), (1, 180.0));
    desk.key(window, Key::ArrowUp, Modifiers::SHIFT);
    assert_eq!(desk.place(viewer), (1, 30.0));
    desk.shared.lock().settings.arrow_boost = 2;
    desk.key(window, Key::ArrowDown, Modifiers::SHIFT);
    assert_eq!(desk.place(viewer), (1, 90.0));
}

#[test]
fn the_shift_wheel_setting_changes_only_that_wheel() {
    let moved = |boost: u32, unit, modifiers| {
        let (mut desk, viewer) = Desk::open("/a.pdf");
        let window = viewport_id(viewer);
        desk.shared.lock().settings.wheel_boost = boost;
        desk.frame(window, vec![Event::PointerMoved(MIDDLE)]);
        let step = if unit == MouseWheelUnit::Line {
            -2.0
        } else {
            -80.0
        };
        desk.wheel(window, unit, step, modifiers);
        desk.coast(window);
        (desk.anchor(viewer).y, desk.zoom(viewer))
    };
    let (line, point) = (MouseWheelUnit::Line, MouseWheelUnit::Point);
    let normal = moved(1, line, NONE).0;
    assert!((normal - 60.0).abs() < 1.0, "{normal}");
    assert_eq!(moved(3, line, NONE), moved(1, line, NONE));
    assert!((moved(3, line, Modifiers::SHIFT).0 - 3.0 * normal).abs() < 1.0);
    assert_eq!(moved(3, point, NONE), moved(1, point, NONE));
    let zoom = Modifiers::CTRL | Modifiers::COMMAND;
    for zoom in [zoom, zoom | Modifiers::SHIFT] {
        assert_eq!(moved(3, line, zoom), moved(1, line, zoom));
    }
}

#[test]
fn shift_makes_the_wheel_faster_and_alt_moves_it_sideways() {
    assert_eq!(crate::settings::Settings::default().wheel_boost, 2);
    let moved = |boost: u32, unit, step, modifiers| {
        let (mut desk, viewer) = Desk::open("/a.pdf");
        let window = viewport_id(viewer);
        desk.shared.lock().settings.wheel_boost = boost;
        set_mode(&mut desk, viewer, PageMode::Continuous, Zoom::Factor(3.0));
        desk.frame(window, vec![Event::PointerMoved(MIDDLE)]);
        let before = desk.anchor(viewer);
        desk.wheel(window, unit, step, modifiers);
        desk.coast(window);
        let after = desk.anchor(viewer);
        (after.x - before.x, after.y - before.y)
    };
    let (line, point) = (MouseWheelUnit::Line, MouseWheelUnit::Point);
    let (x, normal) = moved(5, line, -1.0, NONE);
    assert!(x == 0.0 && normal > 1.0, "{x} {normal}");
    for boost in [5, 2] {
        let (x, y) = moved(boost, line, -1.0, Modifiers::SHIFT);
        assert!(
            x == 0.0 && (y - normal * f64::from(boost)).abs() < 1.0,
            "{y}"
        );
    }
    let touchpad = moved(5, point, -40.0, NONE);
    assert_eq!(moved(5, point, -40.0, Modifiers::SHIFT), touchpad);
    let (x, y) = moved(5, line, -1.0, Modifiers::ALT);
    assert!(x > 1.0 && y == 0.0, "{x} {y}");
}

#[test]
fn the_scroll_bar_is_hidden_until_it_is_chosen() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    assert!(desk.control(window, "Scroll bar").is_none());
    desk.shared.lock().settings.scroll_bar = true;
    let last = desk.state(|state| state.workspace.view(viewer).unwrap().1.pages.len()) as u32;
    for mode in [PageMode::Continuous, PageMode::Single] {
        desk.run(Command::SetPageMode { viewer, mode });
        desk.settle();
        let bar = desk.control(window, "Scroll bar").unwrap().rect;
        // The handle stays under the pointer.
        let top = bar.center_top() + vec2(0.0, 5.0);
        desk.drag(window, top, bar.center_bottom());
        desk.settle();
        let view_end = desk.state(|state| state.view(viewer).unwrap().at_edge(true));
        assert!(mode == PageMode::Single || view_end);
        assert!(desk.place(viewer).0 >= last - 1, "{:?}", desk.place(viewer));
        desk.drag(window, bar.center_bottom() - vec2(0.0, 5.0), top);
        desk.settle();
        assert_eq!(desk.place(viewer), (1, 0.0));
        // The last movement and the release can share a frame.
        desk.button(window, top, PointerButton::Primary, true);
        desk.button(window, bar.center_bottom(), PointerButton::Primary, false);
        desk.settle();
        assert!(desk.place(viewer).0 >= last - 1, "{:?}", desk.place(viewer));
        desk.run(Command::GoTo {
            viewer,
            destination: Destination { page: 0, top: None },
        });
        desk.time += 1.0;
        desk.settle();
        // A click beside the handle goes there. No page is selected or panned.
        desk.click_at(window, bar.center(), PointerButton::Primary);
        let page = desk.place(viewer).0;
        assert!(page > 1 && page < last, "{page} of {last}");
        desk.run(Command::GoTo {
            viewer,
            destination: Destination { page: 0, top: None },
        });
        desk.settle();
    }
}

/// The middle of a link with this text on the first page.
fn link_named(desk: &mut Desk, viewer: ViewerId, name: &str) -> Pos2 {
    link(desk, viewer);
    desk.state(|state| {
        let (subtab, document) = state.workspace.view(viewer).unwrap();
        let links = &state.links[&(subtab.document, document.revision, 0)];
        let mut links = links.as_ref().unwrap().iter();
        let rect = links.find(|link| link.text == name).unwrap().rect;
        state.view(viewer).unwrap().part_rect(0, rect).center()
    })
}

#[test]
fn ctrl_turns_both_tools_into_an_arrow_that_follows_links() {
    use eframe::egui::CursorIcon;
    let opened = || {
        let opened = crate::web::OPENED.lock().unwrap();
        opened.iter().filter(|url| **url == WEB_LINK.1).count()
    };
    let empty = pos2(700.0, 850.0);
    for (count, tool, cursor) in [
        (0, Tool::Hand, CursorIcon::Grab),
        (1, Tool::SelectText, CursorIcon::Text),
    ] {
        let (mut desk, viewer) = Desk::open("/a.pdf");
        let window = viewport_id(viewer);
        desk.run(Command::SetTool { viewer, tool });
        let web = link_named(&mut desk, viewer, WEB_LINK.0);
        let hover = |desk: &mut Desk, place| {
            desk.frame(window, vec![Event::PointerMoved(place)]);
            desk.frame(window, vec![]);
            desk.cursor
        };
        // Without Ctrl nothing leads to the web.
        assert_eq!(hover(&mut desk, web), cursor);
        desk.click_at(window, web, PointerButton::Primary);
        std::thread::sleep(Duration::from_millis(50));
        assert_eq!(opened(), count);

        desk.hold(window, Modifiers::CTRL | Modifiers::COMMAND);
        assert_eq!(hover(&mut desk, empty), CursorIcon::Default);
        assert_eq!(hover(&mut desk, web), CursorIcon::PointingHand);
        let before = desk.anchor(viewer);
        desk.drag(window, MIDDLE, MIDDLE - vec2(0.0, 80.0));
        let selection = desk.state(|s| s.workspace.view(viewer).unwrap().0.selection);
        assert_eq!((desk.anchor(viewer), selection), (before, None));
        desk.click_at(window, web, PointerButton::Primary);
        let start = Instant::now();
        while opened() == count {
            assert!(start.elapsed() < Duration::from_secs(10));
            std::thread::sleep(Duration::from_millis(1));
        }
        assert_eq!(desk.anchor(viewer), before);
        // Links inside the document work with Ctrl too.
        let figure = link_named(&mut desk, viewer, "Figure 4");
        desk.click_at(window, figure, PointerButton::Primary);
        assert_eq!(desk.place(viewer).0, 8);

        desk.hold(window, NONE);
        assert_eq!(hover(&mut desk, empty), cursor);
    }
}

#[test]
fn f11_and_escape_change_the_full_screen_of_the_viewer() {
    let (mut desk, viewer) = Desk::open("/a.pdf");
    let window = viewport_id(viewer);
    let full = |desk: &Desk| desk.full_screen.iter().copied().collect::<Vec<_>>();
    desk.key(window, Key::Escape, NONE);
    assert!(full(&desk).is_empty());
    // Also from the panel, and never the panel itself.
    for from in [window, PANEL] {
        desk.key(from, Key::F11, NONE);
        assert_eq!(full(&desk), [window]);
        desk.key(from, Key::F11, NONE);
        assert!(full(&desk).is_empty());
    }

    let kept = desk.state(|state| state.screens[&viewer].window_size);
    desk.key(window, Key::F11, NONE);
    desk.sizes.insert(window, vec2(1920.0, 1080.0));
    desk.settle();
    let screen = desk.state(|state| state.screens[&viewer]);
    assert_eq!(screen.size, vec2(1920.0, 1080.0));
    assert_eq!(screen.window_size, kept, "the next start uses this size");

    // An open menu and a drag come first.
    desk.click_at(window, MIDDLE, PointerButton::Secondary);
    assert!(desk.control(window, "Show Control Panel").is_some());
    desk.key(window, Key::Escape, NONE);
    assert!(desk.control(window, "Show Control Panel").is_none());
    assert_eq!(full(&desk), [window]);
    desk.button(window, MIDDLE, PointerButton::Primary, true);
    desk.frame(window, vec![Event::PointerMoved(MIDDLE + vec2(0.0, 40.0))]);
    desk.key(window, Key::Escape, NONE);
    assert_eq!(full(&desk), [window]);
    desk.button(window, MIDDLE, PointerButton::Primary, false);
    desk.key(window, Key::Escape, NONE);
    assert!(full(&desk).is_empty());
}
