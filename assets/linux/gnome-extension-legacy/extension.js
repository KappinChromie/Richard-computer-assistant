// Richard buddy helper for GNOME Shell 40-44 (e.g. Ubuntu 22.04). Same as the 45+ version,
// written in the older extension format. See ../gnome-extension/extension.js for details.
/* exported init */
const {Gio, Meta} = imports.gi;

const NAME = 'io.github.kappinchromie.RichardBuddy';
const PATH = '/io/github/kappinchromie/RichardBuddy';
const IFACE = `<node><interface name="${NAME}">
  <method name="GetPointer"><arg type="i" direction="out"/><arg type="i" direction="out"/><arg type="u" direction="out"/></method>
  <method name="GetState"><arg type="s" direction="out"/></method>
  <method name="Activate"><arg type="t" direction="in"/></method>
  <method name="Close"><arg type="t" direction="in"/></method>
</interface></node>`;

const KEEP = [Meta.WindowType.NORMAL, Meta.WindowType.DIALOG, Meta.WindowType.MODAL_DIALOG];

class Service {
    GetPointer() {
        const [x, y, mods] = global.get_pointer();
        return [x, y, mods];
    }

    GetState() {
        const display = global.display;
        const ws = global.workspace_manager.get_active_workspace();
        const monitors = [];
        for (let i = 0; i < display.get_n_monitors(); i++) {
            const g = display.get_monitor_geometry(i);
            const work = ws.get_work_area_for_monitor(i);
            monitors.push({l: g.x, t: g.y, r: g.x + g.width, b: g.y + g.height,
                work_b: work.y + work.height, scale: display.get_monitor_scale(i), name: ''});
        }
        const windows = [];
        const actors = global.get_window_actors();
        for (let i = actors.length - 1; i >= 0; i--) {
            const w = actors[i].get_meta_window();
            if (!w || w.is_skip_taskbar() || !KEEP.includes(w.get_window_type()))
                continue;
            // minimized / other-workspace windows are listed as hidden (for "switch to ...")
            const hidden = w.minimized || !w.located_on_workspace(ws) || !w.showing_on_its_workspace();
            const r = w.get_frame_rect();
            windows.push({id: w.get_id(), l: r.x, t: r.y, r: r.x + r.width, b: r.y + r.height, hidden,
                pid: w.get_pid(), title: w.get_title() || '', app: w.get_wm_class() || ''});
        }
        return JSON.stringify({monitors, windows});
    }

    _find(id) {
        return global.get_window_actors().map(a => a.get_meta_window()).find(w => w && w.get_id() === Number(id));
    }

    Activate(id) {
        const w = this._find(id);
        if (w)
            w.activate(global.get_current_time());
    }

    Close(id) {
        const w = this._find(id);
        if (w)
            w.delete(global.get_current_time());
    }
}

class Extension {
    enable() {
        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, new Service());
        this._dbus.export(Gio.DBus.session, PATH);
        this._owner = Gio.bus_own_name_on_connection(Gio.DBus.session, NAME, Gio.BusNameOwnerFlags.NONE, null, null);
    }

    disable() {
        if (this._owner)
            Gio.bus_unown_name(this._owner);
        if (this._dbus)
            this._dbus.unexport();
        this._dbus = null;
        this._owner = 0;
    }
}

function init() {
    return new Extension();
}
