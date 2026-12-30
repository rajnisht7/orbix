(function () {
    if (typeof editorOutput !== "undefined") {
        function reportEditor() {
            const w = workspace.activeWindow;
            let row = [];
            if (w && !w.deleted && w.output && String(w.output.name) === editorOutput) {
                const g = w.output.geometry, c = w.clientGeometry || w.frameGeometry;
                row = [String(w.internalId), Number(w.pid), g.x, g.y, g.width, g.height,
                       c.x, c.y, c.width, c.height];
            }
            callDBus(destination, "/Orbix", "dev.deskpilot.Windows", "Reply", ticket, JSON.stringify(row));
        }
        function track(w) {
            function changed() {
                if (workspace.activeWindow === w) reportEditor();
            }
            w.outputChanged.connect(changed);
            if (w.frameGeometryChanged) w.frameGeometryChanged.connect(changed);
        }
        for (const w of workspace.windowList()) track(w);
        workspace.windowAdded.connect(track);
        workspace.windowActivated.connect(reportEditor);
        workspace.screensChanged.connect(reportEditor);
        reportEditor();
        return;
    }
    if (typeof pointer !== "undefined") {
        function position() {
            const p = workspace.cursorPos;
            let g;
            for (const screen of workspace.screens) {
                if (String(screen.name) === pointer) g = screen.geometry;
            }
            callDBus(destination, "/Orbix", "dev.deskpilot.Windows", "Reply", ticket,
                     JSON.stringify(g ? [p.x, p.y, g.x, g.y, g.width, g.height] : []));
        }
        workspace.cursorPosChanged.connect(position);
        workspace.screensChanged.connect(position);
        position();
        return;
    }
    if (typeof placement !== "undefined") {
        let done = false;
        function place(w) {
            if (done || !w.normalWindow || w.deleted || placement.existing.includes(String(w.internalId))) return;
            if (!placement.pids.includes(Number(w.pid)) &&
                    String(w.resourceClass).toLowerCase() !== placement.label) return;
            for (const screen of workspace.screens) {
                if (String(screen.name) !== placement.output) continue;
                done = true;
                let confirmed = false;
                function verify() {
                    if (confirmed || !w.output || String(w.output.name) !== placement.output) return;
                    confirmed = true;
                    callDBus(destination, "/Orbix", "dev.deskpilot.Windows", "Reply",
                             ticket, JSON.stringify({rows: []}));
                }
                w.outputChanged.connect(verify);
                workspace.sendClientToScreen(w, screen);
                workspace.activeWindow = w;
                verify();
                return;
            }
        }
        workspace.windowAdded.connect(place);
        for (const w of workspace.windowList()) place(w);
        return;
    }
    if (typeof audioOutputs !== "undefined" && audioOutputs) {
        const tracked = new Set();
        function report() {
            const screens = [];
            for (const screen of workspace.screens) screens.push(String(screen.name));
            const windows = [];
            if (watchAudio) {
                for (const w of tracked) {
                    if (w.deleted || w.skipTaskbar || !w.normalWindow || !(w.pid > 0)) continue;
                    windows.push([Number(w.pid), w.output ? String(w.output.name) : "",
                                  String(w.resourceClass || ""), String(w.caption || "").slice(0, 320)]);
                }
            }
            callDBus(destination, "/Orbix", "dev.deskpilot.Windows", "Reply",
                     ticket, JSON.stringify({rows: [screens, windows]}));
        }
        if (watchAudio) {
            function watch(w) {
                tracked.add(w);
                w.outputChanged.connect(report);
                if (w.captionChanged) w.captionChanged.connect(report);
            }
            for (const w of workspace.windowList()) watch(w);
            workspace.windowAdded.connect(w => {
                watch(w);
                report();
            });
            workspace.windowRemoved.connect(w => {
                tracked.delete(w);
                report();
            });
            workspace.screensChanged.connect(report);
        }
        report();
        return;
    }
    const rows = [];
    let switched = false;
    for (const w of workspace.windowList()) {
        if ((!w.normalWindow && !w.dialog) || w.skipTaskbar || w.deleted) continue;
        const id = String(w.internalId);
        if (id === target) {
            if (!w.onAllDesktops && w.desktops.length && w.desktops.indexOf(workspace.currentDesktop) < 0)
                workspace.currentDesktop = w.desktops[0];
            w.minimized = false;
            workspace.activeWindow = w;
            switched = true;
        }
        rows.push([String(w.caption), String(w.resourceClass), id, w === workspace.activeWindow]);
    }
    callDBus(destination, "/Orbix", "dev.deskpilot.Windows", "Reply",
             ticket, JSON.stringify({rows, switched}));
})();
