# Privacy, safety and distribution

[Plan](../PLANNING.md) · [Provider policy](AI_INTEGRATION.md)

No accounts, advertisements, telemetry, periodic online checks or required service operated by Nativefy. Ordinary local use must work on a disconnected machine immediately after installation.

| Boundary | Required control | Failure test |
|---|---|---|
| Network | One outbound policy for providers, catalog, package downloads and manual Check for updates. Strict Offline Mode blocks all application network access before DNS, including helpers. Cancel active transfers and queued work on activation. | Record outbound attempts and traffic during startup, analysis, idle, all online actions and restart. Already transmitted data cannot be recalled. |
| Credentials | Store API secrets in Secret Service or Windows Credential Manager. If unavailable, offer session-only use or disable AI. Redact errors. | Locked store, invalid key, changed origin and cross-origin redirects must not leak secrets. |
| External apps | User-invoked events only, denylist, protected-field detection and safe copy fallback. | No clipboard polling, keystroke capture, continuous selection monitoring or unrelated window inspection. |
| Documents | Treat imported data as untrusted. Bound size, decompressed bytes, entry count, nesting, links and parse time. Disable external XML entities, macros, embedded execution and remote references. | Reject traversal, duplicate dangerous paths, oversized archives and malformed XML without modifying originals. |
| Local data | Per-user access, memory-only quick buffers, no automatic draft persistence. Backups and exported reports contain user content and require visible destinations. | Search logs, settings, usage ledger and diagnostic bundles for unique synthetic markers. |
| Distribution | Authenticate release metadata and verify hashes with established libraries. Separate signing authority from hosting. Stage, validate and roll back safely. | Reject unknown signer, corrupt or incompatible packs and interrupted updates. |

Use a bundled verification trust root with documented rotation and recovery. Keep signing credentials outside repositories. Do not rely on a checksum fetched from the same untrusted location alone. Check for updates is manual and displays release details for user-directed installation. No unattended downloads.

Diagnostics are configurable, local, minimal and content-free. Record component codes, versions and aggregate timings. Exclude raw exception bodies, document paths, clipboard values, full memory dumps and authorization data. Generate inspectable failure reports locally. Sharing is manual only. Recheck dependency advisories periodically during maintenance, outside the application.

## Local-only enforcement as implemented (NAT-012)

**Network policy.** `NetworkPolicy` lives in `nativefy-core`. Every online action must ask it before DNS. It names a purpose: AI provider, catalog, download or update. It returns a permit or a refusal. Turning strict mode on refuses new requests. It also cancels every live permit, on any thread. Turning it off revives no permit. Cancellation is cooperative. A transport must check its permit and abort.

**Preference.** Strict Offline Mode is on by default. It stays on when the file is missing or damaged. Turning it on blocks at once, even if saving fails. Turning it off needs a successful save.

**Packs and downloads (NAT-019).** `nativefy-resources` is the only crate with a network client. The window does not use it yet. A download needs a permit and runs once per user action. Strict mode refuses it before DNS. It stops a running one between two reads. A silent server delays that by up to 10 seconds. A request sends the file name and the client name `nativefy`. See [resources](RESOURCES.md).

**Limits.** The policy governs Nativefy's own code. It is not an operating system sandbox. It opens no connection and intercepts none. These stay outside it:

- The file dialog runs in the desktop portal or zenity.
- The theme and portal libraries use the session bus.
- `DBUS_SESSION_BUS_ADDRESS` may name a TCP bus. The libraries would follow it.
- `nativefy-platform` refuses any bus address that is not a unix socket. mundy does not.

**Session bus requests (NAT-016).** The bus admits its own user only. The instance also compares each caller's user ID. Any process of that user may ask to open a path. Treat the path as untrusted. Requests carry no document text. Portal signals count only from the portal's own connection. Errors are fixed codes without paths or bus messages.

**Analyzer process (NAT-016).** The checked text goes to a child of the same program over a private pipe. The child gets no environment, so it has no bus address. It opens no file. The text stays in the memory of these two processes.

**Tray (NAT-016).** The item shows the program name and whether text is unsaved. It never shows a file name or text. Any process of the user may click its menu. Quit still asks about unsaved text.

**Logout.** On GNOME the session manager learns that Nativefy has unsaved text. It gets a fixed sentence and no file name.

**Action menu (NAT-017).** The shortcut alone reads no selection. The user first chooses an entry. If the desktop does not raise the window, keys still go to the other program.

**Reading and writing other programs (NAT-018).** This happens only after the shortcut and a choice. Before the choice Nativefy learns which program and field had the focus, but no text. It then holds the text around the selection in memory, to notice changes. It is dropped with Quick Review. Password fields, password managers and programs that the user excludes are not read. Only the listed editors are written to. The accessibility bus must be a Unix socket.

Limits: the program is known by its file name, which any program can use. A script runs under the name of its interpreter. The check and the write are two steps, so an edit in the milliseconds between them can be missed. The next look then reports it.

**Raising the window on GNOME.** The portal gives a token for one press. It goes to the compositor once and is not stored elsewhere. One unsafe block borrows the Wayland connection of the window for that call.

**Raising the window on Plasma.** Nativefy sends its own title to KWin. The answer may list similar windows. Only an exact title is used. The rest is dropped at once.

**Output.** The panic hook prints a fixed code, file name and line. It prints no panic message, backtrace or folder. A failed start names only the failing part. No logger is linked, so `log` and `tracing` discard messages. Harper has rules that print the checked text. Those rules are not on the [allowlist](HARPER_AUDIT.md#adapter-nat-008). Check this before enabling a rule or upgrading Harper. Setting `WAYLAND_DEBUG` prints protocol messages, including the window title. The title holds the file name.

**Diagnostics.** `Diagnostics` accepts fixed codes, durations and version numbers. No text, path or error body can enter it. It lives in memory and ends with the process. No file is written automatically. The user may save the report to a chosen file. It never replaces the open document. Turning diagnostics off erases the counts.

**Stored text.** The dictionary holds only words the user added. The settings also hold the substitutions the user typed. The settings hold the last path only after opt-in. Ignored words stay in memory.

Memory-only design limits intentional retention. Explain that OS swap, clipboard history, user backups and provider retention are outside the app's direct control. No claims of regulatory compliance.
