//! The rows at the top of the Control Panel: files, tabs, navigation and tools.

use std::sync::Arc;

use eframe::egui::containers::menu::{MenuConfig, SubMenu, SubMenuButton};
use eframe::egui::style::{ScrollAnimation, ScrollStyle};
use eframe::egui::{
    self, Align, Align2, Button, ComboBox, Context, CursorIcon, Id, Key, Label, Layout, Modal,
    PointerButton, Popup, Rect, Response, RichText, Role, ScrollArea, Sense, Slider, Stroke,
    TextEdit, TextStyle, TextWrapMode, UiBuilder, UiKind, UiStackInfo, WidgetInfo, WidgetText,
    pos2, vec2,
};
use reader_core::layout::PageMode;
use reader_core::protocol::{OpenError, Password};
use reader_core::workspace::{Command, DocumentState, Effect, NightMode, Tool, Zoom};
use reader_core::{Destination, DocumentId, SubtabId, ViewerId};

use crate::chat_pane;
use crate::input::{Action, ZOOM_STEP, act, all_shortcuts, key_actions, keys};
use crate::list::context_menu;
use crate::look::icons;
use crate::notes::PATIENCE;
use crate::search::Search;
use crate::sections::Sections;
use crate::settings::{ARROW_BOOST, WHEEL_SPEED};
use crate::state::{self, Shared, Side, State, file_name, page_label};
use crate::study::{self, Study};

/// Work to do after the panel is drawn, when the state is unlocked.
type Job = Box<dyn FnOnce(&Arc<Shared>, &Context)>;

/// The width of the sidebar and the space around the rest.
const SIDEBAR: f32 = 48.0;
const MARGIN: f32 = 8.0;
/// The width that **Menu** needs beside its submenu.
const MENU_SPACE: f32 = 340.0;
const TAB_WIDTH: f32 = 170.0;
/// The space in a tab around its title: the left padding and the close button.
const TAB_PADDING: f32 = 7.0;
const TAB_CLOSE: f32 = 22.0;
/// Rows of subtabs shown before they scroll.
const TAB_ROWS: f32 = 3.0;

/// A window over the panel.
#[derive(Clone, Copy)]
enum Dialog {
    Settings,
    Shortcuts,
    Properties(DocumentId),
}

/// The top row scrolls to the current tab and viewer when one of these changes.
#[derive(Default, PartialEq)]
struct Top {
    document: Option<DocumentId>,
    viewer: Option<ViewerId>,
    /// The place of the current tab and the number of tabs.
    place: Option<usize>,
    documents: usize,
    width: f32,
}

#[derive(Default)]
pub struct Panel {
    /// The target when the pointer was last pressed in the panel.
    pressed: Option<ViewerId>,
    page: Field,
    find: Field,
    /// Whose query is in the Find field.
    find_document: Option<DocumentId>,
    renaming: Option<(SubtabId, String)>,
    /// A document that waits for a confirmation to close.
    closing: Option<DocumentId>,
    dialog: Option<Dialog>,
    /// The subtab last scrolled into view in the tab row.
    shown: Option<SubtabId>,
    /// What the top row looked like when it last scrolled to the current tab.
    top: Top,
    sections: Sections,
    study: Study,
    /// A locked document and what was typed for it.
    password: (Option<DocumentId>, String),
}

/// What the parts of the panel read and change.
pub struct Cx<'a> {
    pub state: &'a mut State,
    pub target: Option<ViewerId>,
    pub jobs: &'a mut Vec<Job>,
}

impl Cx<'_> {
    pub fn run(&mut self, command: Command) {
        self.jobs
            .push(Box::new(move |shared, ctx| shared.run(ctx, command)));
    }

    /// For commands that open a viewer first when there is none.
    fn run_in(&mut self, command: impl FnOnce(ViewerId) -> Command + 'static) {
        let target = self.target;
        self.jobs.push(Box::new(move |shared, ctx| {
            shared.run_in(ctx, target, command)
        }));
    }

    pub fn update(&mut self, change: impl FnOnce(&mut State) -> Vec<Effect> + 'static) {
        self.jobs
            .push(Box::new(move |shared, ctx| shared.update(ctx, change)));
    }

    pub fn act(&mut self, action: Action) {
        let target = self.target;
        self.jobs.push(Box::new(move |shared, ctx| {
            act(shared, ctx, Side::Panel, target, action);
        }));
    }

    pub fn go_to(&mut self, destination: Destination) {
        if let Some(viewer) = self.target {
            self.run(Command::GoTo {
                viewer,
                destination,
            });
        }
    }

    /// The search of the target's document.
    pub fn search(&self) -> Option<(DocumentId, &Search)> {
        let (subtab, _) = self.state.workspace.view(self.target?)?;
        let search = self.state.searches.get(&subtab.document)?;
        Some((subtab.document, search))
    }
}

/// Text being edited, and the target when editing started.
#[derive(Default)]
struct Field {
    text: String,
    viewer: Option<ViewerId>,
}

impl Field {
    /// Returns whether Enter was pressed.
    fn show(
        &mut self,
        ui: &mut egui::Ui,
        (id, name, hint): (&str, &str, &str),
        width: f32,
        enabled: bool,
        target: Option<ViewerId>,
    ) -> (Response, bool) {
        let edit = TextEdit::singleline(&mut self.text)
            .id(Id::unique(id))
            .hint_text(hint)
            .desired_width(width);
        let response = ui.add_enabled(enabled, edit);
        set_name(&response, name);
        // A click in a field that kept its focus also starts a new edit.
        if response.gained_focus() || response.clicked() {
            self.viewer = target;
        }
        let entered = response.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));
        (response, entered)
    }
}

impl Panel {
    pub fn show(&mut self, ui: &mut egui::Ui, shared: &Arc<Shared>) {
        let ctx = ui.ctx().clone();
        ui.spacing_mut().item_spacing = vec2(5.0, 5.0);
        let mut jobs: Vec<Job> = Vec::new();
        let mut state = shared.lock();
        let current = state.workspace.target();
        // A click acts on the viewer that was the target when the button went down.
        let clicking = ctx.input(|i| {
            if i.pointer.any_pressed() {
                self.pressed = current;
            }
            i.pointer.any_down() || i.pointer.any_released()
        });
        let target = if clicking { self.pressed } else { current };
        let mut cx = Cx {
            state: &mut state,
            target,
            jobs: &mut jobs,
        };
        if self.closing.is_none() && self.dialog.is_none() && cx.state.leaving.is_none() {
            for action in key_actions(&ctx, Side::Panel) {
                cx.act(action);
            }
        }
        let entered = |i: &egui::InputState| i.events.contains(&egui::Event::WindowFocused(true));
        if std::mem::take(&mut cx.state.panel_entered) || ctx.input(entered) {
            for field in [&mut self.find, &mut self.page] {
                field.viewer = target;
            }
        }
        self.take_focus(&ctx, &mut cx);

        let whole = ui.max_rect();
        let (side, main) = whole.split_left_right_at_x(whole.left() + SIDEBAR);
        let visuals = ui.visuals();
        let (fill, line) = (
            visuals.faint_bg_color,
            visuals.widgets.noninteractive.bg_stroke,
        );
        ui.painter().rect_filled(side, 0.0, fill);
        ui.painter().vline(side.right(), side.y_range(), line);
        let icons = side.shrink2(vec2(6.0, MARGIN));
        ui.scope_builder(UiBuilder::new().max_rect(icons), |ui| {
            self.sections.sidebar(ui);
        });
        ui.scope_builder(UiBuilder::new().max_rect(main.shrink(MARGIN)), |ui| {
            self.content(ui, &mut cx, current);
        });
        self.confirm_close(&ctx, &mut cx);
        self.show_dialog(&ctx, &mut cx);
        confirm_quit(&ctx, &mut cx);
        drop(state);
        for job in jobs {
            job(shared, &ctx);
        }
    }

