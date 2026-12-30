# Language packs

[Plan](../PLANNING.md) · [Security](SECURITY.md) · Started for NAT-019. The code is in `crates/nativefy-resources`. The window does not use it yet.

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

## Keys

- The program carries the public keys. No key is chosen yet.
- The secret key stays with the maintainer, outside every repository and service.
- To change it, release an app with both keys. Sign with the new one. Later drop the old one.
- If the secret key leaks, release an app without it. Older apps still trust it.
