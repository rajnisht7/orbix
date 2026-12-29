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
