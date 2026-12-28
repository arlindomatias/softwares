//! T03: the Markdown projection and protected spans.

use std::ops::Range;

use nativefy_core::{Document, EditError};
use nativefy_documents::{Kind, Projection, keeps_structure, project};
use proptest::collection::vec;
use proptest::prelude::*;
use proptest::sample::select;

fn prose<'a>(text: &'a str, projection: &Projection) -> Vec<&'a str> {
    projection.prose.iter().map(|r| &text[r.clone()]).collect()
}

fn check_tiling(text: &str, projection: &Projection) {
    let mut all: Vec<&Range<usize>> = projection
        .prose
        .iter()
        .chain(&projection.protected)
        .collect();
    all.sort_by_key(|r| r.start);
    let mut end = 0;
    for range in all {
        assert_eq!(range.start, end, "{text:?}");
        assert!(range.end > range.start);
        assert!(text.is_char_boundary(range.end));
        end = range.end;
    }
    assert_eq!(end, text.len());
}

/// Every word of the source that must never count as prose is spelled `zz…`.
const DOCUMENT: &str = "---
title: zzfront
---

# Heading words {#zzid .zzclass}

Some *emphasis* and **strong** text with `zzcode` and ``zz ` tick``.
A [link text](http://zz.example/zzpath \"zztitle\") and ![alt words](zzimage.png).
See <http://zz.example> or zz@example.com or https://zz.example/a_zz_b now.
A [reference link][zzlabel], a [zzshortcut] and a [zzcollapsed][].

Text <span class=\"zzattr\">inside span</span> and <kbd>zzkey</kbd> end.
Math $zz^2$ here, a note[^zznote] &amp; \\* done.

```zzlang
zzfenced `zz`
```

    zzindented

<div>
zzhtml block
</div>

<!-- zzcomment -->

- list item
  - nested item with `zzmore`
    - [x] third level

> [!NOTE]
> quoted words

| head one | head two |
|:---------|---------:|
| cell     | `zzcell` |

[zzlabel]: http://zz.example \"zztitle\"
[zzshortcut]: /zz
[zzcollapsed]: /zz

[^zznote]: footnote words
";

#[test]
fn markdown_protects_code_addresses_and_markup() {
    for text in [
        DOCUMENT.to_owned(),
        DOCUMENT.replace('\n', "\r\n"),
        DOCUMENT.replace('\n', "\r"),
    ] {
        let projection = project(&text, Kind::Markdown);
        check_tiling(&text, &projection);
        let all = prose(&text, &projection).join("\n");
        assert!(!all.contains("zz"), "{all}");
        for markup in ['#', '*', '`', '|', '<', '>', '[', ']', '$', '&'] {
            assert!(!all.contains(markup), "{markup} in {all}");
        }
        for words in [
            "Heading words",
            "emphasis",
            "strong",
            "link text",
            "alt words",
            "reference link",
            "inside span",
            "list item",
            "nested item with",
            "third level",
            "quoted words",
            "head one",
            "cell",
            "footnote words",
        ] {
            assert!(all.contains(words), "{words:?} missing from {all}");
        }
    }
}

#[test]
fn plain_text_is_one_range() {
    let text = "# not `markdown` http://x\r\n";
    let projection = project(text, Kind::Text);
    assert_eq!(
        projection.prose,
        std::iter::once(0..text.len()).collect::<Vec<_>>()
    );
    assert!(projection.protected.is_empty());
    assert!(project("", Kind::Text).prose.is_empty());
    check_tiling("", &project("", Kind::Markdown));
}

#[test]
fn proposals_cannot_touch_protected_text() {
    let text = "Run `the code` with *care* now.\n";
    let document = Document::new(text);
    let snapshot = document.snapshot();
    let protection = project(text, Kind::Markdown).protection(&snapshot).unwrap();
    let mut document = document;
    for range in [5..8, 3..6, 4..4, 0..text.len()] {
        let proposal = snapshot.propose(range, "x").unwrap();
        assert_eq!(
            document.apply(&proposal, &protection),
            Err(EditError::Protected)
        );
    }
    assert_eq!(document.text(), text);
}

#[test]
fn structure_check_catches_changed_markup() {
    let changed = |before, after| !keeps_structure(Kind::Markdown, before, after);
    assert!(!changed("A *word* here.", "A *term* here."));
    assert!(!changed("a, b", "a and b"));
    assert!(changed("A *word* here.", "A *word * here."));
    assert!(changed("A *word* here.", "A ** here."));
    assert!(changed("Word one.", "1. one."));
    assert!(changed("Word one.", "# one."));
    assert!(changed("a `x` b", "a` `x` b"));
    assert!(changed("[a](u) b", "[a] (u) b"));
    assert!(changed("text\nmore", "text  \nmore"));
    assert!(keeps_structure(Kind::Text, "a", "# a"));
}

