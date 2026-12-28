: "${PROBE_DIR:?run through iso.sh}"
wayland-info 2>&1 | grep -oE "interface: '[^']+', +version: +[0-9]+" | grep -E 'layer_shell|primary_selection|data_control|activation|data_device|virtual_keyboard|fake_input|input_method|foreign'
bb(){ busctl --user --no-pager "$@"; }
bb get-property org.freedesktop.portal.Desktop /org/freedesktop/portal/desktop org.freedesktop.portal.GlobalShortcuts version
sleep 1
bb list | grep -E 'portal|StatusNotifier|kglobal|a11y' | awk '{print $1,$3}'
bb get-property org.kde.StatusNotifierWatcher /StatusNotifierWatcher org.kde.StatusNotifierWatcher IsStatusNotifierHostRegistered
