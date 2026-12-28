# Private headless GNOME only. Needs --unsafe-mode.
gs(){ busctl --user --no-pager call org.gnome.Shell /org/gnome/Shell org.gnome.Shell Eval s "$1"; }
desktop_ready(){
  [ "$XDG_CURRENT_DESKTOP" = KDE ] && return 0
  gs 'Main.overview.hide(); true' >/dev/null; sleep 1
}