const BLOCKS: &[&str] = &[
    "Plain words in a line.",
    "# Title words",
    "Title\n=====",
    "Some *em* and **bold** and ~~gone~~ words.",
    "A `code span` and ``a ` b`` here.",
    "```rust\nlet words = 1;\n```",
    "~~~\nfenced words\n~~~",
    "    indented words",
    "A [link words](http://example.org/a_b) end.",
    "A [word][ref] and [short] end.\n\n[ref]: http://x.org\n[short]: /s",
    "<http://example.org> and user@example.org words",
    "go to www.example.org/a*b*c today",
    "<div>\nhtml words\n</div>",
    "inline <code>words here</code> after",
    "- one item\n  - two item\n    1. three item",
    "> quoted words\nlazy words",
    "| a word | b word |\n|---|---|\n| c | `d` |",
    "term[^1] here\n\n[^1]: note words",
    "word  \nnext word",
    "---",
    "Math $x + y$ inline",
    "*nested `code` words*",
];

fn markdown() -> impl Strategy<Value = String> {
    let front = proptest::option::of(Just("---\ntitle: front words\n---"));
    (
        front,
        vec(select(BLOCKS), 0..8),
        select(vec!["\n", "\r\n", "\r"]),
    )
        .prop_map(|(front, blocks, ending)| {
            let mut all: Vec<&str> = front.into_iter().collect();
            all.extend(blocks);
            all.join("\n\n").replace('\n', ending)
        })
}

const SOUP: &[&str] = &[
    "a",
    "word",
    " ",
    "  ",
    "\n",
    "\r\n",
    "\r",
    "*",
    "_",
    "`",
    "```",
    "~~~",
    "[",
    "]",
    "(",
    ")",
    "<",
    ">",
    "!",
    "#",
    "-",
    "+",
    "|",
    ":",
    "\\",
    "&",
    ";",
    "$",
    "^",
    "{",
    "}",
    "=",
    "\t",
    "é",
    "👨\u{200D}👩",
    "http://",
    "www.",
    "@",
    ".",
    "<code>",
    "</code>",
    "<!--",
    "-->",
    "---",
];

/// Whole words of letters inside prose.
fn words(text: &str, projection: &Projection) -> Vec<Range<usize>> {
    let mut all = Vec::new();
    for range in &projection.prose {
        let mut start = None;
        let end = range.end;
        for (at, c) in text[range.clone()]
            .char_indices()
            .map(|(at, c)| (at + range.start, c))
            .chain([(end, ' ')])
        {
            match (start, c.is_alphabetic()) {
                (None, true) => start = Some(at),
                (Some(from), false) => {
                    all.push(from..at);
                    start = None;
                }
                _ => {}
            }
        }
    }
    all
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(1000))]

    #[test]
    fn ranges_tile_any_source(pieces in vec(select(SOUP), 0..60)) {
        let text = pieces.concat();
        for kind in [Kind::Markdown, Kind::Text] {
            check_tiling(&text, &project(&text, kind));
        }
    }

    #[test]
    fn replacing_words_keeps_protected_bytes_and_structure(
        text in markdown(),
        replacement in select(vec!["x", "longer", "é", "Zeta"]),
    ) {
        let projection = project(&text, Kind::Markdown);
        check_tiling(&text, &projection);
        let mut document = Document::new(text.clone());
        let snapshot = document.snapshot();
        let protection = projection.protection(&snapshot).unwrap();
        let proposals: Vec<_> = words(&text, &projection)
            .into_iter()
            .map(|range| snapshot.propose(range, replacement).unwrap())
            .collect();
        // Every word of prose may be replaced, all at once.
        document.apply_all(&proposals, &protection).unwrap();
        let after = document.text().to_owned();
        prop_assert!(keeps_structure(Kind::Markdown, &text, &after), "{text:?} -> {after:?}");

        let kept = |text: &str, projection: &Projection| -> Vec<String> {
            projection.protected.iter().map(|r| text[r.clone()].to_owned()).collect()
        };
        prop_assert_eq!(
            kept(&text, &projection),
            kept(&after, &project(&after, Kind::Markdown))
        );
        document.undo();
        prop_assert_eq!(document.text(), text);
    }
}
