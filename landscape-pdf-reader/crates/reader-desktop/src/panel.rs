//! The rows at the top of the Control Panel: files, tabs, navigation and tools.

use std::sync::Arc;

use eframe::egui::containers::menu::{MenuConfig, SubMenu, SubMenuButton};
use eframe::egui::{
    self, Align2, Button, ComboBox, Context, Id, Key, Label, Modal, Rect, Response, RichText, Role,
    ScrollArea, Sense, Slider, Stroke, TextEdit, TextStyle, TextWrapMode, UiBuilder, WidgetInfo,
    WidgetText, pos2, vec2,
};
use reader_core::layout::PageMode;
use reader_core::protocol::{OpenError, Password};
use reader_core::workspace::{Command, DocumentState, Effect, NightMode, Tool, Zoom};
use reader_core::{Destination, DocumentId, SubtabId, ViewerId};

use crate::chat_pane;
use crate::input::{Action, ZOOM_STEP, act, all_shortcuts, key_actions, keys};
use crate::list::context_menu;
use crate::notes::PATIENCE;
use crate::search::Search;
use crate::sections::Sections;
use crate::settings::{ARROW_BOOST, WHEEL_SPEED};
use crate::state::{self, Shared, Side, State, file_name, page_label};
use crate::study::{self, Study};

/// Work to do after the panel is drawn, when the state is unlocked.
type Job = Box<dyn FnOnce(&Arc<Shared>, &Context)>;

const TAB_WIDTH: f32 = 170.0;
/// Rows of tabs shown before they scroll.
const TAB_ROWS: f32 = 3.0;

/// A window over the panel.
#[derive(Clone, Copy)]
enum Dialog {
    Settings,
    Shortcuts,
    Properties(DocumentId),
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

        self.top_row(ui, &mut cx, current);
        if cx.state.workspace.documents.is_empty() {
            ui.weak("Click Open or drop a PDF here.");
        }
        self.document_tabs(ui, &mut cx);
        self.subtabs(ui, &mut cx);
        ui.separator();
        self.navigation(ui, &mut cx);
        self.tools(ui, &mut cx);
        status(ui, &mut cx);
        self.unlock(ui, &mut cx);
        self.notices(ui, &mut cx);
        ui.add_space(2.0);
        let mut area = ui.available_rect_before_wrap();
        area.max.y -= self.study.height(area.height());
        ui.scope_builder(UiBuilder::new().max_rect(area), |ui| {
            self.sections.show(ui, &mut cx);
        });
        self.study.show(ui, &mut cx);
        self.confirm_close(&ctx, &mut cx);
        self.show_dialog(&ctx, &mut cx);
        confirm_quit(&ctx, &mut cx);
        drop(state);
        for job in jobs {
            job(shared, &ctx);
        }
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

    fn top_row(&mut self, ui: &mut egui::Ui, cx: &mut Cx, current: Option<ViewerId>) {
        ui.horizontal_wrapped(|ui| {
            let open = keys(ui.ctx(), Action::Open);
            if ui.button("Open").on_hover_text(open).clicked() {
                cx.act(Action::Open);
            }
            ui.menu_button("Menu", |ui| self.menu(ui, cx));
            ui.menu_button("View", |ui| view_menu(ui, cx));
            ui.separator();
            ui.label("Target");
            for (viewer, badge) in &cx.state.badges {
                let viewer = *viewer;
                let text = format!("V{badge}");
                let button = toggle(current == Some(viewer), RichText::new(&text).strong());
                let response = ui.add(button);
                set_name(&response, &format!("Target viewer {text}"));
                if response.clicked() {
                    cx.jobs.push(Box::new(move |shared, ctx| {
                        shared.run(ctx, Command::FocusViewer(viewer));
                    }));
                }
            }
            if cx.state.badges.is_empty() {
                ui.weak("none");
            }
            if ui.button("New Viewer").clicked() {
                cx.run(Command::OpenViewer);
            }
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

    fn document_tabs(&mut self, ui: &mut egui::Ui, cx: &mut Cx) {
        let view = cx.target.and_then(|viewer| cx.state.workspace.view(viewer));
        let selected = view.map(|(subtab, _)| subtab.document);
        let documents = cx.state.workspace.documents.iter();
        let documents: Vec<_> = documents
            .map(|(id, document)| (*id, document.path.clone()))
            .collect();
        if documents.is_empty() {
            return;
        }
        tab_row(ui, "documents", |ui| {
            for (id, path) in documents {
                let name = file_name(&path);
                let salt = Id::unique(("document", id));
                let tab = tab(ui, salt, &name, None, selected == Some(id));
                let hover = path.display().to_string();
                let response = tab.response.on_hover_text(hover);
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
                    if ui.button("Close").clicked() {
                        self.close_document(cx, id);
                    }
                });
            }
        });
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
                let tab = tab(ui, salt, &name, badge.as_deref(), id == selected);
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
            let add = ui.button("+ Subtab");
            set_name(&add, "New Subtab");
            if add
                .on_hover_text(keys(ui.ctx(), Action::NewSubtab))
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
            if icon(ui, back, "\u{2B05}", "Back", &text).clicked() {
                cx.act(Action::Back);
            }
            let text = shortcut(ui, Action::Forward);
            if icon(ui, forward, "\u{27A1}", "Forward", &text).clicked() {
                cx.act(Action::Forward);
            }
            ui.separator();
            if icon(ui, ready, "\u{23F6}", "Previous page", "").clicked()
                && let Some(viewer) = viewer
            {
                cx.run(Command::PreviousPage(viewer));
            }
            if icon(ui, ready, "\u{23F7}", "Next page", "").clicked()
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
            if icon(ui, ready, "\u{2212}", "Zoom out", &text).clicked() {
                cx.act(zoom_out);
            }
            ui.label(format!("{:.0}%", zoom.unwrap_or(1.0) * 100.0));
            let zoom_in = Action::ZoomBy(ZOOM_STEP, None);
            let text = shortcut(ui, zoom_in);
            if icon(ui, ready, "+", "Zoom in", &text).clicked() {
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
        Some(Tool::SelectText) => ("", "Mode: Select Text", "Hand"),
        _ => ("\u{270B}", "Mode: Hand", "Select Text"),
    };
    let button = Button::new(symbol).min_size(vec2(28.0, 0.0));
    let response = ui.add_enabled(tool.is_some(), button);
    set_name(&response, name);
    if symbol.is_empty() {
        // No font of egui has a text cursor.
        let stroke = Stroke::new(1.5, ui.style().interact(&response).text_color());
        let (center, height, width) = (response.rect.center(), 6.0, 3.0);
        let line = |from, to| {
            ui.painter()
                .line_segment([center + from, center + to], stroke)
        };
        line(vec2(0.0, -height), vec2(0.0, height));
        line(vec2(-width, -height), vec2(width, -height));
        line(vec2(-width, height), vec2(width, height));
    }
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
            if icon(ui, true, "\u{D7}", "Dismiss", "").clicked() {
                cx.state.error = None;
            }
            ui.add(Label::new(RichText::new(error).color(alarm(ui))).wrap());
        });
    }
}

