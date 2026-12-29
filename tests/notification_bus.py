"""Emulate the Plasma watcher calls on a disposable bus."""
import asyncio
import json

from dbus_next import Message, MessageType
from dbus_next.aio import MessageBus
from notifications import Bridge, Session, SERVICE, BRIDGE
from automation_matrix import Writer


async def check():
    service = await MessageBus().connect()
    await service.request_name(SERVICE)
    bridge = Bridge()
    writer = Writer()
    channel = bridge.sessions["phone"] = Session(writer)
    registered = asyncio.Event()

    def register(message):
        if message.member == "RegisterWatcher" and message.interface == "org.kde.NotificationManager":
            registered.set()
            return Message.new_method_return(message)

    service.add_message_handler(register)
    bridge.enable("phone", True)
    try:
        async with asyncio.timeout(6):
            await registered.wait()
            while bridge.source != "Plasma connected":
                await asyncio.sleep(.01)
            async def invoke(member, signature, body):
                watcher = member != "PollActions"
                result = await service.call(Message(destination=BRIDGE, member=member, signature=signature,
                    path="/NotificationWatcher" if watcher else "/Bridge", body=body,
                    interface="org.kde.NotificationWatcher" if watcher else BRIDGE))
                assert result.message_type == MessageType.METHOD_RETURN, result.body
                return result.body
            assert await invoke("PollActions", "sb", ["", False]) == [""]
            args = [7, "Messenger", 0, "", "Team", "Ready?", ["inline-reply", "Reply"], {}, -1]
            await invoke("Notify", "ususssasa{sv}i", args)
            assert writer.data[-1]["reply"]
            key = writer.data[-1]["id"]
            bridge.answer(channel, key, "Ready")
            job, = await invoke("PollActions", "sb", ["", False])
            assert json.loads(job)["text"] == "Ready"
            assert await invoke("PollActions", "sb", [key, True]) == [""]
            assert writer.data[-1] == dict(op="result", ok=True)
            await invoke("Notify", "ususssasa{sv}i", args)
            await invoke("CloseNotification", "u", [7])
            assert not channel.desktop
            args[6] = ["done", "Mark done"]
            await invoke("Notify", "ususssasa{sv}i", args)
            notice = writer.data[-1]
            assert notice["actions"] == {"done": "Mark done"} and not notice["reply"]
            bridge.answer(channel, notice["id"], action="done")
            job, = await invoke("PollActions", "sb", ["", False])
            assert json.loads(job)["action"] == "done"
            await invoke("PollActions", "sb", [notice["id"], True])
            assert writer.data[-1] == dict(op="result", ok=True)
            print("D-Bus registration, notification, reply, action and removal passed")
    finally:
        worker = bridge.worker
        bridge.close()
        await asyncio.gather(worker, return_exceptions=True)
        service.disconnect()


if __name__ == "__main__":
    asyncio.run(check())