    /// Everything beside the sidebar.
    fn content(&mut self, ui: &mut egui::Ui, cx: &mut Cx, current: Option<ViewerId>) {
        self.top_row(ui, cx, current);
        self.subtabs(ui, cx);
        ui.separator();
        self.navigation(ui, cx);
        self.tools(ui, cx);
        status(ui, cx);
        self.unlock(ui, cx);
        self.notices(ui, cx);
        ui.add_space(2.0);
        let mut area = ui.available_rect_before_wrap();
        if let Some(progress) = progress(cx) {
            let row = ui.spacing().interact_size.y;
            let line = area.with_min_y(area.bottom() - row);
            ui.scope_builder(UiBuilder::new().max_rect(line), |ui| footer(ui, &progress));
            area.max.y -= row + ui.spacing().item_spacing.y;
        }
        let (lists, study) =
            area.split_top_bottom_at_y(area.bottom() - self.study.height(area.height()));
        ui.scope_builder(UiBuilder::new().max_rect(lists), |ui| {
            self.sections.show(ui, cx);
        });
        ui.scope_builder(UiBuilder::new().max_rect(study), |ui| {
            self.study.show(ui, cx);
        });
    }

    /// Focuses the field that a shortcut asked for.
    fn take_focus(&mut self, ctx: &Context, cx: &mut Cx) {
        let id = match cx.state.focus_field.take() {
            Some(state::Field::Find) => {
                let query = Id::unique("find");
                select_all(ctx, query, &self.find.text);
                query
            }
            Some(state::Field::Note) => match cx.state.chosen {
                Some(chosen) => study::note_field(chosen),
                None => return,
            },
            Some(state::Field::Question) => chat_pane::question_field(),
            Some(state::Field::Password) => Id::unique("password"),
            None => return,
        };
        ctx.memory_mut(|memory| memory.request_focus(id));
    }