/// The default red is too dark to read at night.
fn alarm(ui: &egui::Ui) -> egui::Color32 {
    if ui.visuals().dark_mode {
        egui::Color32::LIGHT_RED
    } else {
        egui::Color32::DARK_RED
    }
}

/// A problem with a button. Returns whether the button was clicked.
fn notice(ui: &mut egui::Ui, text: &str, (button, name): (&str, &str), enabled: bool) -> bool {
    ui.horizontal_top(|ui| {
        let response = ui.add_enabled(enabled, Button::new(button));
        set_name(&response, name);
        ui.add(Label::new(RichText::new(text).color(alarm(ui))).wrap());
        response.clicked()
    })
    .inner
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
    let button = Button::new(symbol).min_size(vec2(24.0, 0.0));
    let response = ui.add_enabled(enabled, button);
    set_name(&response, name);
    let hover = match keys {
        "" => name.into(),
        keys => format!("{name} ({keys})"),
    };
    response.on_hover_text(hover)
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
}

fn tab(ui: &mut egui::Ui, id: Id, text: &str, badge: Option<&str>, selected: bool) -> Tab {
    const CLOSE: f32 = 20.0;
    const PADDING: f32 = 7.0;
    let layout = |text: WidgetText, style| {
        text.into_galley(ui, Some(TextWrapMode::Truncate), TAB_WIDTH, style)
    };
    let title = layout(text.into(), TextStyle::Button);
    let mark = badge.map(|badge| layout(RichText::new(badge).strong().into(), TextStyle::Small));
    let mark_width = mark.as_ref().map_or(0.0, |mark| mark.size().x + 6.0);
    let width = PADDING + title.size().x + mark_width + CLOSE;
    let (_, rect) = ui.allocate_space(vec2(width, ui.spacing().interact_size.y));

    let response = ui.interact(rect, id, Sense::click());
    let name = match badge {
        Some(badge) => format!("{text}, {badge}"),
        None => text.into(),
    };
    response.widget_info(|| WidgetInfo::selected(Role::Tab, true, selected, &name));
    let corner = pos2(rect.right() - CLOSE, rect.top());
    let close_rect = Rect::from_min_max(corner, rect.max);
    let close = ui.interact(close_rect, id.with("close"), Sense::click());
    close.widget_info(|| WidgetInfo::labeled(Role::Button, true, format!("Close {text}")));

    let visuals = ui.style().interact_selectable(&response, selected);
    let (fill, stroke) = (visuals.weak_bg_fill, visuals.bg_stroke);
    ui.painter()
        .rect(rect, 4.0, fill, stroke, egui::StrokeKind::Inside);
    let color = visuals.text_color();
    let middle = |galley: &egui::Galley| rect.center().y - galley.size().y / 2.0;
    let mut x = rect.left() + PADDING;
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
    let font = TextStyle::Button.resolve(ui.style());
    let center = close_rect.center();
    ui.painter().text(
        center,
        Align2::CENTER_CENTER,
        "\u{D7}",
        font,
        cross.text_color(),
    );
    Tab {
        closed: close.clicked(),
        response,
    }
}
