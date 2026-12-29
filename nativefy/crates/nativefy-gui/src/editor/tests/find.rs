//! Find and replace.

use super::review::{Window, ctrl, ctrl_shift, escape, f, shift};
use super::*;

fn searching(text: &str, pattern: &str, with: &str, regex: bool) -> App {
    let mut app = App::new();
    app.paste(text);
    app.send(Message::OpenFind(true));
    app.send(Message::FindPattern(pattern.into()));
    app.send(Message::FindWith(with.into()));
    if regex {
        app.send(Message::ToggleRegex);
    }
    app
}

fn replace_all(app: &mut App) {
    app.send(Message::ReplaceAll);
    assert!(app.editor.find.previewing(), "{}", notice(app));
    app.send(Message::ReplaceAll);
    assert!(!app.editor.find.previewing());
}

fn selected(app: &App) -> Option<String> {
    app.editor.session.content.selection()
}

#[test]
fn matches_are_found_and_replaced_by_keyboard() {
    let source = "one two One two\nthree two";
    let mut app = App::new();
    app.paste(source);
    app.act(Action::Move(Motion::DocumentStart));
    let mut window = Window::new(app);
    window.press(ctrl("f", Code::KeyF));
    window.keys("two");
    assert_eq!(window.text(), source, "the field took the keys");
    assert_eq!(window.app.editor.find.status(), "3 matches.");
    let enter = || f(Named::Enter, Code::Enter);
    window.press(enter());
    assert_eq!(
        (window.caret(), window.app.editor.find.status().as_str()),
        (7, "1 of 3.")
    );
    assert_eq!(selected(&window.app).as_deref(), Some("two"));
    window.press(f(Named::F3, Code::F3));
    window.press(f(Named::F3, Code::F3));
    assert_eq!(window.app.editor.find.status(), "3 of 3.");
    window.press(f(Named::F3, Code::F3));
    assert_eq!(window.app.editor.find.status(), "1 of 3.");
    window.press(shift(Named::F3, Code::F3));
    assert_eq!(window.app.editor.find.status(), "3 of 3.");

    // The pattern is known, so the second field has the focus.
    window.press(ctrl("h", Code::KeyH));
    window.keys("2");
    window.press(enter());
    assert_eq!(window.text(), "one two One two\nthree 2");
    assert_eq!(window.app.editor.find.status(), "1 of 2.");
    window.press(ctrl_shift("H", Code::KeyH));
    assert!(window.app.editor.find.previewing());
    window.press(escape());
    assert!(!window.app.editor.find.previewing() && window.app.editor.find.open);
    window.press(ctrl_shift("H", Code::KeyH));
    window.press(ctrl_shift("H", Code::KeyH));
    assert_eq!(window.text(), "one 2 One 2\nthree 2");
    assert_eq!(
        notice(&window.app),
        "Replaced 2 matches. One undo (Ctrl+Z) restores the text."
    );
    window.press(ctrl("z", Code::KeyZ));
    window.press(ctrl("z", Code::KeyZ));
    assert_eq!(window.text(), source);

    // The text has the focus again.
    window.press(escape());
    assert!(!window.app.editor.find.open);
    window.keys("x");
    assert_eq!(window.text().len(), source.len() + 1);
}

#[test]
fn case_and_patterns_are_choices() {
    let mut app = searching("Cat cat c.t", "cat", "", false);
    assert_eq!(app.editor.find.status(), "2 matches.");
    app.send(Message::ToggleCase);
    assert_eq!(app.editor.find.status(), "1 match.");
    app.send(Message::FindPattern("c.t".into()));
    assert_eq!(app.editor.find.status(), "1 match.");
    app.send(Message::ToggleRegex);
    assert_eq!(app.editor.find.status(), "2 matches.");
}

#[test]
fn only_a_pattern_expands_groups() {
    let mut app = searching("ann lee, bob ray", r"(\w+) (\w+)", "${2} $1", true);
    replace_all(&mut app);
    assert_eq!(app.text(), "lee ann, ray bob");
    app.send(Message::Undo);
    assert_eq!(app.text(), "ann lee, bob ray");

    let mut app = searching("a (b) a", "(b)", "$0 ${1} $$", false);
    replace_all(&mut app);
    assert_eq!(app.text(), "a $0 ${1} $$ a");
}

#[test]
fn a_match_keeps_its_surroundings_when_replaced() {
    let mut app = searching("foo food\nfoo", r"\bfoo\b", "bar", true);
    replace_all(&mut app);
    assert_eq!(app.text(), "bar food\nbar");
    let mut app = searching(" ", r"\d$", "", true);
    let path = app.file("a.txt", "a1\r\nb2\r\n");
    app.send(Message::Undo);
    app.open(&path);
    replace_all(&mut app);
    assert_eq!(app.text(), "a\r\nb\r\n");
}

#[test]
fn empty_matches_are_skipped_and_said() {
    for pattern in ["x*", "^", "$", r"\b", "(?:)", "|"] {
        let mut app = searching("abc\n\nabc", pattern, "-", true);
        assert_eq!(
            app.editor.find.status(),
            "No matches. Empty matches are skipped."
        );
        app.send(Message::FindStep(true));
        app.send(Message::ReplaceOne);
        app.send(Message::ReplaceAll);
        assert_eq!(notice(&app), "Nothing to replace.");
        assert_eq!(app.text(), "abc\n\nabc");
    }
    let mut app = searching("axxb", "x*", "-", true);
    replace_all(&mut app);
    assert_eq!(app.text(), "a-b");
}

