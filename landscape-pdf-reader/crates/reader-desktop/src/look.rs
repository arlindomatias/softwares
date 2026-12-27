//! The colors, the font and the icons of the panel and the menus.

use std::sync::Arc;

use eframe::egui::style::{Selection, WidgetVisuals, Widgets};
use eframe::egui::{
    Color32, Context, CornerRadius, FontData, FontDefinitions, FontFamily, FontTweak, Stroke,
    Theme, Visuals,
};

/// The icons of Lucide, in the order of `packaging/icons.py`.
pub mod icons {
    pub const CHAPTERS: &str = "\u{F0000}";
    pub const PAGES: &str = "\u{F0001}";
    pub const NOTES: &str = "\u{F0002}";
    pub const SEARCH: &str = "\u{F0003}";
    pub const CHAT: &str = "\u{F0004}";
    pub const OPEN: &str = "\u{F0005}";
    pub const MENU: &str = "\u{F0006}";
    // U+F0007 is an eye. Nothing shows it now.
    pub const BACK: &str = "\u{F0008}";
    pub const FORWARD: &str = "\u{F0009}";
    pub const UP: &str = "\u{F000A}";
    pub const DOWN: &str = "\u{F000B}";
    pub const MINUS: &str = "\u{F000C}";
    pub const PLUS: &str = "\u{F000D}";
    pub const CLOSE: &str = "\u{F000E}";
    pub const HAND: &str = "\u{F000F}";
    pub const TEXT: &str = "\u{F0010}";
    pub const CHAPTER: &str = "\u{F0011}";
}

struct Palette {
    accent: Color32,
    background: Color32,
    /// The sidebar, the fields and the buttons.
    surface: Color32,
    line: Color32,
    text: Color32,
    weak: Color32,
    /// Behind what is chosen or under the pointer.
    soft: Color32,
    warning: Color32,
    error: Color32,
}

const DAY: Palette = Palette {
    accent: Color32::from_rgb(0x20, 0x5f, 0xd0),
    background: Color32::from_rgb(0xff, 0xff, 0xff),
    surface: Color32::from_rgb(0xf3, 0xf6, 0xfa),
    line: Color32::from_rgb(0xe1, 0xe6, 0xee),
    text: Color32::from_rgb(0x1d, 0x29, 0x3c),
    weak: Color32::from_rgb(0x60, 0x6c, 0x7f),
    soft: Color32::from_rgb(0xe4, 0xec, 0xf9),
    warning: Color32::from_rgb(0x9a, 0x4a, 0x00),
    error: Color32::DARK_RED,
};

const NIGHT: Palette = Palette {
    accent: Color32::from_rgb(0x8c, 0xba, 0xff),
    background: Color32::from_rgb(0x17, 0x1d, 0x28),
    surface: Color32::from_rgb(0x22, 0x2b, 0x39),
    line: Color32::from_rgb(0x33, 0x3f, 0x50),
    text: Color32::from_rgb(0xed, 0xf2, 0xfc),
    weak: Color32::from_rgb(0xab, 0xb9, 0xcf),
    soft: Color32::from_rgb(0x25, 0x30, 0x42),
    warning: Color32::from_rgb(0xff, 0x8f, 0x00),
    error: Color32::LIGHT_RED,
};

