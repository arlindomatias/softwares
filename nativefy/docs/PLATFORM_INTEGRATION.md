# Desktop integration

[Plan](../PLANNING.md) · Ubuntu 26.04 x86_64 first on GNOME and KDE Plasma. Test Wayland first and X11 where available. Windows 10 and 11 x86_64 follow.

## Selection flow

Select text → press configurable **Ctrl+Alt+A** → choose an action in Nativefy's own menu → review in the main window's Quick Review tab. The trigger is a global shortcut. Ordinary right-click behavior in other editors stays unchanged.

Offer Analyze, Analyze with AI, Fix spelling, Fix grammar, Improve clarity, Improve academic writing, Translate to English and Open Nativefy. Label remote actions, honor network policy and require an explicit request before sending. Local shortcuts to fixes open a preview. Never apply silently to another app.

Request the shortcut through the desktop portal when available. Handle user consent, rebinding, collisions, cancellation, lost sessions and layout changes. Use native registration on Windows and available X11 facilities on X11. Display the actual binding. Anchor near the pointer only when supported. Otherwise show a keyboard-accessible menu in an allowed window. If registration fails, offer desktop-configured activation and tray entry.

| Capability | Required evidence | Result |
|---|---|---|
| Full | Authorized read, stable source and selection identity, safe write method | Review and explicit Replace original |
| Partial | Authorized selection read only | Review and Copy corrected text |
| Basic | No reliable read | Ask the user to copy, then choose Analyze clipboard or paste manually |

Test selection, anchoring, tray, focus return and replacement independently. Investigate accessibility APIs only for the requested operation. Test an optional narrowly scoped GNOME Shell extension if needed, including enabled, disabled and version mismatch. Keep the basic path on KDE and GNOME without extensions. Never require broad input interception or elevated rights.

The [capability probe](DESKTOP_CAPABILITIES.md) records what GNOME and Plasma allow. It holds no real-session proof yet.

### Action menu as implemented

- Ctrl+Alt+A brings the window forward with five entries.
- Analyze, Fix spelling, Fix grammar, Analyze clipboard and Open Nativefy.
- The digits 1 to 5 choose. Enter takes the first. Escape closes it.
- Nothing is read before the choice.
- It is a row in the window, not a popup at the pointer.
- Remote entries wait for AI delivery. They are not shown.
- If no selection can be read, a hint names the clipboard way.
- The way back is Replace original where it works. Otherwise it is Copy corrected text and paste.

### Shortcut as implemented

`nativefy-platform` asks the portal for Ctrl+Alt+A only when told. It reads no selection. The settings switch is off by default. Later starts bind again by themselves.

| State | Meaning |
|---|---|
| Bound | The desktop's trigger text. Display only. |
| NotBound | The desktop bound no key. |
| Denied | The consent request was refused. |
| Unavailable | A fixed reason code, such as `not-registered` or `backend-lost`. |

- A lost portal or backend ends the session. The caller decides when to bind again.
- Nothing retries a consent dialog. A denial turns the switch off.
- The desktop entry is `packaging/nativefy.desktop`. See [packaging](../packaging/README.md).

## Replacement transaction

1. At invocation only, retain the prior Nativefy state, source app, document/control identity, selection and available format metadata in memory. Do not assume foreground focus is preserved when the menu opens. Skip excluded apps and detected protected fields before reading. Unknown target safety blocks automated capture.
2. On Replace original, reacquire the original control through permitted APIs. Verify identity, focus, range and text immediately before writing. An identical string in a different control is insufficient. If identity, focus or selection is uncertain, stop and offer Copy.
3. Prefer a targeted edit preserving available rich formats. Warn and request confirmation before plain-text replacement when formatting may be lost. If clipboard transfer is necessary, preserve supported formats temporarily and restore only after consumer completion and only if Nativefy still owns that clipboard generation. Never overwrite a newer user copy.
4. Confirm one write. Never retry an uncertain write. On success restore the previous visibility and editor context, including caret and dirty buffer. On failure keep the corrected text available. Explicit Copy leaves the new clipboard intact.

### Replacement as implemented

NAT-018 built this in `crates/nativefy-platform/src/access.rs`. It uses the accessibility bus, not the clipboard.

1. The shortcut finds the active window and its focused field. It reads no text. It takes 300 ms at most for a program that hangs, 700 ms in all.
2. After the choice it reads the selection and the text around it, once.
3. Replace original reads all of it again. Any difference stops it.
4. It inserts the new text, looks at the result, then deletes the old text and looks again.
5. It never tries twice. An unclear result is reported as unclear.
6. On success the window returns to the tray or to the view it had.

