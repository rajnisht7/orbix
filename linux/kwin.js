(function () {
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