fn visuals(theme: Theme) -> Visuals {
    let (colors, base) = match theme {
        Theme::Light => (DAY, Visuals::light()),
        Theme::Dark => (NIGHT, Visuals::dark()),
    };
    let widget = |fill, weak_fill, edge, text| WidgetVisuals {
        bg_fill: fill,
        weak_bg_fill: weak_fill,
        bg_stroke: edge,
        corner_radius: CornerRadius::same(6),
        fg_stroke: Stroke::new(1.5, text),
        expansion: 0.0,
    };
    let line = Stroke::new(1.0, colors.line);
    let edge = |width| Stroke::new(width, colors.accent);
    Visuals {
        widgets: Widgets {
            noninteractive: widget(colors.background, colors.background, line, colors.text),
            inactive: widget(colors.line, colors.surface, line, colors.text),
            hovered: widget(colors.soft, colors.soft, edge(1.0), colors.accent),
            // Also what has the keyboard. egui takes the color of strong text from it.
            active: widget(colors.soft, colors.soft, edge(2.0), colors.text),
            open: widget(colors.soft, colors.soft, line, colors.text),
        },
        selection: Selection {
            bg_fill: colors.soft,
            stroke: Stroke::new(1.0, colors.accent),
        },
        weak_text_color: Some(colors.weak),
        hyperlink_color: colors.accent,
        faint_bg_color: colors.surface,
        extreme_bg_color: colors.surface,
        warn_fg_color: colors.warning,
        error_fg_color: colors.error,
        window_fill: colors.background,
        window_stroke: line,
        panel_fill: colors.background,
        ..base
    }
}

fn fonts() -> FontDefinitions {
    let mut fonts = FontDefinitions::default();
    let inter = FontData::from_static(include_bytes!("../fonts/Inter-Regular.ttf"));
    let lucide = FontData::from_static(include_bytes!("../fonts/Lucide-Reader.ttf"));
    let lucide = lucide.tweak(FontTweak {
        scale: 1.25,
        // Lucide draws its icons above the line of the text.
        y_offset_factor: 0.2,
        ..Default::default()
    });
    fonts.font_data.insert("Inter".into(), Arc::new(inter));
    fonts.font_data.insert("Lucide".into(), Arc::new(lucide));
    let family = fonts.families.entry(FontFamily::Proportional).or_default();
    // The fonts of egui stay behind them for symbols.
    family.splice(0..0, ["Inter".into(), "Lucide".into()]);
    fonts
}

pub fn apply(ctx: &Context) {
    ctx.set_fonts(fonts());
    for theme in [Theme::Light, Theme::Dark] {
        ctx.set_visuals_of(theme, visuals(theme));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn contrast(a: Color32, b: Color32) -> f64 {
        let light = |color: Color32| {
            let part = |value: u8| {
                let value = f64::from(value) / 255.0;
                if value <= 0.04045 {
                    value / 12.92
                } else {
                    ((value + 0.055) / 1.055).powf(2.4)
                }
            };
            0.2126 * part(color.r()) + 0.7152 * part(color.g()) + 0.0722 * part(color.b())
        };
        let (a, b) = (light(a), light(b));
        (a.max(b) + 0.05) / (a.min(b) + 0.05)
    }

    #[test]
    fn both_modes_have_the_chosen_colors_and_readable_text() {
        for (theme, accent, background) in [
            (Theme::Light, "#205fd0ff", "#ffffffff"),
            (Theme::Dark, "#8cbaffff", "#171d28ff"),
        ] {
            let look = visuals(theme);
            assert_eq!(look.selection.stroke.color.to_hex(), accent);
            assert_eq!(look.panel_fill.to_hex(), background);
            assert_eq!(look.dark_mode, theme == Theme::Dark);
            for (name, text) in [
                ("text", look.text_color()),
                ("weak", look.weak_text_color()),
                ("strong", look.strong_text_color()),
                ("warning", look.warn_fg_color),
                ("error", look.error_fg_color),
                ("link", look.hyperlink_color),
            ] {
                for fill in [look.panel_fill, look.extreme_bg_color] {
                    let ratio = contrast(text, fill);
                    assert!(ratio >= 4.5, "{theme:?}, {name}: {ratio:.2}");
                }
            }
            let widgets = &look.widgets;
            for widget in [
                &widgets.inactive,
                &widgets.hovered,
                &widgets.active,
                &widgets.open,
            ] {
                assert!(contrast(widget.text_color(), widget.weak_bg_fill) >= 4.5);
            }
            let chosen = &look.selection;
            assert!(contrast(chosen.stroke.color, chosen.bg_fill) >= 4.5);
        }
    }
}