#[test]
fn part_of_a_character_is_never_a_match() {
    let source = "e\u{301} e 👨\u{200D}👩 👩 \r\n";
    for (pattern, count) in [("e", 1), ("👩", 1), ("\\n", 0), ("\\r\\n", 1)] {
        let mut app = searching("", pattern, "", true);
        let path = app.file("a.txt", source);
        app.open(&path);
        assert_eq!(app.editor.find.matches.len(), count, "{pattern}");
    }
}

#[test]
fn unusable_patterns_are_explained() {
    for (pattern, problem) in [
        ("(", "The pattern is not valid."),
        (r"\w{1000}{100}", "The pattern is too large."),
        ("(?=a)", "The pattern is not valid."),
    ] {
        let mut app = searching("a", pattern, "", true);
        assert_eq!(app.editor.find.status(), problem);
        app.send(Message::ReplaceAll);
        assert_eq!(app.text(), "a");
        app.send(Message::FindPattern("a".into()));
        assert_eq!(app.editor.find.status(), "1 match.");
    }
}

#[test]
fn a_preview_ends_with_any_change() {
    let mut app = searching("aa", "a", "b", false);
    app.send(Message::ReplaceAll);
    app.send(Message::FindWith("c".into()));
    assert!(!app.editor.find.previewing());
    app.send(Message::ReplaceAll);
    app.type_in("a");
    assert!(!app.editor.find.previewing());
    assert_eq!(app.text(), "aaa");
    app.send(Message::ReplaceAll);
    app.send(Message::ToggleQuick);
    assert!(!app.editor.find.previewing());
    app.send(Message::ToggleQuick);
    assert_eq!(app.text(), "aaa");
}

#[test]
fn replacing_reaches_code_but_keeps_the_limits_of_paste() {
    let mut app = App::new();
    let path = app.file("a.md", "`teh` teh\n\n```\nteh\n```\n");
    app.open(&path);
    app.send(Message::OpenFind(true));
    app.send(Message::FindPattern("teh".into()));
    app.send(Message::FindWith("the".into()));
    replace_all(&mut app);
    assert_eq!(app.text(), "`the` the\n\n```\nthe\n```\n");

    let source = "a".repeat(2000);
    let mut app = searching(&source, "a", &"b".repeat(1000), false);
    app.send(Message::ReplaceAll);
    app.send(Message::ReplaceAll);
    assert_eq!(app.text(), source);
    assert!(notice(&app).starts_with("Not added."));
    let mut app = searching("a", "a", "\0", false);
    app.send(Message::ReplaceAll);
    app.send(Message::ReplaceAll);
    assert_eq!(app.text(), "a");
}

#[test]
fn equal_text_is_not_a_change() {
    let mut app = searching("ab", "a", "a", false);
    app.send(Message::ReplaceAll);
    assert!(!app.editor.find.previewing());
    assert_eq!(notice(&app), "The matches already have this text.");
}

#[test]
fn nothing_is_replaced_under_a_prompt() {
    let mut app = searching("aa", "a", "b", false);
    app.send(Message::New);
    app.send(Message::ReplaceAll);
    app.send(Message::FindStep(true));
    app.send(Message::ReplaceOne);
    assert_eq!(app.text(), "aa");
    assert!(!app.editor.find.previewing());
}

proptest! {
    #[test]
    fn replacing_all_is_one_reversible_step(
        source in "[ab\n ]{0,40}", pattern in "[ab ]{1,3}", with in "[ab]{0,3}",
    ) {
        let mut app = searching(&source, &pattern, &with, false);
        app.send(Message::ToggleCase);
        let before = app.text().to_owned();
        if app.editor.find.matches.is_empty() || pattern == with {
            return Ok(());
        }
        replace_all(&mut app);
        prop_assert_eq!(app.text(), before.replace(&pattern, &with));
        prop_assert_eq!(app.editor.session.content.text(), app.text());
        app.send(Message::Undo);
        prop_assert_eq!(app.text(), before);
    }
}

/// Run in release with `--ignored --nocapture`, on the largest document.
#[test]
#[ignore = "timing"]
fn search_cost() {
    let source = "We saw teh results and they was clear. ".repeat((MAX_BYTES - 4) / 39);
    for pattern in [
        "e",
        "zzz",
        r"\w+",
        r"(\w+ ){20}",
        r"(a|e|s|t| )*q",
        r"[^z]{200}z",
        r"(.*)(.*)(.*)(.*)x",
        r"(?:\w\W?){25}!",
        r"(?:\w| ){60}!",
        r"(\w*)(\w*)(\w*)(\w*)(\w*) !",
        "x*",
    ] {
        let mut app = App::new();
        app.paste(&source);
        app.send(Message::OpenFind(true));
        app.send(Message::ToggleRegex);
        let start = Instant::now();
        app.send(Message::FindPattern(pattern.into()));
        let found = start.elapsed().as_secs_f64() * 1e3;
        let status = app.editor.find.status();
        let start = Instant::now();
        app.send(Message::ReplaceAll);
        app.send(Message::ReplaceAll);
        app.send(Message::ReplaceAll);
        let replaced = start.elapsed().as_secs_f64() * 1e3;
        println!("{pattern}: {found:.0} ms, {status} Replace all {replaced:.0} ms");
    }
}