    /// Asks for the password of the target's document. It is never stored.
    fn unlock(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        let view = cx.target.and_then(|viewer| cx.state.workspace.view(viewer));
        let locked = view.and_then(|(subtab, document)| match &document.state {
            DocumentState::Failed(error) if error.needs_password() => Some(subtab.document),
            _ => None,
        });
        if self.password.0 != locked {
            self.password = (locked, String::new());
        }
        let Some(document) = locked else {
            return;
        };
        ui.horizontal(|ui| {
            let edit = TextEdit::singleline(&mut self.password.1)
                .id(Id::unique("password"))
                .password(true)
                .hint_text("Password")
                .desired_width(200.0);
            let response = ui.add(edit);
            set_name(&response, "PDF password");
            let entered = response.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));
            let some = !self.password.1.is_empty();
            let clicked = ui.add_enabled(some, Button::new("Unlock")).clicked();
            if some && (entered || clicked) {
                let password = Password(std::mem::take(&mut self.password.1));
                cx.update(move |state| state.unlock(document, password));
            }
        });
    }

    /// **Menu**, the document tabs and the viewers. Only the tabs and viewers scroll.
    fn top_row(&mut self, ui: &mut egui::Ui, cx: &mut Cx, current: Option<ViewerId>) {
        ui.horizontal_top(|ui| {
            let mut menu = ui.button(format!("{} Menu", icons::MENU));
            set_name(&menu, "Menu");
            // In a narrow panel it opens more to the left, so its submenu fits.
            let left = (ui.ctx().content_rect().right() - MENU_SPACE).max(MARGIN);
            menu.interact_rect.min.x = menu.interact_rect.min.x.min(left);
            let config = MenuConfig::find(ui);
            let info = UiStackInfo::new(UiKind::Menu);
            Popup::menu(&menu)
                .info(info.with_tag_value(MenuConfig::MENU_CONFIG_TAG, config))
                .show(|ui| self.menu(ui, cx));

            let free = ui.available_width();
            let badges = cx.state.badges.iter();
            let mut badges: Vec<_> = badges.map(|(v, badge)| (*v, format!("V{badge}"))).collect();
            if badges.len() < 2 {
                badges.clear();
            }
            let gap = ui.spacing().item_spacing.x;
            let padding = 2.0 * ui.spacing().button_padding.x;
            let widths = badges.iter().map(|(_, text)| {
                let text = RichText::new(text).strong();
                let text = WidgetText::from(text);
                let size = text.into_galley(ui, None, f32::INFINITY, TextStyle::Button);
                size.size().x + padding + gap
            });
            let viewers = widths.sum::<f32>().min(free / 2.0).ceil();

            let view = cx.target.and_then(|viewer| cx.state.workspace.view(viewer));
            let document = view.map(|(subtab, _)| subtab.document);
            let mut tabs = cx.state.workspace.tabs().iter();
            let top = Top {
                document,
                place: tabs.position(|id| Some(*id) == document),
                viewer: current,
                documents: cx.state.workspace.documents.len(),
                width: free - viewers,
            };
            let moved = top != self.top;
            self.top = top;
            strip(ui, "documents", free - viewers, |ui| {
                self.document_tabs(ui, cx, free - viewers, moved);
            });
            if badges.is_empty() {
                return;
            }
            strip(ui, "viewers", viewers - gap, |ui| {
                for (viewer, text) in badges {
                    let chosen = current == Some(viewer);
                    let response = ui.add(toggle(chosen, RichText::new(&text).strong()));
                    set_name(&response, &format!("Target viewer {text}"));
                    if (moved && chosen) || response.gained_focus() {
                        ui.scroll_to_rect_animation(response.rect, None, ScrollAnimation::none());
                    }
                    if response.on_hover_text("Target viewer").clicked() {
                        cx.jobs.push(Box::new(move |shared, ctx| {
                            shared.run(ctx, Command::FocusViewer(viewer));
                        }));
                    }
                }
            });
        });
    }

    fn menu(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        let shown = cx.target.and_then(|viewer| {
            let subtab = cx.state.workspace.viewers.get(&viewer)?.subtab?;
            Some((subtab, cx.state.workspace.subtabs.get(&subtab)?.document))
        });
        let item = |ui: &mut egui::Ui, enabled, text: &str, action: Action| {
            let button = Button::new(text).shortcut_text(keys(ui.ctx(), action));
            ui.add_enabled(enabled, button).clicked()
        };
        if item(ui, true, "Open", Action::Open) {
            cx.act(Action::Open);
        }
        ui.separator();
        let any = shown.is_some();
        let history = shown.and_then(|(_, document)| {
            cx.state.can_annotate(document).ok()?;
            let document = cx.state.workspace.documents.get(&document)?;
            let annotations = document.annotations.as_ref()?;
            Some((annotations.can_undo(), annotations.can_redo()))
        });
        let (undo, redo) = history.unwrap_or_default();
        // A note that is being written can be undone too.
        let undo = undo || cx.state.draft.is_some();
        for (enabled, text, action) in [(undo, "Undo", Action::Undo), (redo, "Redo", Action::Redo)]
        {
            if item(ui, enabled, text, action) {
                cx.act(action);
            }
        }
        ui.separator();
        submenu(ui, "View", |ui| view_menu(ui, cx));
        submenu(ui, "Navigation", |ui| {
            let actions = [
                ("New Subtab", Action::NewSubtab),
                ("Close Subtab", Action::CloseSubtab),
                ("Next Subtab", Action::SwitchSubtab { forward: true }),
                ("Previous Subtab", Action::SwitchSubtab { forward: false }),
            ];
            for (text, action) in actions {
                if item(ui, any, text, action) {
                    cx.act(action);
                }
            }
            if let Some((subtab, _)) = shown {
                if ui.button("Rename Subtab").clicked() {
                    self.rename(ui.ctx(), cx, subtab);
                }
                if ui.button("Open Subtab in New Viewer").clicked() {
                    cx.run(in_new_viewer(subtab));
                }
                if ui.button("Move Subtab to New Viewer").clicked() {
                    cx.run(Command::MoveToNewViewer(subtab));
                }
            }
            ui.separator();
            if ui.button("New Viewer").clicked() {
                cx.run(Command::OpenViewer);
            }
            if item(ui, any, "Go to Viewer", Action::SwitchWindow) {
                cx.act(Action::SwitchWindow);
            }
        });
        ui.separator();
        let ready = shown.map(|(_, id)| id).filter(|id| {
            let document = cx.state.workspace.documents.get(id);
            document.is_some_and(|d| d.state == DocumentState::Ready && !d.pages.is_empty())
        });
        let button = Button::new("Document Properties");
        if ui.add_enabled(ready.is_some(), button).clicked() {
            self.dialog = ready.map(Dialog::Properties);
        }
        if let Some((_, document)) = shown
            && ui.button("Close Document").clicked()
        {
            self.close_document(cx, document);
        }
        ui.separator();
        if ui.button("Settings").clicked() {
            self.dialog = Some(Dialog::Settings);
        }
        if ui.button("Shortcuts").clicked() {
            self.dialog = Some(Dialog::Shortcuts);
        }
        if item(ui, true, "Hide Control Panel", Action::TogglePanel) {
            cx.run(Command::ClosePanel);
        }
        if item(ui, true, "Quit", Action::Quit) {
            cx.act(Action::Quit);
        }
    }

    fn show_dialog(&mut self, ctx: &Context, cx: &mut Cx) {
        let Some(dialog) = self.dialog else {
            return;
        };
        let modal = Modal::new(Id::unique("dialog")).show(ctx, |ui| {
            // The panel can be narrow.
            ui.set_width((ctx.content_rect().width() - 50.0).min(390.0));
            match dialog {
                Dialog::Settings => settings(ui, cx),
                Dialog::Shortcuts => shortcuts(ui),
                Dialog::Properties(document) => properties(ui, cx, document),
            }
            ui.add_space(6.0);
            ui.button("Close").clicked()
        });
        let gone = matches!(dialog, Dialog::Properties(id)
            if !cx.state.workspace.documents.contains_key(&id));
        if modal.inner || modal.should_close() || gone {
            self.dialog = None;
        }
    }

    fn document_tabs(&mut self, ui: &mut egui::Ui, cx: &mut Cx, width: f32, moved: bool) {
        let view = cx.target.and_then(|viewer| cx.state.workspace.view(viewer));
        let selected = view.map(|(subtab, _)| subtab.document);
        let workspace = &cx.state.workspace;
        let order = workspace.tabs().to_vec();
        let paths = order.iter().map(|id| workspace.documents[id].path.clone());
        let paths: Vec<_> = paths.collect();
        // A whole tab fits between the fades that mark hidden tabs.
        let fade = ui.spacing().scroll.fade.size;
        let title = (width - TAB_PADDING - TAB_CLOSE - 2.0 * fade).clamp(20.0, TAB_WIDTH);
        let mut rects = Vec::new();
        let mut held = None;
        for (index, (id, path)) in order.iter().copied().zip(paths).enumerate() {
            let name = file_name(&path);
            let salt = Id::unique(("document", id));
            let tab = tab(
                ui,
                salt,
                &name,
                title,
                None,
                selected == Some(id),
                Sense::click_and_drag(),
            );
            rects.push(tab.response.rect);
            let button = PointerButton::Primary;
            if tab.response.dragged_by(button) || tab.response.drag_stopped_by(button) {
                held = Some((index, tab.response.drag_stopped()));
            }
            let hover = path.display().to_string();
            let response = tab.response.on_hover_text(hover);
            if (moved && selected == Some(id)) || response.gained_focus() || tab.close_focused {
                let rect = response.rect.expand2(vec2(fade, 0.0));
                ui.scroll_to_rect_animation(rect, None, ScrollAnimation::none());
            }
            if response.clicked() {
                cx.run_in(move |viewer| Command::ShowDocument {
                    viewer,
                    document: id,
                });
            }
            if tab.closed {
                self.close_document(cx, id);
            }
            context_menu(&response, |ui| {
                if ui.button("Open in New Viewer").clicked() {
                    cx.jobs.push(document_in_new_viewer(id, false));
                }
                if ui.button("Move to New Viewer").clicked() {
                    cx.jobs.push(document_in_new_viewer(id, true));
                }
                if ui.button("New Subtab").clicked() {
                    cx.run_in(move |viewer| Command::ShowDocument {
                        viewer,
                        document: id,
                    });
                    cx.jobs.push(Box::new(|shared, ctx| {
                        let target = shared.lock().workspace.target();
                        act(shared, ctx, Side::Panel, target, Action::NewSubtab);
                    }));
                }
                // The same as dragging the tab, for the keyboard.
                let left = index.checked_sub(1).map(|left| Some(order[left]));
                let right = (index + 1 < order.len()).then(|| order.get(index + 2).copied());
                for (text, before) in [("Move Left", left), ("Move Right", right)] {
                    let clicked = ui
                        .add_enabled(before.is_some(), Button::new(text))
                        .clicked();
                    if let Some(before) = before.filter(|_| clicked) {
                        cx.run(Command::MoveDocument {
                            document: id,
                            before,
                        });
                    }
                }
                if ui.button("Close").clicked() {
                    self.close_document(cx, id);
                }
            });
        }
        if let Some((index, dropped)) = held {
            drag_tab(ui, cx, &order, &rects, index, dropped);
        }
    }

    fn subtabs(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        let workspace = &cx.state.workspace;
        let shown = cx.target.and_then(|viewer| {
            let (subtab, _) = workspace.view(viewer)?;
            Some((workspace.viewers.get(&viewer)?.subtab?, subtab.document))
        });
        let Some((selected, document)) = shown else {
            return;
        };
        let subtabs: Vec<_> = workspace.subtabs_of(document).map(|(id, _)| id).collect();
        let moved = self.shown.replace(selected) != Some(selected);
        let renaming = self.renaming.as_ref().map(|(subtab, _)| *subtab);
        if subtabs.len() < 2 && !renaming.is_some_and(|id| subtabs.contains(&id)) {
            return;
        }
        tab_row(ui, "subtabs", |ui| {
            for id in subtabs {
                if self
                    .renaming
                    .as_ref()
                    .is_some_and(|(subtab, _)| *subtab == id)
                {
                    self.name_field(ui, cx, id);
                    continue;
                }
                let badge = cx.state.workspace.viewer_of(id);
                let badge = badge.and_then(|viewer| cx.state.badges.get(&viewer));
                let badge = badge.map(|badge| format!("V{badge}"));
                let name = cx.state.subtab_name(id);
                let salt = Id::unique(("subtab", id));
                let tab = tab(
                    ui,
                    salt,
                    &name,
                    TAB_WIDTH,
                    badge.as_deref(),
                    id == selected,
                    Sense::click(),
                );
                if moved && id == selected {
                    tab.response.scroll_to_me(None);
                }
                if tab.response.clicked() {
                    cx.run_in(move |viewer| Command::ShowSubtab { viewer, subtab: id });
                }
                if tab.closed {
                    cx.run(Command::CloseSubtab(id));
                }
                context_menu(&tab.response, |ui| {
                    if ui.button("Open in New Viewer").clicked() {
                        cx.run(in_new_viewer(id));
                    }
                    if ui.button("Move to New Viewer").clicked() {
                        cx.run(Command::MoveToNewViewer(id));
                    }
                    if ui.button("New Subtab").clicked() {
                        cx.run_in(move |viewer| Command::NewSubtab {
                            viewer,
                            from: id,
                            destination: None,
                            name: None,
                        });
                    }
                    if ui.button("Rename").clicked() {
                        self.rename(ui.ctx(), cx, id);
                    }
                    if ui.button("Close").clicked() {
                        cx.run(Command::CloseSubtab(id));
                    }
                });
            }
            let add = ui.button(icons::PLUS);
            set_name(&add, "New Subtab");
            if add
                .on_hover_text(format!(
                    "New Subtab ({})",
                    keys(ui.ctx(), Action::NewSubtab)
                ))
                .clicked()
            {
                cx.act(Action::NewSubtab);
            }
        });
    }

    fn rename(&mut self, ctx: &Context, cx: &Cx, subtab: SubtabId) {
        let name = cx.state.subtab_name(subtab);
        let id = Id::unique("rename");
        select_all(ctx, id, &name);
        ctx.memory_mut(|memory| memory.request_focus(id));
        self.renaming = Some((subtab, name));
    }

    fn name_field(&mut self, ui: &mut egui::Ui, cx: &mut Cx, subtab: SubtabId) {
        let Some((_, name)) = &mut self.renaming else {
            return;
        };
        let edit = TextEdit::singleline(name)
            .id(Id::unique("rename"))
            .desired_width(110.0);
        let response = ui.add(edit);
        set_name(&response, "Subtab name");
        if response.lost_focus() {
            if !ui.input(|i| i.key_pressed(Key::Escape)) && *name != cx.state.subtab_name(subtab) {
                let name = name.clone();
                cx.run(Command::RenameSubtab { subtab, name });
            }
            self.renaming = None;
        } else if !response.has_focus() {
            // The menu that asked for it takes the focus when it closes.
            response.request_focus();
        }
    }

    /// Asks first when several viewers show the document.
    fn close_document(&mut self, cx: &mut Cx, document: DocumentId) {
        if cx.state.workspace.viewers_of(document).len() > 1 {
            self.closing = Some(document);
        } else {
            cx.run(Command::CloseDocument(document));
        }
    }

    fn confirm_close(&mut self, ctx: &Context, cx: &mut Cx) {
        let Some(id) = self.closing else {
            return;
        };
        let Some(document) = cx.state.workspace.documents.get(&id) else {
            self.closing = None;
            return;
        };
        let viewers = cx.state.workspace.viewers_of(id);
        let badges = viewers.iter().filter_map(|v| cx.state.badges.get(v));
        let badges: Vec<_> = badges.map(|badge| format!("V{badge}")).collect();
        let subtabs = cx.state.workspace.subtabs_of(id).count();
        let text = format!(
            "{} is shown in {}. Closing it closes its {subtabs} subtabs in every viewer.",
            file_name(&document.path),
            badges.join(" and "),
        );
        let modal = Modal::new(Id::unique("close document")).show(ctx, |ui| {
            ui.set_width(270.0);
            ui.label(text);
            ui.add_space(6.0);
            ui.horizontal(|ui| {
                let close = ui.button("Close Document").clicked();
                (close, ui.button("Cancel").clicked())
            })
            .inner
        });
        let (close, cancel) = modal.inner;
        if close {
            cx.run(Command::CloseDocument(id));
        }
        if close || cancel || modal.should_close() {
            self.closing = None;
        }
    }

    /// What the store has to say, with buttons for the answers.
    fn notices(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        if let Some((unsaved, message)) = &cx.state.saving.failed {
            let count = plural(*unsaved, "change");
            let text = format!("Not saved: {count} to your notes. {message}");
            let ready = !cx.state.saving.waiting && !cx.state.saving.lost;
            if notice(ui, &text, ("Retry", "Retry saving"), ready) {
                cx.update(State::retry_save);
            }
        }
        let view = cx.target.and_then(|viewer| cx.state.workspace.view(viewer));
        let Some((id, path)) = view.map(|(s, document)| (s.document, document.path.clone())) else {
            return;
        };
        let Some(notes) = cx.state.notes.get(&id) else {
            return;
        };
        let review = notes.review.len();
        if let Some(error) = &notes.error {
            let text = format!("The notes of {} did not load: {error}", file_name(&path));
            let names = ("Retry", "Retry loading the notes");
            if notice(ui, &text, names, !cx.state.saving.lost) {
                cx.update(move |state| state.load_notes(id));
            }
        }
        if review == 0 {
            return;
        }
        let count = plural(review, "note");
        let text = format!("{count} from an earlier version of {}.", file_name(&path));
        ui.add(Label::new(text).wrap());
        ui.horizontal_wrapped(|ui| {
            if ui.button("Show Them").clicked() {
                self.sections.open_review(id);
            }
            if ui.button("Attach to This File").clicked() {
                cx.update(move |state| state.review(id, true));
            }
            if ui.button("Keep Separate").clicked() {
                cx.update(move |state| state.review(id, false));
            }
        });
    }

    fn navigation(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        let viewer = cx.target;
        let zoom = viewer.and_then(|viewer| Some(cx.state.view(viewer)?.zoom()));
        let ready = zoom.is_some();
        let view = viewer.and_then(|viewer| cx.state.workspace.view(viewer));
        let view = view.filter(|_| ready);
        let page = view.map(|(subtab, _)| subtab.anchor.page);
        let label = view.map(|(s, document)| page_label(document, s.anchor.page));
        let total = view.map_or(0, |(_, document)| document.pages.len());
        let back = view.is_some_and(|(subtab, _)| subtab.can_go_back());
        let forward = view.is_some_and(|(subtab, _)| subtab.can_go_forward());
        let (label, number) = (label.unwrap_or_default(), page.map_or(0, |page| page + 1));

        ui.horizontal_wrapped(|ui| {
            let shortcut = |ui: &egui::Ui, action| keys(ui.ctx(), action);
            let text = shortcut(ui, Action::Back);
            if icon(ui, back, icons::BACK, "Back", &text).clicked() {
                cx.act(Action::Back);
            }
            let text = shortcut(ui, Action::Forward);
            if icon(ui, forward, icons::FORWARD, "Forward", &text).clicked() {
                cx.act(Action::Forward);
            }
            ui.separator();
            if icon(ui, ready, icons::UP, "Previous page", "").clicked()
                && let Some(viewer) = viewer
            {
                cx.run(Command::PreviousPage(viewer));
            }
            if icon(ui, ready, icons::DOWN, "Next page", "").clicked()
                && let Some(viewer) = viewer
            {
                cx.run(Command::NextPage(viewer));
            }
            let field = ("page", "Page", "");
            if !ui.memory(|memory| memory.has_focus(Id::unique("page"))) {
                self.page.text.clone_from(&label);
            }
            let (response, entered) = self.page.show(ui, field, 38.0, ready, viewer);
            if entered {
                self.enter_page(cx);
            }
            if response.gained_focus() {
                select_all(ui.ctx(), response.id, &self.page.text);
            } else if !response.has_focus() {
                self.page.text.clone_from(&label);
            }
            let plain = label == number.to_string();
            ui.label(match ready {
                false => "/ 0".into(),
                true if plain => format!("/ {total}"),
                true => format!("({number} / {total})"),
            });
            ui.separator();
            let zoom_out = Action::ZoomBy(1.0 / ZOOM_STEP, None);
            let text = shortcut(ui, zoom_out);
            if icon(ui, ready, icons::MINUS, "Zoom out", &text).clicked() {
                cx.act(zoom_out);
            }
            ui.label(format!("{:.0}%", zoom.unwrap_or(1.0) * 100.0));
            let zoom_in = Action::ZoomBy(ZOOM_STEP, None);
            let text = shortcut(ui, zoom_in);
            if icon(ui, ready, icons::PLUS, "Zoom in", &text).clicked() {
                cx.act(zoom_in);
            }
        });
    }

    /// Goes to the typed page in the viewer that was the target when typing began.
    fn enter_page(&mut self, cx: &mut Cx) {
        let Some(viewer) = self.page.viewer else {
            return;
        };
        if self.page.text.trim().is_empty() {
            return;
        }
        let Some((_, document)) = cx.state.workspace.view(viewer) else {
            return;
        };
        match document.find_page(&self.page.text) {
            Some(page) => cx.run(Command::GoTo {
                viewer,
                destination: Destination { page, top: None },
            }),
            None => cx.state.error = Some(format!("There is no page {}.", self.page.text.trim())),
        }
    }

    fn tools(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        let viewer = cx.target;
        let view = viewer.and_then(|viewer| cx.state.workspace.view(viewer));
        let ready = view.is_some_and(|(_, document)| {
            document.state == DocumentState::Ready && !document.pages.is_empty()
        });
        let tool = view.map(|(subtab, _)| subtab.tool);
        let document = view.map(|(subtab, _)| subtab.document);
        let focused = ui.memory(|memory| memory.has_focus(Id::unique("find")));
        if document != self.find_document && !focused {
            self.find_document = document;
            let search = cx.search();
            self.find.text = search.map_or_else(String::new, |(_, s)| s.query.clone());
        }
        ui.horizontal(|ui| {
            if tool_button(ui, tool).clicked()
                && let (Some(viewer), Some(tool)) = (viewer, tool)
            {
                let tool = match tool {
                    Tool::Hand => Tool::SelectText,
                    Tool::SelectText => Tool::Hand,
                };
                cx.run(Command::SetTool { viewer, tool });
            }
            ui.separator();
            let width = ui.available_width() - 8.0;
            let field = ("find", "Find", "Find");
            let (response, entered) = self.find.show(ui, field, width, ready, viewer);
            let response = response.on_hover_text(keys(ui.ctx(), Action::Find));
            if response.lost_focus() && ui.input(|i| i.key_pressed(Key::Escape)) {
                cx.act(Action::SwitchWindow);
            }
            if entered && let Some(viewer) = self.find.viewer {
                self.search(cx, viewer);
                // Enter again goes to the next match.
                response.request_focus();
            }
        });
    }

    fn search(&mut self, cx: &mut Cx, viewer: ViewerId) {
        let query = self.find.text.trim().to_owned();
        let view = cx.state.workspace.view(viewer);
        self.find_document = view.map(|(subtab, _)| subtab.document);
        let old = self.find_document.and_then(|id| cx.state.searches.get(&id));
        let same = old.is_some_and(|search| {
            search.query == query && search.status != crate::search::Status::Stopped
        });
        self.sections.open_search();
        cx.jobs.push(Box::new(move |shared, ctx| {
            shared.update(ctx, |state| {
                if same {
                    state.step_match(viewer, true)
                } else {
                    state.find(viewer, &query)
                }
            });
        }));
    }
}

