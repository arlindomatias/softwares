# Language packs

[Plan](../PLANNING.md) · [Security](SECURITY.md) · Started for NAT-019. The code is in `crates/nativefy-resources`. The window shows it on the Packs page of the settings.

Packs are optional. American and British English come with the program and need none.

## What is published

One GitHub release holds these files. Its tag is `nativefy-packs`.

| File | Content |
|---|---|
| `catalog.toml` | The newest app version and one entry for each pack |
| `catalog.toml.minisig` | Its [Minisign](https://jedisct1.github.io/minisign/) signature |
| One file for each pack | The words |

- An entry names the source, license, attribution, size, SHA-256 and lowest app version.
- The signature covers the catalog. The catalog covers the packs.
- Each catalog has a higher `serial`. An older one is refused.
- A pack is UTF-8 text with one word per line, sorted by bytes. Nothing is unpacked or executed.
- Limits: 1 MiB for the catalog, 32 MiB and one million words for a pack.
- Other sources must be `https` addresses. The same keys apply.

The first pack is [Biomedical Core](BIOMEDICAL_PACK.md). `NOTICE.txt` holds its license terms and goes in the same release. `packs/catalog.py` writes the catalog.

## Installing

1. Check the signature before reading the catalog.
2. Check the size, the digest and the app version.
3. Read all words once.
4. Write the new file next to the old one.
5. Replace `state.toml` in one step. From then on the new version is used.

- A failure in any step keeps the version in use.
- The version before is kept. Going back checks it first and can be undone.
- An update keeps a disabled pack disabled.
- Each load checks the size and digest again.
- A damaged or newer `state.toml` is never rewritten. No pack is used then.
- The files are in `packs` in the Nativefy data folder.

## The Packs page

- Each row has one button. F2 selects a row and Ctrl+Shift+K presses its button.
- Check for updates reads the catalog. It also names a newer Nativefy and copies its address. It installs no program.
- Nothing is downloaded without a press. Strict Offline Mode refuses the press.
- One download runs at a time, on its own thread.
- The catalog is kept in memory only.
- A damaged pack is left out and named at the start. The other checks go on.

The words go to the analyzer with the settings. They count like personal terms, for spelling only. The window keeps a copy in memory. A pack is searched as sorted text, without an index.

- Limit: the words must be in Unicode NFC. The pack is not checked for that yet.
- Limit: the source address is fixed in the program. `Source::new` takes others.

## Keys

- The program carries the public keys, in `editor/packs.rs`. The first has the ID `9D988F4524CDA318`.
- The secret key stays with the maintainer, outside every repository and service.
- To change it, release an app with both keys. Sign with the new one. Later drop the old one.
- If the secret key leaks, release an app without it. Older apps still trust it.
