// Richard buddy helper for KDE Plasma (KWin 5 and 6).
//
// On Wayland, apps can't see other windows or where the mouse is. Richard loads this script
// into KWin while it runs (nothing is installed). It reports monitors, visible window positions
// and the mouse position to Richard over the local session D-Bus, and carries out "switch to"
// / "close" when you ask Richard to. KWin scripts can't be called, so it calls Richard instead:
// Poll(state) -> Richard answers with any commands -> the script polls again. Richard sets the
// pace by how quickly it answers (fast only while the buddy is on screen).
// It never reads window contents, keystrokes or anything else, and sends nothing anywhere.
var NAME = "io.github.kappinchromie.RichardBuddy";
var PATH = "/io/github/kappinchromie/RichardBuddy";
var K6 = typeof workspace.windowList === "function";

function allWindows() {
    if (workspace.stackingOrder) return workspace.stackingOrder;      // bottom-to-top
    return K6 ? workspace.windowList() : workspace.clientList();
}

function idOf(w) {
    return K6 ? String(w.internalId) : String(w.windowId);
}

function onCurrentDesktop(w) {
    if (w.onAllDesktops) return true;
    if (K6) {
        var ds = w.desktops || [];
        for (var i = 0; i < ds.length; i++) if (ds[i] === workspace.currentDesktop) return true;
        return ds.length === 0;
    }
    return w.desktop === workspace.currentDesktop || w.desktop === -1;
}

function rectOf(w) {
    var g = w.frameGeometry || w.geometry;
    return {l: g.x, t: g.y, r: g.x + g.width, b: g.y + g.height};
}

function monitors() {
    var out = [];
    if (K6) {
        var screens = workspace.screens;
        for (var i = 0; i < screens.length; i++) {
            var s = screens[i], g = s.geometry;
            var a = workspace.clientArea(KWin.MaximizeArea, s, workspace.currentDesktop);
            out.push({l: g.x, t: g.y, r: g.x + g.width, b: g.y + g.height, work_b: a.y + a.height,
                      scale: s.devicePixelRatio || 1, name: s.name || ""});
        }
    } else {
        for (var j = 0; j < workspace.numScreens; j++) {
            var sg = workspace.clientArea(KWin.ScreenArea, j, workspace.currentDesktop);
            var wa = workspace.clientArea(KWin.MaximizeArea, j, workspace.currentDesktop);
            out.push({l: sg.x, t: sg.y, r: sg.x + sg.width, b: sg.y + sg.height, work_b: wa.y + wa.height,
                      scale: 1, name: ""});
        }
    }
    return out;
}

function state() {
    var wins = allWindows(), out = [];
    for (var i = wins.length - 1; i >= 0; i--) {                       // topmost first
        var w = wins[i];
        if (!w || w.skipTaskbar || !(w.normalWindow || w.dialog)) continue;
        // minimized / other-desktop windows are listed as hidden (for "switch to ...")
        var hidden = !!(w.minimized || w.hidden || !onCurrentDesktop(w));
        var r = rectOf(w);
        out.push({id: idOf(w), l: r.l, t: r.t, r: r.r, b: r.b, hidden: hidden, pid: w.pid || 0,
                  title: w.caption || "", app: String(w.resourceClass || "")});
    }
    var c = workspace.cursorPos;
    return {monitors: monitors(), windows: out, cursor: [c.x, c.y]};
}

function find(id) {
    var wins = allWindows();
    for (var i = 0; i < wins.length; i++) if (idOf(wins[i]) === String(id)) return wins[i];
    return null;
}

function run(cmds) {
    for (var i = 0; i < cmds.length; i++) {
        var w = find(cmds[i].activate || cmds[i].close);
        if (!w) continue;
        if (cmds[i].activate) {
            if (K6) workspace.activeWindow = w; else workspace.activeClient = w;
        } else {
            w.closeWindow();
        }
    }
}

function poll() {
    callDBus(NAME, PATH, NAME, "Poll", JSON.stringify(state()), function (reply) {
        try { run(JSON.parse(reply || "[]")); } catch (e) {}
        poll();
    });
}

poll();