fn settings(ui: &mut egui::Ui, cx: &mut Cx) {
    let old = cx.state.settings;
    let mut new = old;
    ui.heading("Settings");
    ui.add_space(6.0);
    ui.label("Scrolling with Shift and an arrow");
    let slider = Slider::new(&mut new.arrow_boost, ARROW_BOOST).suffix("x");
    set_name(&ui.add(slider), "Scrolling with Shift and an arrow");
    ui.add_space(6.0);
    ui.label("Speed of the mouse wheel");
    let slider = Slider::new(&mut new.wheel_speed, WHEEL_SPEED)
        .step_by(0.25)
        .suffix("x");
    set_name(&ui.add(slider), "Speed of the mouse wheel");
    ui.add_space(6.0);
    ui.checkbox(&mut new.scroll_bar, "Show the scroll bar of the page");
    if new != old {
        cx.update(move |state| state.set_settings(new));
    }
}

fn shortcuts(ui: &mut egui::Ui) {
    ui.heading("Shortcuts");
    ui.add_space(6.0);
    let rows = all_shortcuts(ui.ctx());
    dialog_area(ui, |ui| table(ui, "shortcuts", &rows));
}

fn properties(ui: &mut egui::Ui, cx: &mut Cx, id: DocumentId) {
    ui.heading("Document Properties");
    ui.add_space(6.0);
    let page = cx.target.and_then(|viewer| cx.state.workspace.view(viewer));
    let page = page.filter(|(subtab, _)| subtab.document == id);
    let page = page.map_or(0, |(subtab, _)| subtab.anchor.page);
    let Some(properties) = cx.state.properties(id).cloned() else {
        ui.label("Reading...");
        return;
    };
    let Some(document) = cx.state.workspace.documents.get(&id) else {
        return;
    };
    let Some(size) = document.pages.get(page as usize) else {
        return;
    };
    let (file, content) = crate::properties::rows(document, *size, &properties);
    dialog_area(ui, |ui| {
        ui.strong("File");
        table(ui, "file", &file);
        ui.add_space(6.0);
        ui.strong("Content");
        table(ui, "content", &content);
    });
}

