// Run the widget's selection logic against a small notification model.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { runInNewContext } from "node:vm"

const source = readFileSync("packaging/org.orbix.replies/contents/ui/main.qml", "utf8")
const fn = source.match(/function deliver\(job\) \{[\s\S]*?\n    \}/)[0]
const NM = { Notifications: { IdRole: 0, SummaryRole: 1, HasReplyActionRole: 2, ActionNamesRole: 3, HasDefaultActionRole: 4, None: 0 } }
const rows = []
const calls = []
const feed = {
    rowCount: () => rows.length,
    index: i => i,
    data: (i, role) => rows[i][role],
    invokeAction: (...args) => calls.push(args),
    invokeDefaultAction: (...args) => calls.push(args),
    reply: (...args) => calls.push(args)
}
const deliver = runInNewContext(fn + "\ndeliver", { feed, NM })
for (let i = 1; i <= 2050; i++) {
    const job = { number: i, title: "Team " + i, text: "Ready " + i }
    rows.length = calls.length = 0
    for (let j = 0; j < i % 38; j++) rows.push([i + j + 1, job.title, true])
    assert.equal(deliver(job), false)
    rows.push([i, "Different conversation", true])
    assert.equal(deliver(job), false)
    rows.at(-1)[1] = " Team    " + i
    rows.at(-1)[2] = false
    assert.equal(deliver(job), false)
    rows.at(-1)[2] = true
    assert.equal(deliver(job), true)
    assert.deepEqual(calls, [[rows.length - 1, job.text, 0]])
    rows.at(-1).push(["done"], true)
    assert.equal(deliver({...job, action: "unknown"}), false)
    assert.equal(deliver({...job, action: "done"}), true)
    assert.equal(deliver({...job, action: "default"}), true)
    assert.deepEqual(calls.slice(1), [[rows.length - 1, "done", 0], [rows.length - 1, 0]])
}
console.log("2050 Plasma reply target checks passed with a model fixture")
