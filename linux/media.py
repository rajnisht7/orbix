import asyncio
import hashlib
import math
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from dbus_next import Message, MessageFlag, MessageType, Variant
from dbus_next.aio import MessageBus
from dbus_next.errors import AuthError, DBusError, InvalidAddressError
from evdev import UInput, ecodes
from evdev.uinput import UInputError

PREFIX = "org.mpris.MediaPlayer2."
PLAYER = PREFIX + "Player"
PATH = "/org/mpris/MediaPlayer2"
COMMANDS = {
    "playPause": ("PlayPause", ecodes.KEY_PLAYPAUSE, "CanPause"),
    "previous": ("Previous", ecodes.KEY_PREVIOUSSONG, "CanGoPrevious"),
    "next": ("Next", ecodes.KEY_NEXTSONG, "CanGoNext"),
    "stop": ("Stop", ecodes.KEY_STOPCD, "CanControl"),
    "forward": ("Seek", ecodes.KEY_FASTFORWARD, "CanSeek"),
    "back": ("Seek", ecodes.KEY_REWIND, "CanSeek"),
}
BUS_ERRORS = (OSError, EOFError, AuthError, DBusError, InvalidAddressError, ValueError)


class MediaKeys:
    def __init__(self):
        self.device = None

    def open(self):
        if self.device is None:
            keys = [entry[1] for entry in COMMANDS.values()]
            self.device = UInput({ecodes.EV_KEY: keys}, name="Orbix Media Keys")

    def press(self, key):
        code = COMMANDS[key][1]
        self.open()
        for value in (1, 0):
            self.device.write(ecodes.EV_KEY, code, value)
            self.device.syn()

    def close(self):
        if self.device is not None:
            self.device.close()
            self.device = None


@dataclass
class Player:
    name: str
    status: str
    title: str
    properties: dict
    owner: str = ""

    def metadata(self, key):
        return getattr(self.properties.get("Metadata", {}).get(key), "value", None)

    @property
    def artist(self):
        names = self.metadata("xesam:artist")
        if isinstance(names, list):
            return ", ".join(str(n).strip() for n in names if n)[:90]
        return str(names or "").strip()[:90]

    def timeline(self):
        length = self.metadata("mpris:length")
        position = self.properties.get("Position")
        if (type(length) is not int or length < 1000 or type(position) is not int
                or position < 0 or self.status == "Stopped"):
            return {}
        track = self.metadata("mpris:trackid")
        identity = (self.owner, self.name, track, self.title, self.metadata("xesam:url"), length)
        token = hashlib.sha256(repr(identity).encode()).hexdigest()[:32]
        rate = self.properties.get("Rate", 1)
        if not isinstance(rate, (int, float)) or not math.isfinite(rate):
            rate = 1
        return {"durationMs": length // 1000, "positionMs": min(position, length) // 1000,
                "rate": rate if self.status == "Playing" else 0, "trackId": token,
                "canSeek": bool(self.properties.get("CanSeek") and self.properties.get("CanControl", True))}

    def speed(self):
        if self.status == "Stopped" or not self.properties.get("CanControl", True):
            return {}
        low, high, rate = (self.properties.get(key) for key in ("MinimumRate", "MaximumRate", "Rate"))
        if not all(type(x) in (int, float) and math.isfinite(x) for x in (low, high, rate)):
            return {}
        low, high = max(low, .25), min(high, 4)
        if not low <= 1 <= high or low == high or rate <= 0:
            return {}
        identity = (self.owner, self.name, self.metadata("mpris:trackid"), self.metadata("xesam:url"), self.title)
        token = hashlib.sha256(repr(identity).encode()).hexdigest()[:32]
        return dict(speed=rate, minSpeed=low, maxSpeed=high, speedId=token)

    def supports(self, key):
        capability = COMMANDS[key][2]
        if key == "playPause" and self.status != "Playing":
            capability = "CanPlay"
        return self.properties.get("CanControl", True) and self.properties.get(capability, True)