/// The part of a dialog that scrolls when the panel is low.
fn dialog_area(ui: &mut egui::Ui, content: impl FnOnce(&mut egui::Ui)) {
    let height = (ui.ctx().content_rect().height() - 140.0).max(80.0);
    // Without the least height, the area keeps the size of what was there before.
    ScrollArea::vertical()
        .max_height(height)
        .min_scrolled_height(height)
        .auto_shrink([false, true])
        .show(ui, content);
}

/// Names on the left and wrapped texts on the right.
fn table(ui: &mut egui::Ui, salt: &str, rows: &[(&str, String)]) {
    const GAP: f32 = 10.0;
    let left = (ui.available_width() * 0.45).min(if salt == "shortcuts" { 180.0 } else { 90.0 });
    let right = ui.available_width() - left - GAP;
    egui::Grid::new(salt)
        .num_columns(2)
        .spacing(vec2(GAP, 5.0))
        .striped(true)
        .show(ui, |ui| {
            for (name, text) in rows {
                for (text, width) in [(RichText::new(*name).weak(), left), (text.into(), right)] {
                    ui.vertical(|ui| {
                        ui.set_width(width);
                        ui.add(Label::new(text).wrap());
                    });
                }
                ui.end_row();
            }
        });
}

/// A submenu that always opens to the right. egui would open it below in a narrow
/// panel, over the rest of the menu. This one covers only the end of the menu.
fn submenu(ui: &mut egui::Ui, text: &str, content: impl FnOnce(&mut egui::Ui)) {
    let arrow = SubMenuButton::arrow_atom(None);
    let mut button = ui.add(Button::new(text).right_text(arrow));
    let id = SubMenu::id_from_widget_id(button.id);
    // The size of the last frame. egui measures a new popup before it shows it.
    if let Some(popup) = ui.memory(|memory| memory.area_rect(id)) {
        let margin = egui::Frame::menu(ui.style()).total_margin().sum().x / 2.0;
        let gap = margin + MenuConfig::find(ui).submenu_gap + 1.0;
        let right = ui.ctx().content_rect().right() - popup.width() - gap;
        let anchor = &mut button.interact_rect;
        anchor.max.x = anchor.max.x.min(right).max(anchor.min.x);
    }
    SubMenu::new().show(ui, &button, content);
}

