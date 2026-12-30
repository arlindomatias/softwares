//! The commands with their keys, which the user can change.

use std::collections::BTreeMap;
use std::fmt;

use iced::advanced::widget::{Operation, Tree, Widget, tree};
use iced::advanced::{Clipboard, Layout, Shell, layout, mouse, overlay, renderer};
use iced::keyboard::key::{Code, Named};
use iced::keyboard::{self, Key, Modifiers, key::Physical};
use iced::{Element, Event, Length, Rectangle, Renderer, Size, Theme, Vector};

use super::Message;

/// One press that can belong to a command.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Chord {
    ctrl: bool,
    shift: bool,
    stroke: Stroke,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Stroke {
    /// Lowercase.
    Char(char),
    F(u8),
    Menu,
}

const FUNCTION: [Named; 12] = [
    Named::F1,
    Named::F2,
    Named::F3,
    Named::F4,
    Named::F5,
    Named::F6,
    Named::F7,
    Named::F8,
    Named::F9,
    Named::F10,
    Named::F11,
    Named::F12,
];

impl Chord {
    /// `None` for presses that type, move the caret or use Alt.
    fn pressed(key: &Key, physical: Physical, modifiers: Modifiers) -> Option<Self> {
        if modifiers.alt() || modifiers.logo() {
            return None;
        }
        let (ctrl, shift) = (modifiers.command(), modifiers.shift());
        match key {
            Key::Named(Named::ContextMenu) => Some(Self {
                ctrl,
                shift,
                stroke: Stroke::Menu,
            }),
            Key::Named(named) => FUNCTION.iter().position(|f| f == named).map(|at| Self {
                ctrl,
                shift,
                stroke: Stroke::F(at as u8 + 1),
            }),
            _ if !ctrl => None,
            _ => Some(Self::char(key.to_latin(physical)?, shift)),
        }
    }

    /// With Ctrl. Shift counts only for letters. For other characters it
    /// depends on the layout, and so does which of + and = needs it.
    fn char(c: char, shift: bool) -> Self {
        let c = c.to_lowercase().next().unwrap_or(c);
        Self {
            ctrl: true,
            shift: shift && c.is_alphabetic(),
            stroke: Stroke::Char(if c == '+' { '=' } else { c }),
        }
    }

    fn parse(text: &str) -> Option<Self> {
        let (ctrl, rest) = match text.strip_prefix("Ctrl+") {
            Some(rest) => (true, rest),
            None => (false, text),
        };
        let (shift, rest) = match rest.strip_prefix("Shift+") {
            Some(rest) => (true, rest),
            None => (false, rest),
        };
        let mut chars = rest.chars();
        let chord = match (chars.next()?, chars.as_str()) {
            (c, "") if ctrl && !c.is_whitespace() && !c.is_control() => Self::char(c, shift),
            _ if rest == "Menu" => Self {
                ctrl,
                shift,
                stroke: Stroke::Menu,
            },
            ('F', number) => Self {
                ctrl,
                shift,
                stroke: Stroke::F(number.parse().ok().filter(|n| (1..=12).contains(n))?),
            },
            _ => return None,
        };
        (chord.to_string() == text).then_some(chord)
    }

    /// Keys that text fields or the replacements of an issue need.
    fn is_fixed(self) -> bool {
        self.ctrl
            && !self.shift
            && matches!(
                self.stroke,
                Stroke::Char('a' | 'c' | 'v' | 'x' | '1' | '2' | '3' | '4' | '5')
            )
    }
}

impl fmt::Display for Chord {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.ctrl {
            f.write_str("Ctrl+")?;
        }
        if self.shift {
            f.write_str("Shift+")?;
        }
        match self.stroke {
            Stroke::Char(c) => write!(f, "{}", c.to_uppercase()),
            Stroke::F(n) => write!(f, "F{n}"),
            Stroke::Menu => f.write_str("Menu"),
        }
    }
}

macro_rules! commands {
    ($($command:ident $id:literal $name:literal $chord:literal $message:expr;)*) => {
        #[derive(Clone, Copy, Debug, PartialEq, Eq)]
        pub enum Command { $($command),* }

        impl Command {
            pub const ALL: &[Self] = &[$(Self::$command),*];

            /// As the settings file holds it.
            pub fn id(self) -> &'static str {
                match self { $(Self::$command => $id),* }
            }

            pub fn name(self) -> &'static str {
                match self { $(Self::$command => $name),* }
            }

            fn default_chord(self) -> Chord {
                Chord::parse(match self { $(Self::$command => $chord),* }).expect("a valid chord")
            }

            fn message(self) -> Message {
                match self { $(Self::$command => $message),* }
            }
        }
    };
}