class Mpris:
    def __init__(self, factory=MessageBus):
        self.factory = factory
        self.bus = None

    def close(self):
        if self.bus is not None:
            self.bus.disconnect()
            self.bus = None

    async def call(self, destination, path, interface, member, signature="", body=None):
        async with asyncio.timeout(1):
            reply = await self.bus.call(Message(
                destination=destination, path=path, interface=interface, member=member,
                signature=signature, body=body or [], flags=MessageFlag.NO_AUTOSTART))
        if reply.message_type == MessageType.ERROR:
            raise OSError(reply.error_name)
        return reply

    async def describe(self, name):
        try:
            reply = await self.call(name, PATH, "org.freedesktop.DBus.Properties",
                                    "GetAll", "s", [PLAYER])
            values, = reply.body
            properties = {k: v.value for k, v in values.items()}
            status = properties.get("PlaybackStatus")
            if status not in ("Playing", "Paused", "Stopped"):
                return None
            metadata = properties.get("Metadata", {})
            if "mpris:length" in metadata and "Position" not in properties and status != "Stopped":
                try:
                    current = await self.call(reply.sender, PATH, "org.freedesktop.DBus.Properties",
                                              "Get", "ss", [PLAYER, "Position"])
                    properties["Position"] = current.body[0].value
                except BUS_ERRORS:
                    pass
            title = ""
            for key in ("xesam:title", "title", "vlc:nowplaying"):
                value = getattr(metadata.get(key), "value", "")
                if isinstance(value, str) and value.strip():
                    title = value.strip()
                    break
            if not title and metadata.get("xesam:url"):
                location = urlsplit(str(metadata["xesam:url"].value))
                filename = unquote(location.path.rsplit("/", 1)[-1])
                if location.scheme == "file" or filename.lower().endswith(
                        (".mp3", ".mp4", ".wav", ".webm", ".ogg", ".mkv", ".flac", ".m4a", ".mov")):
                    title = filename
            return Player(name[len(PREFIX):], status, title[:170], properties, reply.sender)
        except (*BUS_ERRORS, AttributeError, TypeError):
            return None

    async def discover(self):
        try:
            if self.bus is None or not self.bus.connected:
                self.bus = self.factory()
                async with asyncio.timeout(1):
                    await self.bus.connect()
            reply = await self.call("org.freedesktop.DBus", "/org/freedesktop/DBus",
                                    "org.freedesktop.DBus", "ListNames")
            names, = reply.body
            ids = sorted(n for n in names if n.startswith(PREFIX) and len(n) <= 145)
            players = await asyncio.gather(*(self.describe(name) for name in ids[:12]))
            # VLC can list the same player twice.
            unique = {}
            for player in players:
                if player:
                    unique.setdefault(player.owner, player)
            available = list(unique.values())
            instances = [p for p in available if p.name.startswith("vlc.instance")]
            if len(instances) == 1:
                alias = instances[0]
                if any(p.name == "vlc" and (p.title, p.status) == (alias.title, alias.status)
                       for p in available):
                    available.remove(alias)
            elif instances:
                available = [p for p in available if p.name != "vlc"]
            return available
        except BUS_ERRORS:
            self.close()
            return []

    async def seek(self, player, milliseconds):
        track = player.metadata("mpris:trackid")
        position = min(milliseconds * 1000, player.metadata("mpris:length") - 1)
        if isinstance(track, str) and track.startswith("/") and track != PATH + "/TrackList/NoTrack":
            await self.call(player.owner, PATH, PLAYER, "SetPosition", "ox", [track, position])
        else:
            await self.call(player.owner, PATH, PLAYER, "Seek", "x", [position - player.properties["Position"]])

    async def send(self, player, key):
        method = COMMANDS[key][0]
        if method == "Seek":
            offset = 10_000_000 if key == "forward" else -10_000_000
            await self.call(player.owner, PATH, PLAYER, method, "x", [offset])
        else:
            await self.call(player.owner, PATH, PLAYER, method)


async def set_speed(bus, player, speed, token, allowed=lambda: True):
    info = player.speed() if player else {}
    if not info or info["speedId"] != token:
        raise ValueError("Player changed or speed control unavailable")
    if type(speed) not in (int, float) or not info["minSpeed"] <= speed <= info["maxSpeed"]:
        raise ValueError(f'Choose a speed between {info["minSpeed"]:g}x and {info["maxSpeed"]:g}x')
    if math.isclose(info["speed"], speed, abs_tol=.001):
        return player
    if not allowed():
        raise ValueError("Access disabled")
    try:
        await bus.call(player.owner, PATH, "org.freedesktop.DBus.Properties", "Set", "ssv",
                       [PLAYER, "Rate", Variant("d", float(speed))])
        for delay in (0, .06, .14, .25):
            await asyncio.sleep(delay)
            if not allowed():
                raise ValueError("Access disabled")
            current = await bus.describe(PREFIX + player.name)
            fields = current.speed() if current else {}
            if fields.get("speedId") != token:
                break
            if math.isclose(fields["speed"], speed, abs_tol=.001):
                return current
    except BUS_ERRORS:
        pass
    raise ValueError("Player did not confirm playback speed")