/// Shows the mode of the pointer. A click changes to the other one.
fn tool_button(ui: &mut egui::Ui, tool: Option<Tool>) -> Response {
    let (symbol, name, other) = match tool {
        Some(Tool::SelectText) => (icons::TEXT, "Mode: Select Text", "Hand"),
        _ => (icons::HAND, "Mode: Hand", "Select Text"),
    };
    let button = Button::new(symbol).min_size(vec2(28.0, 0.0));
    let response = ui.add_enabled(tool.is_some(), button);
    set_name(&response, name);
    response.on_hover_text(format!("{name}. Click for {other}."))
}

fn view_menu(ui: &mut egui::Ui, cx: &mut Cx) {
    let viewer = cx.target;
    let view = viewer.and_then(|viewer| cx.state.workspace.view(viewer));
    let view = view.filter(|(_, document)| document.state == DocumentState::Ready);
    let ready = view.is_some();
    let mode = view.map(|(subtab, _)| subtab.layout.mode());
    let zoom = view.map(|(subtab, _)| subtab.zoom);
    let night = cx.state.workspace.night;
    let item = |ui: &mut egui::Ui, enabled, chosen, text: &str, keys: String| {
        let mut button = Button::selectable(chosen, text);
        if !keys.is_empty() {
            button = button.shortcut_text(keys);
        }
        ui.add_enabled(enabled, button).clicked()
    };
    for (value, text) in [
        (PageMode::Single, "Single page"),
        (PageMode::Continuous, "Continuous"),
        (PageMode::Facing, "Facing pages"),
        (PageMode::ContinuousFacing, "Continuous facing"),
    ] {
        if item(ui, ready, mode == Some(value), text, String::new())
            && let Some(viewer) = viewer
        {
            cx.run(Command::SetPageMode {
                viewer,
                mode: value,
            });
        }
    }
    ui.separator();
    for (action, chosen, text) in [
        (
            Action::Zoom(Zoom::FitPage),
            zoom == Some(Zoom::FitPage),
            "Fit page",
        ),
        (
            Action::Zoom(Zoom::FitWidth),
            zoom == Some(Zoom::FitWidth),
            "Fit width",
        ),
        (Action::Rotate, false, "Rotate"),
    ] {
        let keys = keys(ui.ctx(), action);
        if item(ui, ready, chosen, text, keys) {
            cx.act(action);
        }
    }
    ui.separator();
    for (value, text) in [
        (NightMode::Off, "Day"),
        (NightMode::On, "Night"),
        (NightMode::OriginalPages, "Night, original pages"),
    ] {
        // The shortcut stands beside the mode that it would choose.
        let keys = if value == night.switched() {
            keys(ui.ctx(), Action::SwitchNight)
        } else {
            String::new()
        };
        if item(ui, true, value == night, text, keys) {
            cx.run(Command::SetNightMode(value));
        }
    }
}

/// A menu with one chosen value. Returns a new choice.
pub fn choice<T: Copy + PartialEq>(
    ui: &mut egui::Ui,
    name: &str,
    values: &[(T, &str)],
    current: T,
) -> Option<T> {
    let text = values.iter().find(|(value, _)| *value == current);
    let text = text.map_or("", |(_, text)| *text);
    let mut chosen = None;
    let combo = ComboBox::from_id_salt(name)
        .selected_text(text)
        .width(0.0)
        .show_ui(ui, |ui| {
            for (value, text) in values {
                if ui.selectable_label(*value == current, *text).clicked() {
                    chosen = Some(*value);
                }
            }
        });
    set_name(&combo.response, &format!("{name}: {text}"));
    chosen.filter(|value| *value != current)
}