commands! {
    New "new" "New" "Ctrl+N" Message::New;
    Open "open" "Open" "Ctrl+O" Message::Open;
    Import "import" "Import text" "Ctrl+U" Message::Import;
    Save "save" "Save" "Ctrl+S" Message::Save;
    SaveAs "save-as" "Save As" "Ctrl+Shift+S" Message::SaveAs;
    Close "close" "Close the window" "Ctrl+W" Message::CloseRequested;
    Quit "quit" "Quit" "Ctrl+Q" Message::Quit;
    Undo "undo" "Undo" "Ctrl+Z" Message::Undo;
    Redo "redo" "Redo" "Ctrl+Shift+Z" Message::Redo;
    RedoToo "redo-too" "Redo, second key" "Ctrl+Y" Message::Redo;
    Find "find" "Find" "Ctrl+F" Message::OpenFind(false);
    Replace "replace" "Find and replace" "Ctrl+H" Message::OpenFind(true);
    FindNext "find-next" "Next match" "F3" Message::FindStep(true);
    FindPrevious "find-previous" "Previous match" "Shift+F3" Message::FindStep(false);
    ReplaceAll "replace-all" "Replace all" "Ctrl+Shift+H" Message::ReplaceAll;
    MatchCase "match-case" "Match case" "Ctrl+J" Message::ToggleCase;
    Regex "regex" "Regular expression" "Ctrl+M" Message::ToggleRegex;
    Menu "menu" "Edit menu" "Menu" Message::MenuAtCaret;
    CheckAll "check-all" "Check all" "F7" Message::CheckAll;
    Pause "pause" "Pause or resume checking" "Shift+F7" Message::TogglePause;
    NextIssue "next-issue" "Next issue" "F8" Message::Step(true);
    PreviousIssue "previous-issue" "Previous issue" "Shift+F8" Message::Step(false);
    Ignore "ignore" "Ignore issue" "Ctrl+I" Message::Ignore;
    IgnoreAll "ignore-all" "Ignore all like it" "Ctrl+Shift+I" Message::IgnoreAll;
    TurnOffRule "turn-off-rule" "Turn off rule" "Ctrl+Shift+T" Message::TurnOffRule;
    FixAll "fix-all" "Fix all" "Ctrl+Shift+A" Message::FixAll;
    ShowAll "show-all" "Show all kinds of issue" "Ctrl+Shift+F" Message::ShowAll;
    AddWord "add-word" "Add word" "Ctrl+K" Message::AddWord;
    Review "review" "Review panel" "F9" Message::TogglePanel;
    Focus "focus-mode" "Focus mode" "F10" Message::ToggleFocus;
    Fullscreen "fullscreen" "Full screen" "F11" Message::ToggleFullscreen;
    ZoomIn "zoom-in" "Zoom in" "Ctrl+=" Message::Zoom(1);
    ZoomOut "zoom-out" "Zoom out" "Ctrl+-" Message::Zoom(-1);
    ZoomReset "zoom-reset" "Normal zoom" "Ctrl+0" Message::Zoom(0);
    Quick "quick-review" "Quick Review or editor" "Ctrl+B" Message::ToggleQuick;
    QuickSelection "check-selection" "Check selection" "Ctrl+Shift+B" Message::QuickSelection;
    QuickClipboard "analyze-clipboard" "Analyze clipboard" "Ctrl+Shift+V" Message::AnalyzeClipboard;
    QuickCopy "copy-corrected" "Copy corrected text" "Ctrl+Shift+C" Message::CopyQuick;
    QuickReplace "replace-original" "Replace original" "Ctrl+Shift+E" Message::ReplaceOriginal;
    QuickDiscard "discard-quick" "Discard Quick Review" "Ctrl+Shift+X" Message::DiscardQuick;
    Discard "discard" "Discard, in a prompt" "Ctrl+D" Message::Discard;
    Reload "reload" "Reload, in a prompt" "Ctrl+R" Message::Reload;
    Settings "settings" "Settings" "Ctrl+," Message::ToggleSettings;
    NextPage "next-page" "Next settings page" "F4" Message::NextList;
    NextEntry "next-entry" "Next settings entry" "F2" Message::StepTerm(true);
    PreviousEntry "previous-entry" "Previous settings entry" "Shift+F2" Message::StepTerm(false);
    ActOnEntry "act-on-entry" "Change settings entry" "Ctrl+Shift+K" Message::RemoveTerm(None);
    Theme "theme" "Next theme" "Ctrl+T" Message::NextTheme;
    English "english" "Other English" "Ctrl+E" Message::NextDialect;
    Delay "delay" "Next delay" "Ctrl+L" Message::NextDelay;
    Rigor "rigor" "Next rigor" "Ctrl+G" Message::NextRigor;
    Reopen "reopen" "Reopen the last file" "Ctrl+Shift+O" Message::ToggleReopen;
    Autocorrect "autocorrect" "Autocorrect" "Ctrl+Shift+Y" Message::ToggleAutocorrect;
    NewSubstitution "new-substitution" "New substitution" "Ctrl+Shift+L" Message::NewSubstitution;
    Offline "offline" "Strict Offline Mode" "Ctrl+Shift+N" Message::ToggleOffline;
    Shortcut "global-shortcut" "Global shortcut" "Ctrl+Shift+G" Message::ToggleShortcut;
    KeepRunning "keep-running" "Keep running in the tray" "Ctrl+Shift+W" Message::ToggleKeepRunning;
    PowerSaving "power-saving" "Power saving" "Ctrl+Shift+P" Message::TogglePowerSaving;
    Release "release" "Free the checker when idle" "Ctrl+Shift+M" Message::NextRelease;
    Diagnostics "diagnostics" "Diagnostics" "Ctrl+Shift+D" Message::ToggleDiagnostics;
    DiagnosticReport "diagnostic-report" "Save diagnostic report" "Ctrl+Shift+R" Message::SaveDiagnostics;
}

