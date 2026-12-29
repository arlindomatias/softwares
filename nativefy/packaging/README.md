# Packaging

`nativefy.desktop` names the application to the desktop. The file name must equal the app ID, `nativefy`. The shortcut portal refuses an app without it.

## Ubuntu package

`scripts/build-deb.sh` writes `target/package/deb/nativefy_VERSION_amd64.deb`.

- `licenses.py` collects the license texts of the linked crates. It stops if one is missing.
- `notices/dictionary.txt` holds the notices of the word list.
- `demo.md` is the offline demo.
- The program holds no path of the building computer. The script checks it.
- A user-local desktop file hides the installed one. Remove it after installing the package.

## Logo

`nativefy.svg` in the project root is the source. The window uses a 64 pixel RGBA copy, `crates/nativefy-gui/assets/logo-64.rgba`. Render it again after a logo change.

## User-local install for testing

Run from the project root. Use a build folder path without quotes or `%`.

```sh
cargo build -p nativefy-gui --release --locked
mkdir -p ~/.local/share/applications
sed "s|^Exec=nativefy|Exec=\"$PWD/target/release/nativefy\"|" packaging/nativefy.desktop \
  > ~/.local/share/applications/nativefy.desktop
install -Dm644 nativefy.svg ~/.local/share/icons/hicolor/scalable/apps/nativefy.svg
```

The `Exec` program must exist. Otherwise the portal ignores the whole file. Restart Nativefy, then turn on the global shortcut in settings.

Remove the test entry with this command. The desktop may still remember the shortcut grant.

```sh
rm ~/.local/share/applications/nativefy.desktop
rm ~/.local/share/icons/hicolor/scalable/apps/nativefy.svg
```