fn status(ui: &mut egui::Ui, cx: &mut Cx) {
    let view = cx.target.and_then(|viewer| cx.state.workspace.view(viewer));
    let status = view.and_then(|(_, document)| {
        let name = file_name(&document.path);
        match &document.state {
            DocumentState::Loading => Some(format!("Opening {name}")),
            DocumentState::Ready if document.pages.is_empty() => {
                Some(format!("{name} has no pages"))
            }
            DocumentState::Ready => None,
            DocumentState::Failed(error) => Some(format!("{name}: {}", describe(error))),
        }
    });
    if let Some(status) = status {
        ui.add(Label::new(status).wrap());
    }
    if let Some(error) = cx.state.error.clone() {
        ui.horizontal_top(|ui| {
            if icon(ui, true, icons::CLOSE, "Dismiss", "").clicked() {
                cx.state.error = None;
            }
            ui.add(Label::new(RichText::new(error).color(ui.visuals().error_fg_color)).wrap());
        });
    }
}

/// A problem with a button. Returns whether the button was clicked.
fn notice(ui: &mut egui::Ui, text: &str, (button, name): (&str, &str), enabled: bool) -> bool {
    ui.horizontal_top(|ui| {
        let response = ui.add_enabled(enabled, Button::new(button));
        set_name(&response, name);
        ui.add(Label::new(RichText::new(text).color(ui.visuals().error_fg_color)).wrap());
        response.clicked()
    })
    .inner
}

/// The current chapter, if there is one, and the share read in percent.
fn progress(cx: &Cx) -> Option<(Option<String>, usize)> {
    let (subtab, document) = cx.state.workspace.view(cx.target?)?;
    let count = document.pages.len();
    if document.state != DocumentState::Ready || count == 0 {
        return None;
    }
    let chapter = document.current_chapter(subtab.anchor);
    let title = chapter.and_then(|index| Some(document.outline.as_ref()?[index].title.trim()));
    let title = title.filter(|title| !title.is_empty()).map(str::to_owned);
    Some((title, share_read(subtab.anchor.page as usize + 1, count)))
}

/// Only the last page makes it whole.
fn share_read(page: usize, count: usize) -> usize {
    match (page * 200 + count) / (count * 2) {
        _ if page >= count => 100,
        share => share.min(99),
    }
}

fn footer(ui: &mut egui::Ui, (chapter, share): &(Option<String>, usize)) {
    let line = ui.visuals().widgets.noninteractive.bg_stroke;
    let area = ui.max_rect();
    ui.painter().hline(area.x_range(), area.top(), line);
    let weak = |text: String| Label::new(RichText::new(text).weak());
    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
        ui.add(weak(format!("{share}% read")));
        if let Some(chapter) = chapter {
            ui.with_layout(Layout::left_to_right(Align::Center), |ui| {
                ui.add(weak(icons::CHAPTER.into()));
                ui.add(weak(chapter.clone()).truncate());
            });
        }
    });
}

pub fn plural(count: usize, thing: &str) -> String {
    let end = if count == 1 { "" } else { "s" };
    format!("{count} {thing}{end}")
}

/// Shown when quitting waits for the store, or when it cannot save.
fn confirm_quit(ctx: &Context, cx: &mut Cx) {
    let Some(leaving) = &cx.state.leaving else {
        return;
    };
    let text = match &cx.state.saving.failed {
        Some((unsaved, message)) if leaving.asking => format!(
            "{} to your notes could not be saved: {message}. Quitting now loses them.",
            plural(*unsaved, "change"),
        ),
        _ if leaving.since.elapsed() >= PATIENCE => "Saving your notes...".into(),
        _ => return,
    };
    let modal = Modal::new(Id::unique("quit")).show(ctx, |ui| {
        ui.set_width(270.0);
        ui.label(text);
        ui.add_space(6.0);
        ui.horizontal(|ui| {
            let quit = ui.button("Quit Anyway").clicked();
            (quit, ui.button("Cancel").clicked())
        })
        .inner
    });
    let (quit, cancel) = modal.inner;
    if quit || cancel || modal.should_close() {
        cx.update(move |state| state.quit_anyway(quit));
    }
}

fn describe(error: &OpenError) -> String {
    match error {
        OpenError::PasswordRequired => "a password is required".into(),
        OpenError::WrongPassword => "the password is wrong".into(),
        OpenError::Crashed => {
            "it stopped the PDF worker twice. Open the file again for a new attempt".into()
        }
        OpenError::Unreadable(message) => format!("cannot be read, {message}"),
        OpenError::Malformed(message) => format!("not a valid PDF, {message}"),
    }
}

fn in_new_viewer(subtab: SubtabId) -> Command {
    Command::OpenInNewViewer {
        subtab,
        destination: None,
        name: None,
    }
}

/// Shows a document in a new viewer. A visible one is copied or moved.
fn document_in_new_viewer(document: DocumentId, moves: bool) -> Job {
    Box::new(move |shared, ctx| {
        shared.update(ctx, |state| {
            let workspace = &state.workspace;
            let viewers = workspace.viewers_of(document);
            let target = workspace.target().filter(|id| viewers.contains(id));
            let viewer = target.or(viewers.last().copied());
            let shown = viewer.and_then(|viewer| workspace.viewers.get(&viewer)?.subtab);
            if let Some(subtab) = shown {
                return state.apply(if moves {
                    Command::MoveToNewViewer(subtab)
                } else {
                    in_new_viewer(subtab)
                });
            }
            // A new viewer is the target, so it shows the last-used subtab.
            let mut effects = state.apply(Command::OpenViewer);
            if let Some(viewer) = state.workspace.target() {
                effects.extend(state.apply(Command::ShowDocument { viewer, document }));
            }
            effects
        });
    })
}

/// A button that stays pressed while its value is chosen.
fn toggle<'a>(chosen: bool, text: impl Into<RichText>) -> Button<'a> {
    Button::selectable(chosen, text.into()).frame_when_inactive(true)
}

/// Sets the name that screen readers announce.
pub fn set_name(response: &Response, name: &str) {
    response
        .ctx
        .accesskit_node_builder(response.id, |node| node.set_label(name));
}

fn select_all(ctx: &Context, field: Id, text: &str) {
    use egui::text::{CCursor, CCursorRange};
    let mut state = egui::text_edit::TextEditState::load(ctx, field).unwrap_or_default();
    let end = CCursor::new(text.chars().count());
    let all = CCursorRange::two(CCursor::new(0), end);
    state.cursor.set_char_range(Some(all));
    state.store(ctx, field);
}

/// A button with a symbol. Its name is shown on hover and read aloud.
pub fn icon(ui: &mut egui::Ui, enabled: bool, symbol: &str, name: &str, keys: &str) -> Response {
    let button = Button::new(symbol)
        .min_size(vec2(24.0, 0.0))
        .frame_when_inactive(false);
    let response = ui.add_enabled(enabled, button);
    set_name(&response, name);
    let hover = match keys {
        "" => name.into(),
        keys => format!("{name} ({keys})"),
    };
    response.on_hover_text(hover)
}

