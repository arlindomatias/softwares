# Review workspace

[Plan](../PLANNING.md) · English-only interface. Minimal layout with System, Light and Dark themes. Follow the system by default.

```text
Nativefy       File    Edit    View    Tools    Settings
 manuscript.md  •   |   Quick Review
───────────────────────────────────┬────────────────────────────
 The results indicates a change.   │ Review           1 issue
             ~~~~~~~~~             │ Subject–verb agreement
                                   │ indicates → indicate
                                   │ “Results” is plural.
                                   │ [Accept] [Ignore] [More]
                                   │ [Fix all] [Analyze with AI]
───────────────────────────────────┴────────────────────────────
 5 words   1 issue   English (US)   Biomedical   Local analysis
```

Keep one editor slot and one independent reusable Quick Review tab. Show dirty status and clearly mark detached imports. Keep the collapsible review panel on the right, basic metrics below and settings in a separate window. Restore scroll and selection when switching. Empty startup is the default.

## Review interactions

Clicking an underline opens a local popup and selects the matching card. Selecting a card scrolls the editor to its anchored range. Offer keyboard equivalents, visible focus, next/previous finding, Escape to dismiss and screen-reader names. The MVP ships without screen-reader support, because [Iced 0.14 has none](EDITOR_LAYOUT.md#input-methods-and-accessibility). Preserve typing focus on asynchronous updates. Use distinct text labels and underline patterns in addition to color.

| Color | Label |
|---|---|
| Red | Spelling |
| Blue | Grammar |
| Yellow | Clarity and readability |
| Purple | Style and AI suggestions |
| Green | Scientific conventions |
| Orange | Inconsistency and contextual uncertainty |

Show up to five ranked replacements, a local explanation and rule actions. Keep AI edits inline with inserted/deleted text and explicit source labels. Show progress, cancellation, paused status, offline restrictions, unavailable features, errors and genuine zero findings as distinct states. Avoid reporting a clean document while work remains.

### As implemented (NAT-011)

| Label | Color | Underline | Rules |
|---|---|---|---|
| Spelling | Red | Wavy | Spelling |
| Grammar | Blue | Double | Mechanics, agreement, verbs and phrases |
| Clarity | Yellow | Dotted | Sentence review |
| Consistency | Orange | Dashed | Word choice in context, regional spelling |

- The label and the pattern repeat what color says.
- Settings are a panel inside the window. A second window was not needed.
- The review panel and settings share the right side.
- The panel shows 40 cards around the selection.
- The popup stays left of the panel. It may cover text.
- Buttons take no keyboard focus. Each one shows its key.
- Keys are listed in the [README](../README.md#review-keys). Settings can change them.
- Markdown counts update when the check reports, not per keystroke.

### Network and diagnostics (NAT-012)

- Both switches are in the settings panel.
- Ctrl+Shift+N switches Strict Offline Mode.
- Ctrl+Shift+D switches diagnostics. Ctrl+Shift+R saves the report.
- The panel says analysis always runs on this computer.
- A separate line says whether the block is enforced.
- It says that only the Packs page goes online, when asked.
- It says this is not an operating system sandbox.

### Global shortcut

- Ctrl+Shift+G or a button switches it in settings.
- A line below shows the desktop's answer.
- It asks you to press the keys as a test.

### Quick Review as implemented for NAT-017

- The window shows one view at a time.
- Ctrl+B or a button switches between them.
- There is no tab bar and no menu bar.
- Each view keeps text, caret, scroll, undo and findings.
- Ignores, counts and the popup are also per view.
- Dialect, dictionary, pause and settings are shared.
- The Quick Review toolbar names the view and its actions.
- The bottom line says the text stays here.
- It names the current selection or the clipboard.
- It never names the source program.
- Prompts belong to their view.
- A prompt offers Copy, Discard or Cancel.
- Keys are listed in the [README](../README.md#quick-review-keys).

#### Replace original

- The button is active only when the text can go back.
- The bottom line names the program then.
- A notice says why nothing was replaced, or that the result is unclear.
- Settings, Exclusions lists the programs that are not read.

#### One kind of issue

- Fix spelling and Fix grammar open the first issue of that kind.
- The other kinds are hidden, and the status line counts them.
- Ctrl+Shift+F or a button shows all kinds.
- The number of issues below always covers every kind.

### Review controls as implemented for NAT-014

- The review panel offers Fix all with the number of safe changes.
- The preview groups equal changes. The same key applies them.
- Any edit or setting change closes the preview.
- A finding can be ignored once, ignored in the document or have its rule turned off.
- Settings have pages. F4 moves between them.

## Editor and preferences

Support Find and Replace (Ctrl+F and Ctrl+H), bounded regular expressions with preview, zoom, font family and size, line spacing, wrapping, optional line numbers, focus and fullscreen modes, keyboard remapping and editor context menu. Support undo and redo for editing and bulk changes. Provide pause, configurable delay and full recheck. Keep inactive future features out of the MVP interface.

Settings group appearance, editor, profile, English variant, rules, resources, personal dictionary, keyboard, desktop exclusions, power, privacy, AI, usage and updates. Disable network actions with an explanation in Strict Offline Mode. Distinguish local analysis from an enforced network block.

### Editor controls as implemented for NAT-015

- Ctrl+F and Ctrl+H open a bar above the text.
- Every match is shaded. The current one also has a frame.
- Replace all lists its changes first. The same key applies them.
- Empty matches are skipped, and the bar says so.
- The view page sets zoom, font, size, spacing, line breaks and line numbers.
- Lines always break at the edge. The editor cannot scroll sideways.
- The choice is to break between words or anywhere.
- Three font families are offered, not every installed font.
- Focus mode leaves the text and one button.
- Zoom, fonts and shortcuts are kept. The two modes are not.
- The edit menu opens at the pointer or the caret.
- Arrow keys do not move inside it. Each item shows its key.
- Buttons show the current key after a change.
- A key that another command has is refused, with its owner.

### Background page as implemented for NAT-016

- Ctrl+W closes the window. Ctrl+Q quits.
- By default closing leaves Nativefy in the tray.
- The unsaved work prompt then also offers Keep for later. It minimizes the window.
- The page says what closing does on this desktop.
- Power saving waits at least 1.5 s before a check. Counts wait for it.
- It shows a long check only when it is complete. The findings are the same.
- The checker leaves memory at once, after 1 or 5 minutes, or never.

## Statistics and reports

Compute words, characters, sentences, paragraphs, estimated reading time, mean sentence length, lexical diversity, token frequencies, Flesch Reading Ease, Flesch–Kincaid Grade Level, Gunning Fog, passive percentage, category totals and a 0–100 writing score. Use analyzed prose only. MVP shows words, characters and issue counts. Update heavy statistics separately.

Define W as words, S as sentences, Y as estimated syllables and C as complex words with at least three syllables under documented exclusions. Reading Ease uses 206.835 − 1.015W/S − 84.6Y/W. Grade uses 0.39W/S + 11.8Y/W − 15.59. Fog uses 0.4(W/S + 100C/W). Report undefined values as unavailable. Document tokenization, syllable heuristics, reading speed and the length sensitivity of unique words divided by W. Show passive count over analyzable sentences. Explain specialist vocabulary bias.

Calibrate and publish score weights against reviewed samples before enabling the composite. Show deductions by category and denominator. Never equate readability with scientific quality. Export PDF and Markdown locally on request with findings, alternatives, explanations, metrics, before/after comparison and accepted/rejected decisions for the current session. Preview sensitive excerpts. Escape markup, embed permitted fonts and avoid external rendering services.
