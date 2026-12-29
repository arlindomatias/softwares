# PROBE_PRE for typing.sh. Sets the keyboard to PROBE_VARIANT before the compositor starts.
# br is the Brazilian layout with dead keys. table is an ibus input method.
v=$(cat "$HOME/../../variant")
case $v in br) s="('xkb', 'br')" ;; *) s="('ibus', 'table:cangjie5')" ;; esac
mkdir -p "$XDG_CONFIG_HOME/glib-2.0/settings"
printf '[org/gnome/desktop/input-sources]\nsources=[%s]\n' "$s" > "$XDG_CONFIG_HOME/glib-2.0/settings/keyfile"
[ "$v" = br ] && printf '[Layout]\nLayoutList=br\nUse=true\n' > "$XDG_CONFIG_HOME/kxkbrc"
[ "$v" = br ] || printf '[Wayland]\nInputMethod=/usr/share/applications/org.freedesktop.IBus.Panel.Wayland.Gtk3.desktop\n' > "$XDG_CONFIG_HOME/kwinrc"