/// The keys of every command. No two commands share one.
#[derive(Clone, Debug, PartialEq)]
pub struct Keymap(Vec<Chord>);

impl Default for Keymap {
    fn default() -> Self {
        Self(Command::ALL.iter().map(|c| c.default_chord()).collect())
    }
}

impl Keymap {
    /// The defaults with the stored choices, and whether some were unusable.
    /// Choices that clash with each other are all dropped.
    pub fn load(stored: &BTreeMap<String, String>) -> (Self, bool) {
        let mut keys = Self::default();
        let mut bad = false;
        for (id, text) in stored {
            let command = Command::ALL.iter().find(|command| command.id() == id);
            let chord = Chord::parse(text).filter(|chord| !chord.is_fixed());
            match (command, chord) {
                (Some(&command), Some(chord)) => keys.0[command as usize] = chord,
                _ => bad = true,
            }
        }
        let clash = (1..keys.0.len()).any(|i| keys.0[..i].contains(&keys.0[i]));
        if clash {
            (Self::default(), true)
        } else {
            (keys, bad)
        }
    }

    /// The choices that differ from the defaults.
    pub fn stored(&self) -> BTreeMap<String, String> {
        Command::ALL
            .iter()
            .filter(|&&command| self.of(command) != command.default_chord())
            .map(|&command| (command.id().to_owned(), self.of(command).to_string()))
            .collect()
    }

    pub fn of(&self, command: Command) -> Chord {
        self.0[command as usize]
    }

    /// A button text with the keys of its command.
    pub fn hint(&self, name: &str, command: Command) -> String {
        format!("{name} ({})", self.of(command))
    }

    /// Gives a command the pressed keys, or says why not.
    pub fn assign(&mut self, command: Command, press: &Press) -> Result<(), String> {
        let chord = if press.key == Key::Named(Named::Backspace) {
            command.default_chord()
        } else {
            Chord::pressed(&press.key, press.physical, press.modifiers)
                .ok_or("Use Ctrl with a character, or a function key.")?
        };
        if chord.is_fixed() || press.rank().is_some() {
            return Err(format!("{chord} is always the same."));
        }
        let owner = Command::ALL
            .iter()
            .find(|&&other| other != command && self.of(other) == chord);
        if let Some(owner) = owner {
            return Err(format!("{chord} belongs to “{}”.", owner.name()));
        }
        self.0[command as usize] = chord;
        Ok(())
    }

    /// What a press does, wherever the focus is.
    pub fn message(&self, press: &Press) -> Option<Message> {
        if press.key == Key::Named(Named::Escape) {
            return Some(Message::Cancel);
        }
        if let Some(rank) = press.rank() {
            return Some(Message::Accept(rank));
        }
        let chord = Chord::pressed(&press.key, press.physical, press.modifiers)?;
        let at = self.0.iter().position(|&own| own == chord)?;
        Some(Command::ALL[at].message())
    }
}

/// A key as the window system reports it.
#[derive(Clone, Debug, PartialEq)]
pub struct Press {
    pub key: Key,
    pub physical: Physical,
    pub modifiers: Modifiers,
}

impl Press {
    /// Which replacement a digit with Ctrl accepts. By position, since some
    /// layouts need Shift for digits.
    fn rank(&self) -> Option<usize> {
        if !self.modifiers.command() || self.modifiers.alt() {
            return None;
        }
        self.digit()
    }