/// Shows where a dragged tab would go, and moves it there when it is dropped.
fn drag_tab(
    ui: &mut egui::Ui,
    cx: &mut Cx,
    order: &[DocumentId],
    rects: &[Rect],
    index: usize,
    dropped: bool,
) {
    /// The width at both ends of the row where a dragged tab scrolls it.
    const EDGE: f32 = 16.0;
    /// Points per second.
    const SPEED: f32 = 400.0;
    let Some(pointer) = ui.input(|i| i.pointer.interact_pos()) else {
        return;
    };
    let gap = rects
        .iter()
        .filter(|rect| rect.center().x < pointer.x)
        .count();
    let moves = gap != index && gap != index + 1;
    if dropped {
        // Escape ends the drag while the button is still down.
        if moves && ui.input(|i| i.pointer.any_released()) {
            cx.run(Command::MoveDocument {
                document: order[index],
                before: order.get(gap).copied(),
            });
        }
        return;
    }
    ui.ctx().set_cursor_icon(CursorIcon::Grabbing);
    let row = ui.clip_rect();
    if moves {
        let space = ui.spacing().item_spacing.x / 2.0;
        let x = match rects.get(gap) {
            Some(next) => next.left() - space,
            None => rects[gap - 1].right() + space,
        };
        // The line stays in view at both ends.
        let x = x.clamp(row.left() + 1.0, row.right() - 1.0);
        let stroke = Stroke::new(2.0, ui.visuals().selection.stroke.color);
        ui.painter().vline(x, rects[index].y_range(), stroke);
    }
    let direction = if pointer.x < row.left() + EDGE {
        1.0
    } else if pointer.x > row.right() - EDGE {
        -1.0
    } else {
        return;
    };
    let step = direction * SPEED * ui.input(|i| i.stable_dt).min(0.1);
    ui.scroll_with_delta_animation(vec2(step, 0.0), ScrollAnimation::none());
    ui.ctx().request_repaint();
}

/// One row with a fixed width. What does not fit scrolls sideways, with the wheel or
/// with a bar below the row.
fn strip(ui: &mut egui::Ui, salt: &str, width: f32, content: impl FnOnce(&mut egui::Ui)) {
    let scroll = ScrollStyle {
        bar_inner_margin: 2.0,
        handle_min_length: 24.0,
        ..ScrollStyle::solid()
    };
    let height = ui.spacing().interact_size.y + scroll.allocated_width();
    ui.allocate_ui(vec2(width, height), |ui| {
        ui.style_mut().always_scroll_the_only_direction = true;
        ui.spacing_mut().scroll = scroll;
        // The usual color of the handle is hard to see.
        let handle = ui.visuals().weak_text_color();
        ui.visuals_mut().widgets.inactive.bg_fill = handle;
        ScrollArea::horizontal()
            .id_salt(salt)
            .auto_shrink([false, true])
            .show(ui, |ui| ui.horizontal(content));
    });
}

/// The way to start when no document is open.
pub fn open_button(ui: &mut egui::Ui, cx: &mut Cx) {
    let open = ui.button(format!("{} Open", icons::OPEN));
    set_name(&open, "Open");
    if open.on_hover_text(keys(ui.ctx(), Action::Open)).clicked() {
        cx.act(Action::Open);
    }
}

/// A wrapped row of tabs. Many tabs scroll, so the rest of the panel stays visible.
fn tab_row(ui: &mut egui::Ui, salt: &str, tabs: impl FnOnce(&mut egui::Ui)) {
    let row = ui.spacing().interact_size.y + ui.spacing().item_spacing.y;
    ScrollArea::vertical()
        .id_salt(salt)
        .max_height(row * TAB_ROWS)
        .auto_shrink([false, true])
        .show(ui, |ui| ui.horizontal_wrapped(tabs));
}

struct Tab {
    response: Response,
    closed: bool,
    close_focused: bool,
}

fn tab(
    ui: &mut egui::Ui,
    id: Id,
    text: &str,
    max_title: f32,
    badge: Option<&str>,
    selected: bool,
    sense: Sense,
) -> Tab {
    let layout = |text: WidgetText, style| {
        text.into_galley(ui, Some(TextWrapMode::Truncate), max_title, style)
    };
    let title = layout(text.into(), TextStyle::Button);
    let mark = badge.map(|badge| layout(RichText::new(badge).strong().into(), TextStyle::Small));
    let mark_width = mark.as_ref().map_or(0.0, |mark| mark.size().x + 6.0);
    let width = TAB_PADDING + title.size().x + mark_width + TAB_CLOSE;
    let (_, rect) = ui.allocate_space(vec2(width, ui.spacing().interact_size.y));

    let response = ui.interact(rect, id, sense);
    let name = match badge {
        Some(badge) => format!("{text}, {badge}"),
        None => text.into(),
    };
    response.widget_info(|| WidgetInfo::selected(Role::Tab, true, selected, &name));
    let corner = pos2(rect.right() - TAB_CLOSE, rect.top());
    let close_rect = Rect::from_min_max(corner, rect.max);
    let close = ui.interact(close_rect, id.with("close"), Sense::click());
    close.widget_info(|| WidgetInfo::labeled(Role::Button, true, format!("Close {text}")));

    let visuals = ui.style().interact_selectable(&response, selected);
    let (fill, stroke) = (visuals.weak_bg_fill, visuals.bg_stroke);
    ui.painter()
        .rect(rect, 4.0, fill, stroke, egui::StrokeKind::Inside);
    let color = visuals.text_color();
    let middle = |galley: &egui::Galley| rect.center().y - galley.size().y / 2.0;
    let mut x = rect.left() + TAB_PADDING;
    let (title_width, title_top) = (title.size().x, middle(&title));
    ui.painter().galley(pos2(x, title_top), title, color);
    x += title_width + 6.0;
    if let Some(mark) = mark {
        let top = middle(&mark);
        ui.painter().galley(pos2(x, top), mark, color);
    }
    let cross = ui.style().interact(&close);
    if close.hovered() || close.has_focus() {
        let (fill, stroke) = (cross.weak_bg_fill, cross.bg_stroke);
        ui.painter().rect(
            close_rect.shrink(2.0),
            3.0,
            fill,
            stroke,
            egui::StrokeKind::Inside,
        );
    }
    let mut font = TextStyle::Button.resolve(ui.style());
    font.size *= 0.8;
    let center = close_rect.center();
    ui.painter().text(
        center,
        Align2::CENTER_CENTER,
        icons::CLOSE,
        font,
        cross.text_color(),
    );
    Tab {
        closed: close.clicked(),
        close_focused: close.gained_focus(),
        response,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_last_page_completes_the_share_read() {
        assert_eq!(share_read(367, 511), 72);
        assert_eq!(share_read(999, 1000), 99);
        assert_eq!(share_read(1000, 1000), 100);
        assert_eq!((share_read(1, 1), share_read(1, 1000)), (100, 0));
    }
}
