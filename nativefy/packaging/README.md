# Packaging

`nativefy.desktop` names the application to the desktop. The file name must equal the app ID, `nativefy`. The shortcut portal refuses an app without it.

The `.deb` is not built yet. It will install the binary as `nativefy`.

## User-local install for testing

Run from the project root. Use a build folder path without quotes or `%`.

```sh
cargo build -p nativefy-gui --release --locked
mkdir -p ~/.local/share/applications
sed "s|^Exec=nativefy|Exec=\"$PWD/target/release/nativefy\"|" packaging/nativefy.desktop \
  > ~/.local/share/applications/nativefy.desktop
```

The `Exec` program must exist. Otherwise the portal ignores the whole file. Restart Nativefy, then turn on the global shortcut in settings.

Remove the test entry with this command. The desktop may still remember the shortcut grant.

```sh
rm ~/.local/share/applications/nativefy.desktop
```