class Media:
    def __init__(self):
        self.mpris = Mpris()
        self.keys = MediaKeys()
        self.last = None

    def close(self):
        self.mpris.close()
        self.keys.close()

    async def handle(self, request):
        key = request.get("key")
        target = request.get("target", "auto")
        if not isinstance(key, str) or (key not in ("info", "seek", "speed") and key not in COMMANDS):
            raise ValueError("Unknown media command")
        if not isinstance(target, str) or len(target) > 128:
            raise ValueError("Invalid media target")

        if key == "seek":
            position = request.get("positionMs")
            if type(position) is not int or position < 0 or not isinstance(request.get("trackId"), str):
                raise ValueError("Invalid seek")
            if target == "system":
                raise ValueError("System keys cannot seek to a timestamp")
        if target == "system" and key == "speed":
            raise ValueError("System keys cannot change playback speed")
        if target == "system" and key != "info":
            return await self.system_key(key, {"type": "media", "target": target,
                                               "player": "System keys", "status": "Desktop controls playback"})

        players = await self.mpris.discover()
        players.sort(key=lambda p: (p.status != "Playing", p.status == "Stopped", p.name != self.last))
        result = {"type": "media", "players": [p.name for p in players], "target": target,
                  "player": "System keys", "status": "Desktop controls playback", "title": ""}
        chosen = None
        if target == "auto":
            chosen = next((p for p in players if p.properties.get("CanControl", True)), None)
            if key == "info" and players and players[0].status == "Playing" and (
                    chosen is None or chosen.status != "Playing"):
                chosen = players[0]
        elif target != "system":
            chosen = next((p for p in players if p.name == target), None)
            if not chosen:
                result.update(player=target[:60], status="Unavailable", note="Select another player or Auto")
                return result

        if key == "speed":
            try:
                chosen = await set_speed(self.mpris, chosen, request.get("speed"), request.get("speedId"))
                self.last = chosen.name
            except ValueError as error:
                result["note"] = str(error)
                if chosen:
                    chosen = next((p for p in await self.mpris.discover() if p.owner == chosen.owner), None)
            if chosen:
                result.update(player=chosen.name, status=chosen.status, title=chosen.title, artist=chosen.artist,
                              **chosen.timeline(), **chosen.speed())
            return result

        if key == "seek":
            timeline = chosen.timeline() if chosen else {}
            if not timeline.get("canSeek") or request["trackId"] != timeline.get("trackId"):
                result["note"] = "Track changed or seeking unavailable"
            elif position > timeline["durationMs"]:
                raise ValueError("Position outside track")
            else:
                try:
                    await self.mpris.seek(chosen, position)
                    self.last = chosen.name
                    await asyncio.sleep(.08)
                    chosen = await self.mpris.describe(PREFIX + chosen.name) or chosen
                except BUS_ERRORS:
                    result["note"] = "Player could not confirm the seek"
            if chosen:
                result.update(player=chosen.name, status=chosen.status, title=chosen.title, artist=chosen.artist, **chosen.timeline(), **chosen.speed())
            return result

        if chosen is not None:
            if target == "auto" and chosen.status == "Playing":
                self.last = chosen.name
            if key != "info" and not chosen.supports(key):
                if target != "auto":
                    result.update(player=chosen.name, status=chosen.status, title=chosen.title, artist=chosen.artist,
                                  note="This player does not support that action")
                    return result
                chosen = None

        if chosen is None:
            if key == "info" and players and players[0].status != "Stopped":
                active = players[0]
                result.update(title=active.title, artist=active.artist, status=active.status)
            elif key == "info":
                result["status"] = "Stopped"
            return result if key == "info" else await self.system_key(key, result)

        if key != "info":
            try:
                await self.mpris.send(chosen, key)
                self.last = chosen.name
                chosen = await self.mpris.describe(PREFIX + chosen.name) or chosen
            except BUS_ERRORS:
                # A toggle may have worked despite the timeout. Skip the retry.
                result["note"] = "No confirmation from player. Try System keys."
        result.update(player=chosen.name, status=chosen.status, title=chosen.title, artist=chosen.artist, **chosen.timeline(), **chosen.speed())
        return result

    async def system_key(self, key, result):
        try:
            await asyncio.to_thread(self.keys.press, key)
            if key in ("forward", "back"):
                result["note"] = "Seek key sent · player controls distance"
        except (OSError, UInputError):
            result["note"] = "System keys need write access to /dev/uinput"
        return result
