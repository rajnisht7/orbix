import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

function signal() {
    return {connect(fn) { this.emit = fn; }};
}
const windows = [];
const workspace = {
    screens: [{name: "eDP-1"}, {name: "Virtual-test"}],
    windowList: () => windows,
    windowAdded: signal(), windowRemoved: signal(), screensChanged: signal()
};
let rows;
const context = {workspace, destination: ":1.1", ticket: "ticket", audioOutputs: true,
    watchAudio: true, callDBus(...args) { rows = JSON.parse(args.at(-1)).rows; }};
vm.runInNewContext(readFileSync("linux/kwin.js", "utf8"), context);
assert.deepEqual(rows[0], ["eDP-1", "Virtual-test"]);
for (let i = 0; i < 2052; i++) {
    const w = {pid: i + 100, output: workspace.screens[0], normalWindow: true, outputChanged: signal(),
        captionChanged: signal(), caption: "Music", resourceClass: "brave"};
    windows.push(w);
    workspace.windowAdded.emit(w);
    assert.deepEqual(rows[1], [[w.pid, "eDP-1", "brave", "Music"]]);
    w.output = workspace.screens[1];
    w.outputChanged.emit();
    w.caption = "Episode " + i;
    w.captionChanged.emit();
    assert.deepEqual(rows[1], [[w.pid, "Virtual-test", "brave", w.caption]]);
    const dialog = {...w, normalWindow: false, dialog: true, output: workspace.screens[0]};
    workspace.windowAdded.emit(dialog);
    assert.equal(rows[1].length, 1);
    workspace.windowRemoved.emit(dialog);
    workspace.windowRemoved.emit(w);
    windows.pop();
    assert.deepEqual(rows[1], []);
}
workspace.screens.pop();
workspace.screensChanged.emit();
assert.deepEqual(rows[0], ["eDP-1"]);
console.log("2052 simulated KWin window moves passed");

const source = readFileSync("linux/kwin.js", "utf8");
const monitor = {name: "Virtual-test", geometry: {x: -900, y: 200, width: 900, height: 1600}};
workspace.screens.push(monitor);
workspace.cursorPosChanged = signal();
workspace.cursorPos = {x: 12, y: 45};
let coords;
vm.runInNewContext(source, {workspace, pointer: monitor.name, ticket: "t", destination: "d",
    callDBus(...args) { coords = JSON.parse(args.at(-1)); }});
assert.deepEqual(coords, [12, 45, -900, 200, 900, 1600]);
for (let i = 0; i < 2052; i++) {
    const label = "orbix-phone-" + i;
    const pid = i + 100;
    const old = {internalId: "old", normalWindow: true, pid, resourceClass: label};
    const other = {...old, internalId: "other", pid: 1, resourceClass: "brave"};
    const fresh = {...old, internalId: "new", pid: i % 2 ? 9 : pid,
        resourceClass: i % 2 ? label : "brave", outputChanged: signal()};
    windows.push(old, other);
    if (i % 3 === 0) windows.push(fresh);
    let moves = 0, replies = 0;
    workspace.sendClientToScreen = (w, screen) => {
        assert.equal(w, fresh);
        assert.equal(screen, monitor);
        moves++;
        w.output = screen;
        w.outputChanged.emit();
    };
    vm.runInNewContext(source, {workspace, destination: "d", ticket: "t", callDBus() { replies++; },
        placement: {existing: ["old"], pids: [pid], label, output: monitor.name}});
    workspace.windowAdded.emit(fresh);
    assert.equal(workspace.activeWindow, fresh);
    assert.equal(moves, 1);
    assert.equal(replies, 1);
    windows.length = 0;
    workspace.cursorPos = {x: -900 + i % 900, y: 200 + i % 1600};
    workspace.cursorPosChanged.emit();
    assert.deepEqual(coords, [workspace.cursorPos.x, workspace.cursorPos.y, -900, 200, 900, 1600]);
}
console.log("2052 phone browser placements and cursor reports passed with simulated KWin");

const active = {internalId: "editor", pid: 51, outputChanged: signal(), frameGeometryChanged: signal(),
    clientGeometry: {x: -800, y: 140, width: 500, height: 700}, output: workspace.screens[1]};
active.output.geometry = {x: -900, y: 100, width: 900, height: 1600};
windows.push(active);
workspace.activeWindow = active;
workspace.windowActivated = signal();
let editor;
vm.runInNewContext(readFileSync("linux/kwin.js", "utf8"), {
    workspace, editorOutput: "Virtual-test", ticket: "t", destination: ":1.3",
    callDBus(...args) { editor = JSON.parse(args.at(-1)); }
});
assert.deepEqual(editor, ["editor", 51, -900, 100, 900, 1600, -800, 140, 500, 700]);
active.output = workspace.screens[0];
active.outputChanged.emit();
assert.deepEqual(editor, []);
workspace.activeWindow = null;
workspace.windowActivated.emit();
assert.deepEqual(editor, []);
console.log("Virtual editor window geometry and focus loss passed");
