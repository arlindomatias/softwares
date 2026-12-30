# Desktop capabilities

[Plan](../PLANNING.md) · [Desktop integration](PLATFORM_INTEGRATION.md) · NAT-004 probe, 2026-12-28.

This is a feasibility probe. It ships no feature. Every active test ran in a private headless compositor. **No row is proof for a real login session.**

## Tested versions

| Component | GNOME | Plasma |
|---|---|---|
| OS | Ubuntu 26.04.1 LTS x86_64, kernel 7.0.0-48 | Same |
| Shell and compositor | GNOME Shell 50.1, Mutter 50.1 | KWin 6.6.7, plasmashell 6.6.7, kglobalacceld 6.6.5 |
| xdg-desktop-portal | 1.21.1 | 1.21.1 |
| Backend | xdg-desktop-portal-gnome 50.0, gtk 1.15.3, gnome-control-center 50.3 | xdg-desktop-portal-kde 6.6.7, gtk 1.15.3 |
| GlobalShortcuts version seen | 1 | 2 |
| Tray extension | ubuntu-appindicators from gnome-shell-ubuntu-extensions 50.26.04.8ubuntu | None needed |
| Toolkits used by fixtures | GTK 4.22.4, GTK 3.24.52, Qt 6.10.2 | Same |
| Other | XWayland 24.1.10, AT-SPI 2.60.4 | Same |

## Evidence labels

- **Isolated**: observed in a private session on this machine.
- **Live**: read-only query of the user's running Plasma Wayland session.
- **Source**: read from official documentation.
- **Not tested**: no evidence.

Ratings follow [PLATFORM_INTEGRATION](PLATFORM_INTEGRATION.md). Full, Partial and Basic are defined there for selection work. Here they also mean: works as planned, works with limits, or only the fallback works.

## Matrix

| Capability | GNOME Wayland | Plasma Wayland | Usable fallback |
|---|---|---|---|
| Global shortcut | Partial. Isolated. | Partial. Isolated, version also Live. | Desktop-configured command, tray or window |
| Menu at pointer | Basic natively. Full with an extension. Isolated. | Partial. KWin script or window rule. Isolated. | Ordinary keyboard-accessible window |
| Tray | Partial. Ubuntu extension on. Basic without it. Isolated. | Full for registration. Isolated and Live watcher. | Reachable minimized window |
| PRIMARY and clipboard read | Partial. Needs keyboard focus on Wayland. Isolated. | Partial. Data-control needs no focus. Isolated. | Copy, then Analyze clipboard, or paste |
| Clipboard write | Partial. Needs focus on Wayland. Isolated. | Partial or better. Data-control needs no focus. Isolated. | Copy from the focused Nativefy window |
| Selected range through AT-SPI | Partial. Synthetic GTK and Qt fields. Isolated. | Partial. Same. Isolated. | Selection read plus Copy |

