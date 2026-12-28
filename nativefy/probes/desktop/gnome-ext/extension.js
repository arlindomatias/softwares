// Throwaway probe. Exposes PRIMARY and pointer placement on the private session bus.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const IFACE = `<node><interface name="io.nativefy.Probe">
<method name="ReadPrimary"><arg type="s" direction="out"/></method>
<method name="PlaceAtPointer"><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
</interface></node>`;

export default class Probe extends Extension {
    enable() {
        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
        this._dbus.export(Gio.DBus.session, '/io/nativefy/Probe');
    }

    disable() {
        this._dbus.unexport();
        this._dbus = null;
    }

    ReadPrimaryAsync(_params, invocation) {
        St.Clipboard.get_default().get_text(St.ClipboardType.PRIMARY, (_c, text) =>
            invocation.return_value(new GLib.Variant('(s)', [text ?? ''])));
    }

    PlaceAtPointer(title) {
        const window = global.get_window_actors().map(a => a.meta_window).find(w => w.title === title);
        if (!window)
            return false;
        const [x, y] = global.get_pointer();
        window.move_frame(true, x, y);
        return true;
    }
}
