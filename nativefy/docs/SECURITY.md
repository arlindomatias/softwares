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

Memory-only design limits intentional retention. Explain that OS swap, clipboard history, user backups and provider retention are outside the app's direct control. No claims of regulatory compliance.
