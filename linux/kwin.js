(function () {
    if (typeof audioOutputs !== "undefined" && audioOutputs) {
        function report() {
            const screens = [];
            for (const screen of workspace.screens) screens.push(String(screen.name));
            const windows = [];
            if (watchAudio) {
                for (const w of workspace.windowList()) {
                    if (w.deleted || (!w.normalWindow && !w.dialog) || !(w.pid > 0)) continue;
                    windows.push([Number(w.pid), w.output ? String(w.output.name) : ""]);
                }
            }
            callDBus(destination, "/Orbix", "dev.deskpilot.Windows", "Reply",
                     ticket, JSON.stringify({rows: [screens, windows]}));
        }
        if (watchAudio) {
            for (const w of workspace.windowList()) w.outputChanged.connect(report);
            workspace.windowAdded.connect(w => {
                w.outputChanged.connect(report);
                report();
            });
            workspace.windowRemoved.connect(report);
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