    /// The digits 1 to 5 from zero, with any modifiers.
    fn digit(&self) -> Option<usize> {
        [
            (Code::Digit1, Code::Numpad1),
            (Code::Digit2, Code::Numpad2),
            (Code::Digit3, Code::Numpad3),
            (Code::Digit4, Code::Numpad4),
            (Code::Digit5, Code::Numpad5),
        ]
        .iter()
        .position(|&(digit, pad)| [digit, pad].map(Physical::Code).contains(&self.physical))
    }
}

/// Takes the keys of the commands before any widget inside can type them.
pub struct Listener<'a> {
    pub content: Element<'a, Message>,
    pub keys: &'a Keymap,
    /// The next key is a choice for a command.
    pub capturing: bool,
    /// The action menu takes digits, Enter and Escape.
    pub actions: bool,
}

impl Listener<'_> {
    fn message(&self, event: &Event) -> Option<Message> {
        let Event::Keyboard(keyboard::Event::KeyPressed {
            key,
            physical_key,
            modifiers,
            ..
        }) = event
        else {
            return None;
        };
        let press = Press {
            key: key.clone(),
            physical: *physical_key,
            modifiers: *modifiers,
        };
        let modifier = matches!(
            key,
            Key::Unidentified
                | Key::Named(
                    Named::Control
                        | Named::Shift
                        | Named::Alt
                        | Named::AltGraph
                        | Named::Super
                        | Named::Meta
                        | Named::CapsLock
                        | Named::NumLock
                )
        );
        if self.capturing && *key != Key::Named(Named::Escape) {
            return (!modifier).then_some(Message::Captured(press));
        }
        if self.actions && *key != Key::Named(Named::Escape) {
            // The keys of the shortcut may still be down.
            if *key == Key::Named(Named::Enter) {
                return Some(Message::Choose(0));
            }
            let sixth = [Code::Digit6, Code::Numpad6].map(Physical::Code);
            let sixth = sixth.contains(&press.physical).then_some(5);
            if let Some(index) = press.digit().or(sixth) {
                return Some(Message::Choose(index));
            }
        }
        self.keys.message(&press)
    }
}

impl Widget<Message, Theme, Renderer> for Listener<'_> {
    fn tag(&self) -> tree::Tag {
        self.content.as_widget().tag()
    }

    fn state(&self) -> tree::State {
        self.content.as_widget().state()
    }

    fn children(&self) -> Vec<Tree> {
        self.content.as_widget().children()
    }

    fn diff(&self, tree: &mut Tree) {
        self.content.as_widget().diff(tree);
    }

    fn size(&self) -> Size<Length> {
        self.content.as_widget().size()
    }

    fn layout(
        &mut self,
        tree: &mut Tree,
        renderer: &Renderer,
        limits: &layout::Limits,
    ) -> layout::Node {
        self.content.as_widget_mut().layout(tree, renderer, limits)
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
        if let Some(message) = self.message(event) {
            shell.publish(message);
            shell.capture_event();
            return;
        }
        if self.actions && matches!(event, Event::Keyboard(keyboard::Event::KeyPressed { .. })) {
            shell.capture_event();
            return;
        }
        self.content.as_widget_mut().update(
            tree, event, layout, cursor, renderer, clipboard, shell, viewport,
        );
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
        self.content
            .as_widget()
            .draw(tree, renderer, theme, style, layout, cursor, viewport);
    }

    fn mouse_interaction(
        &self,
        tree: &Tree,
        layout: Layout<'_>,
        cursor: mouse::Cursor,
        viewport: &Rectangle,
        renderer: &Renderer,
    ) -> mouse::Interaction {
        self.content
            .as_widget()
            .mouse_interaction(tree, layout, cursor, viewport, renderer)
    }

    fn operate(
        &mut self,
        tree: &mut Tree,
        layout: Layout<'_>,
        renderer: &Renderer,
        operation: &mut dyn Operation,
    ) {
        self.content
            .as_widget_mut()
            .operate(tree, layout, renderer, operation);
    }

    fn overlay<'b>(
        &'b mut self,
        tree: &'b mut Tree,
        layout: Layout<'b>,
        renderer: &Renderer,
        viewport: &Rectangle,
        translation: Vector,
    ) -> Option<overlay::Element<'b, Message, Theme, Renderer>> {
        self.content
            .as_widget_mut()
            .overlay(tree, layout, renderer, viewport, translation)
    }
}

impl<'a> From<Listener<'a>> for Element<'a, Message> {
    fn from(listener: Listener<'a>) -> Self {
        Element::new(listener)
    }
}