No capability was rated Full for replacing text in another app by this probe. Real editors came later, in [the matrix of NAT-018](PLATFORM_INTEGRATION.md#tested-matrix).

## Global shortcut

All observations are isolated.

| Case | GNOME | Plasma |
|---|---|---|
| No app ID | `CreateSession` fails with `NotAllowed` | Same |
| `Registry.Register` without a matching `.desktop` file | Fails, app info not found | Same |
| Consent | Dialog from gnome-control-center | Dialog from the KDE backend |
| Accept, then press keys | `Activated` arrives | `Activated` arrives |
| Same app binds again | No dialog, trigger returned | Same |
| Denial (Cancel) | Response 2, no shortcut kept, asks again next time | Response 1. Later binds succeed with an empty trigger and no dialog |
| `Request.Close` by the app | Dialog stays open | Dialog closes. Shortcut is kept with an empty trigger |
| Two apps request Ctrl+Alt+A | Both told it is bound. Only the first receives it | Same |
| First app closes its session | Second app still receives nothing | Same |
| Backend process dies | No `Closed` signal. Keys stop arriving | Same |
| Portal frontend dies | Old session returns `Invalid session` | Same |

Consequences for NAT-016 to NAT-018:

- A successful bind does not prove the shortcut works. Show a test step.
- Treat an empty `trigger_description` as not bound.
- The two desktops format `trigger_description` differently. Display it as text only.
- Watch bus name owners. Do not rely on `Closed`.
- Install a `.desktop` file whose name equals the app ID.

Live: `isGlobalShortcutAvailable` reported Ctrl+Alt+A as free in the user's Plasma session.

`ConfigureShortcuts` needs version 2. It was not called. Rebinding, keyboard layout changes, screen lock and suspend were not tested. The desktop-configured command fallback was not tested.

Source: [GlobalShortcuts portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.GlobalShortcuts.html).

### Nativefy implementation

Observed on 2026-12-29 in the isolated harness. The client was the `desktop` example of `nativefy-platform`. Versions match the table above.

| Case | GNOME | Plasma |
|---|---|---|
| App ID `nativefy`, without a dot | Accepted and bound | Accepted and bound |
| No desktop file, or missing `Exec` program | `not-registered` | `not-registered` |
| Accept, then press keys | Activated, with a token | Activated, without a token |
| Deny | Denied | Denied, then NotBound |
| Second launch, with and without file | Forwarded | Forwarded |
| App restarts and binds again | Bound, keys work | Bound, keys work |
| Backend dies | `backend-lost`, rebinding works | `backend-lost`, rebinding works |
| Portal frontend dies | `portal-lost` | `portal-lost` |
| Bind again after frontend death | Bound, **keys stay silent** | Bound, keys work |

- GNOME sometimes asked for consent again after an app restart. Other runs did not. The cause is unknown.
- GNOME likely keeps the dead session's key grab. That is not confirmed.
- No activation token arrived on Plasma. A real session may refuse to raise the window.
- The dot is needed for the bus name only.

## Menu position

All observations are isolated. Fixtures asked for position 500,300 with the pointer near 640,420.

| Method | GNOME | Plasma |
|---|---|---|
| Native Wayland window | Compositor chose the place | Compositor chose the place |
| XWayland window moves itself | Honored | Honored |
| XWayland reads the pointer | Stale over Wayland areas | Stale over Wayland areas |
| Compositor side code | Shell code moved the window to the pointer | KWin script moved the window to the pointer |
| KWin rule, placement under mouse | Not applicable | New window opened under the pointer |
| `zwlr_layer_shell_v1` | Not offered | Offered, also Live. Positioning not tested |

- XWayland can place a window but cannot find the pointer. It does not solve this.
- The KWin rule and a KWin script both change user configuration. Ask before doing either.
- Layer-shell alone does not reveal the global pointer. Its use from Iced was not examined.

## Tray

All observations are isolated, with a synthetic StatusNotifierItem.

| Case | Result |
|---|---|
| GNOME, Ubuntu mode | Item registered. It appears in the shell panel list |
| GNOME, extension disabled | Watcher name vanishes. Item leaves the panel |
| GNOME, extension enabled again | Watcher returns. Item registers again when it listens for the name |
| GNOME, plain `user` mode | No watcher. Registration fails |
| KWin without a tray host | No watcher. Registration fails |
| Plasma with kded6 module and plasmashell | Host registered. Item registered |

Two early runs misbehaved. One lost the watcher after re-enable. One kept it after disable. Three later runs matched the table.

The item must watch `org.kde.StatusNotifierWatcher` and register again. The watcher name can appear before its object exists, so retry. Icon drawing, menus and clicks were not tested. No check used a real login session with GNOME.

Source: [StatusNotifierItem](https://www.freedesktop.org/wiki/Specifications/StatusNotifierItem/).

## PRIMARY and clipboard

All text was synthetic. All observations are isolated.

| Reader or writer, not focused unless said | GNOME | Plasma |
|---|---|---|
| Wayland client without a window, read | Nothing | Nothing through GTK |
| `ext_data_control_v1`, read and write | Not offered | Works. Also offered Live |
| New Nativefy-like window that gets focus, read | Works | Works |
| Wayland client, write | Silently ignored | Silently ignored through GTK |
| XWayland client, read | **Works** | Nothing |
| XWayland client, write | Reaches Wayland clients | Reaches Wayland clients |

- The new window got focus without an activation token. A real session may refuse this through focus stealing prevention.
- PRIMARY carries no source app and no control identity. It may be stale. It cannot support excluded apps or protected field detection.
- On GNOME, XWayland clients could read without focus. Do not build on this until a real session confirms it.
- The Clipboard portal only extends Remote Desktop and Input Capture sessions ([documentation](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Clipboard.html)). That grants far more than needed. Not tested.
- Restoring a previous clipboard and protecting a newer copy were not tested.

## Selected range through accessibility

All observations are isolated. Fixtures set the selection themselves, or through AT-SPI for Qt. Results matched on both desktops.

| Field | Read range | Targeted replace |
|---|---|---|
| GTK4 text view and entry | Yes | Yes |
| GTK3 text view and entry | Yes | Yes |
| GTK4 read-only view | Yes | Refused |
| GTK3 read-only view | Yes | **Reports success, changes nothing** |
| Qt input dialog | Yes | Yes |
| Qt read-only viewer | Text readable, not editable state | Not attempted |
| GTK3 hidden entry | Masked, role `password text` | Not attempted |
| GTK4 entry with `visibility` off | Masked, role `text` only | Not attempted |
| Qt password dialog | Empty, role `password text` | Not attempted |
| GTK4 app with accessibility disabled | Not visible | Impossible |
| Qt app started with accessibility off | Not visible | Impossible |

- One GNOME GTK4 run exposed no text objects. Four other runs worked. Retry, then fall back.
- Writes succeeded while another window had focus. The replacement transaction must check focus itself.
- Read the text again after writing. Never trust the return value.
- Role alone misses some protected fields. Treat masked content as protected too.
- Fixtures forced accessibility on. Qt may expose nothing until it is enabled. `IsEnabled` was true Live.
- gnome-shell can say that its own window is active all the time.
- Headless GNOME has a keyboard focus only while a client sends keys. Scripts must keep one connected.
- Identity available: bus name, object path and process ID. Stability across time was not tested.

LibreOffice, OnlyOffice, browsers, Electron editors, Kate, Flatpak and Snap apps were not tested.

## X11 and XWayland

- GNOME removed its X11 session ([maintainer FAQ](https://blogs.gnome.org/alatiera/2025/06/23/x11-session-removal-faq/)). This install lists no X11 session at all.
- A Plasma X11 session is not installed here. Native X11 shortcuts, placement and selection are **not tested**.
- An XWayland `XGrabKey` for Ctrl+Alt+A fired under a focused Wayland window on KWin. On Mutter it fired only when an XWayland window had focus. It is no fallback for GNOME. The KWin result used default settings.
- The Nativefy window is built with both `wayland` and `x11`. This probe did not run the Nativefy binary.

## Would a GNOME extension help

**Yes, for one thing: placing the menu at the pointer.** It is not needed for the basic path.

| Capability | Gain from an extension |
|---|---|
| Menu position | Real gain. Nothing else worked natively |
| PRIMARY read | Small gain. A focused window can already read |
| Global shortcut | None. The portal works |
| Tray | None on Ubuntu. AppIndicator is already shipped |
| Replacement | None. The accessibility bus works without one |

A throwaway extension was tested in isolation:

| State | Result |
|---|---|
| Enabled, Shell 50 | Moved a window to the pointer. Read synthetic PRIMARY while another window had focus |
| Disabled | Its D-Bus object is gone |
| `shell-version` 49 | State `OUT OF DATE`. No D-Bus object. No error to the caller |

Cost:

- A second codebase in JavaScript, against internal shell APIs.
- A release check for every GNOME major version.
- Separate distribution and an explicit user opt-in.
- Any session process can call its D-Bus methods. Export placement only. Never export selection reads.

Recommendation: do not build it for the MVP. Show a centered window. Revisit after user feedback on placement.

## Fallback order

1. Shortcut: portal, then a desktop-configured command, then tray or window.
2. Menu: compositor default position. It must work by keyboard.
3. Tray: if no watcher, keep a minimized window.
4. Read: AT-SPI when it exposes the focused field. Then data-control on Plasma or a focused-window PRIMARY read on GNOME. Then Copy and Analyze clipboard. Then paste.
5. Write: AT-SPI with verification. Otherwise Copy corrected text.

## T08 coverage

| T08 condition | Probe result |
|---|---|
| Portal denial | Observed on both |
| Shortcut collision | Silent on both |
| Absent tray | Registration error on both |
| Locked controls | Read-only and password fields above |
| Changed focus | Writes still succeed. Caller must check |
| Clipboard | Unfocused access recorded. Newer copy protection not tested |

## Manual steps on real sessions

Use synthetic text only. Do these on a GNOME login and on a Plasma login. Record the result here.

1. Shortcut: bind Ctrl+Alt+A with a probe or the NAT-018 build. Press it from GNOME Text Editor or Kate. Deny once, then accept.
2. Bind the same keys in a second app. Note which one fires.
3. Lock the screen, suspend and resume. Press the keys again.
4. Create a desktop custom shortcut that runs a harmless command. Press it.
5. Trigger the menu while typing elsewhere. Check that it takes focus and reads PRIMARY.
6. Note where the window opens. On Plasma, add the window rule and repeat.
7. Check the tray icon and its menu. On GNOME, disable AppIndicator and repeat.
8. Select text in Text Editor, Kate, LibreOffice Writer, Firefox and VS Code. Check with Accerciser whether the range is readable and editable.
9. Repeat step 8 with accessibility at its default setting after a fresh login.
10. On GNOME, check whether an XWayland app reads PRIMARY without focus.

## Reproduce

The probe lives in `probes/desktop`. It is not part of the Cargo workspace. It needs the system Python with GObject bindings.

```sh
base=$(mktemp -d)
probes/desktop/iso.sh "$base" gnome probes/desktop/scenarios/selection.sh
```

Use `gnome` or `kde`. Extra variables:

| Scenario | Variables |
|---|---|
| `shortcuts-life.sh` | `PROBE_ARG=close` or `PROBE_ARG=lost` |
| `extension.sh` | `PROBE_PRE=ext_install.sh`, plus `PROBE_SHELL_VERSION=49` for mismatch |
| `tray.sh` | `PROBE_MODE=user` for plain GNOME |

`iso.sh` starts from an empty environment with private bus, runtime and home directories. The scripts refuse a live bus or display. Keep these guards. Scripts inject input only into the private compositor. Consent dialogs are answered through the private accessibility bus.