- The new text goes in first. So a failure between both steps loses nothing.
- Undo in the other editor therefore takes two steps.
- Focus cannot be checked before the write, because Nativefy has it. The object, the whole text and the selection must be equal instead.
- Only listed programs are written to. All of them hold plain text, so no format can be lost.
- Rich text editors are not listed. They keep the copy way.
- Nothing turns accessibility on. Qt programs show nothing while it is off.
- No clipboard content is replaced, so none needs restoring.
- An optional GNOME extension was assessed. It adds nothing here. See [the assessment](DESKTOP_CAPABILITIES.md#would-a-gnome-extension-help).

**Exclusions.** Password fields and password managers are never read. The sixth menu entry adds the program at hand. If a program cannot be identified and the user excluded any, nothing is read. The clipboard entry always works, since the user copied that text.

## Tray and system surfaces

No automatic startup at login. Close hides to tray by default once a visible recovery path exists. Users can choose Quit on close. If a desktop lacks tray support, keep a reachable minimized window. Offer Open Nativefy, Analyze clipboard, Open file…, Writing profile, English variant, Pause shortcuts, Settings, About and Quit. Suspend registrations when paused and clean up on exit.

### Tray as implemented

- The menu has Open Nativefy, Analyze clipboard, Open file…, English variant, Pause shortcut, Settings, About and Quit.
- Writing profile waits for NAT-020.
- A click opens the window. A middle click analyzes the clipboard.
- Pause gives the keys back to the desktop until resumed or restarted.
- The title says when text is unsaved.
- The icon shows only while Nativefy is set to keep running.
- Without a tray or with unsaved text, closing minimizes the window. A new launch then replaces it with a new window, since Wayland restores none.
- A tray that vanishes later opens no window. A new launch brings it back.
- GNOME needs an extension for the tray. Ubuntu ships one.
- Nothing starts at login.

### Logout as implemented

| Desktop | What happens with unsaved text | Without an answer |
|---|---|---|
| Plasma, Wayland | KWin asks every window to close. Nativefy shows its prompt. The logout waits. | KWin offers to cancel. Its text says it goes on after 2 minutes. |
| GNOME | The logout dialog lists Nativefy with "There is unsaved text." | The session ends after 60 seconds. |

- `crates/nativefy-platform/src/logout.rs` calls `Inhibit` of `org.gnome.SessionManager`. It never starts that service.
- The call carries a fixed sentence. It names no file.
- The objection ends with a save, a discard or the process.
- GNOME 50 counts down in spite of an objection. No program can stop that.
- A forced logout, `systemctl reboot` or a kill can still end the program without asking.
- Not covered: X11 sessions of Plasma and other desktops.

Integrate Open with Nativefy, Analyze with Nativefy and Quick Import with Nativefy into Nautilus and Windows Explorer for supported files. Analyze opens a review without writing. Escape paths safely, including spaces and Unicode. Use per-user instance forwarding and prompt for dirty work.

## Compatibility evidence

Prioritize editors including VS Code, VSCodium, Cursor, LibreOffice Writer, OnlyOffice and Word, online editors Google Docs, Overleaf and Word Online, and simple editors GNOME Text Editor, Kate and Notepad. Use the relevant OS and browser. Record app version, compositor, shortcut, placement, capture, rich copy, replacement and fallback separately. Publish the tested matrix with limitations. A successful shortcut alone does not establish full integration.

### Tested matrix

2026-12-29, isolated GNOME 50.1 and KWin 6.6.7 sessions, `editors.sh` and `replace.sh`.

| Editor | Mode | Evidence |
|---|---|---|
| GNOME Text Editor 50.1 | Full | Read, replace, undo and changed text, with accents and an emoji |
| Kate 25.12.3 | Full, with accessibility on. Partial otherwise | Same |
| KWrite 25.12.3 | Full, with accessibility on. Partial otherwise | Same |
| Cursor 3.35.11 | Partial | It shows no field. Only the copy way is offered |
| VS Code, LibreOffice, OnlyOffice, Firefox | Not tested | Snap packages. They do not run in the isolated session |
| VSCodium, Word, Google Docs, Overleaf, Word Online, Notepad | Not tested | Not installed, online or on Windows |

Partial and untested editors use the system selection and Copy corrected text. No editor needs more than that to work.
