import QtQuick
import QtQuick.Controls as Controls
import org.kde.plasma.plasmoid
import org.kde.notificationmanager as NM
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: root
    property string service: ""
    property string ack: ""
    property bool accepted: false
    property bool busy: false
    property string label: "Connect Orbix Replies"

    fullRepresentation: Controls.Button {
        implicitWidth: 260
        implicitHeight: 48
        text: root.label
        enabled: !root.busy
        onClicked: {
            if (root.service) {
                root.reset()
                return
            }
            root.busy = true
            DBus.SessionBus.asyncCall({
                service: "org.freedesktop.DBus", path: "/org/freedesktop/DBus",
                iface: "org.freedesktop.DBus", member: "GetNameOwner",
                signature: "s", arguments: ["org.orbix.NotificationBridge"]
            }, result => {
                root.service = result.value
                root.label = "Disconnect Orbix Replies"
                root.busy = false
            }, error => root.reset())
        }
    }

    function reset() {
        service = ""
        ack = ""
        accepted = false
        busy = false
        label = "Connect Orbix Replies"
    }

    NM.Notifications {
        id: feed
        showNotifications: true
        showJobs: false
        showExpired: false
        showDismissed: false
        groupMode: NM.Notifications.GroupDisabled
    }

    function deliver(job) {
        for (let row = 0; row < feed.rowCount(); ++row) {
            const index = feed.index(row, 0)
            if (feed.data(index, NM.Notifications.IdRole) !== job.number)
                continue
            const title = String(feed.data(index, NM.Notifications.SummaryRole))
            if (title.trim().replace(/\s+/g, " ").slice(0, 120) !== job.title)
                return false
            if (job.action === "default") {
                if (!feed.data(index, NM.Notifications.HasDefaultActionRole))
                    return false
                feed.invokeDefaultAction(index, NM.Notifications.None)
            } else if (job.action) {
                const names = feed.data(index, NM.Notifications.ActionNamesRole)
                if (!names || names.indexOf(job.action) < 0)
                    return false
                feed.invokeAction(index, job.action, NM.Notifications.None)
            } else {
                if (!feed.data(index, NM.Notifications.HasReplyActionRole))
                    return false
                feed.reply(index, job.text, NM.Notifications.None)
            }
            return true
        }
        return false
    }

    Timer {
        running: root.service.length > 0
        repeat: true
        interval: 1000
        onTriggered: {
            if (root.busy) return
            root.busy = true
            DBus.SessionBus.asyncCall({
                service: root.service, path: "/Bridge",
                iface: "org.orbix.NotificationBridge", member: "PollActions",
                signature: "sb", arguments: [root.ack, root.accepted]
            }, result => {
                try {
                    root.ack = ""
                    root.accepted = false
                    if (result.value) {
                        const job = JSON.parse(result.value)
                        root.ack = job.id
                        root.accepted = root.deliver(job)
                    }
                } finally {
                    root.busy = false
                }
            }, error => root.reset())
        }
    }
}
