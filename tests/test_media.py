import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch

from evdev import ecodes as e
from dbus_next import Variant
from media import COMMANDS, Media, MediaKeys, Mpris, Player, PREFIX, PATH, PLAYER


class Routing(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.media = Media()
        self.media.keys = Mock()
        self.media.mpris = AsyncMock()
        self.haruna = Player("haruna", "Playing", "Film", {})
        self.browser = Player("chromium.instance2", "Paused", "Clip", {})
        self.media.mpris.discover.return_value = [self.browser, self.haruna]
        self.media.mpris.describe.return_value = None

    async def test_auto(self):
        result = await self.media.handle({"key": "playPause"})
        self.assertEqual(result["player"], "haruna")
        self.media.mpris.send.assert_awaited_once_with(self.haruna, "playPause")
        self.media.keys.press.assert_not_called()
        self.haruna.status = "Paused"
        self.assertEqual((await self.media.handle({"key": "info"}))["player"], "haruna")

    async def test_specific_browser(self):
        result = await self.media.handle({"key": "playPause", "target": self.browser.name})
        self.assertEqual(result["title"], "Clip")
        self.media.mpris.send.assert_awaited_once_with(self.browser, "playPause")

    async def test_lost_target_does_not_control_other_player(self):
        response = await self.media.handle({"key": "next", "target": "gone"})
        self.assertEqual(response["status"], "Unavailable")
        self.media.keys.press.assert_not_called()
        self.media.mpris.send.assert_not_awaited()

    async def test_no_session(self):
        self.media.mpris.discover.return_value = []
        result = await self.media.handle({"key": "info"})
        self.assertEqual(result["player"], "System keys")
        self.assertEqual(result["status"], "Stopped")
        self.media.keys.press.assert_not_called()
        await self.media.handle({"key": "playPause"})
        self.media.keys.press.assert_called_once_with("playPause")

    async def test_stopped_players(self):
        self.haruna.status = self.browser.status = "Stopped"
        for target in ("auto", "system", self.haruna.name):
            result = await self.media.handle({"target": target, "key": "info"})
            self.assertEqual(result["status"], "Stopped")
            self.assertNotIn("durationMs", result)

    async def test_system_keys_show_playing_title(self):
        response = await self.media.handle({"target": "system", "key": "info"})
        self.assertEqual((response["title"], response["player"]), ("Film", "System keys"))
        self.assertNotIn("trackId", response)

    async def test_read_only_session_title(self):
        self.haruna.properties["CanControl"] = False
        response = await self.media.handle({"key": "info"})
        self.assertEqual(response["title"], "Film")

    async def test_manual_system_mode_bypasses_dbus(self):
        await self.media.handle({"target": "system", "key": "next"})
        self.media.mpris.discover.assert_not_awaited()
        self.media.keys.press.assert_called_once_with("next")

    async def test_missing_uinput(self):
        self.media.keys.press.side_effect = PermissionError()
        response = await self.media.handle({"key": "stop", "target": "system"})
        self.assertIn("/dev/uinput", response["note"])

    async def test_command_timeout_does_not_double_toggle(self):
        self.media.mpris.send.side_effect = TimeoutError()
        result = await self.media.handle({"key": "playPause"})
        self.assertIn("No confirmation", result["note"])
        self.media.keys.press.assert_not_called()

    async def test_unsupported_action(self):
        self.haruna.properties["CanSeek"] = False
        explicit = await self.media.handle({"key": "back", "target": "haruna"})
        self.assertIn("does not support", explicit["note"])
        self.media.keys.press.assert_not_called()
        await self.media.handle({"key": "back"})
        self.media.keys.press.assert_called_once_with("back")

    async def test_invalid(self):
        for key in ("", None, "unknown", ["play"], "KEY_ENTER"):
            with self.assertRaises(ValueError):
                await self.media.handle({"key": key})
        self.media.mpris.discover.assert_not_awaited()
        self.media.keys.press.assert_not_called()


class Bus(unittest.IsolatedAsyncioTestCase):
    async def test_no_bus(self):
        bus = Mpris(Mock(side_effect=FileNotFoundError()))
        self.assertEqual(await bus.discover(), [])

    async def test_alias_and_metadata(self):
        bus = Mpris()
        bus.bus = Mock(connected=True)
        names = ["vlc", "vlc.instance9"]
        track = Variant("a{sv}", {"xesam:url": Variant("s", "file:///home/user/My%20Film.mp4")})
        data = {"PlaybackStatus": Variant("s", "Playing"), "Metadata": track}
        bus.call = AsyncMock(side_effect=[
            SimpleNamespace(body=[["org.example"] + [PREFIX + s for s in names]]),
            SimpleNamespace(body=[data], sender=":1.12"),
            SimpleNamespace(body=[data], sender=":1.13")])
        players = await bus.discover()
        self.assertEqual([(p.name, p.title) for p in players], [("vlc", "My Film.mp4")])

    async def test_member_mapping(self):
        player = Player("haruna", "Playing", "A", {}, ":1.2")
        bus = Mpris()
        bus.call = AsyncMock()
        for key, member in [("playPause", "PlayPause"), ("previous", "Previous"),
                            ("next", "Next"), ("stop", "Stop")]:
            await bus.send(player, key)
            bus.call.assert_awaited_with(":1.2", PATH, PLAYER, member)
        for key, offset in [("forward", 10000000), ("back", -10000000)]:
            await bus.send(player, key)
            bus.call.assert_awaited_with(":1.2", PATH, PLAYER, "Seek", "x", [offset])

    @patch("media.UInput")
    def test_only_media_keys(self, factory):
        keys = MediaKeys()
        for action, (_, code, _) in COMMANDS.items():
            keys.press(action)
            self.assertEqual(factory.return_value.method_calls[-4:], [
                call.write(e.EV_KEY, code, 1), call.syn(), call.write(e.EV_KEY, code, 0), call.syn()])
        self.assertEqual(set(factory.call_args.args[0][e.EV_KEY]), {
            e.KEY_PLAYPAUSE, e.KEY_PREVIOUSSONG, e.KEY_NEXTSONG, e.KEY_STOPCD, e.KEY_REWIND, e.KEY_FASTFORWARD})
        keys.close()
        factory.return_value.close.assert_called_once()


class Timeline(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.media = Media()
        self.media.keys = Mock()
        self.metadata = {"mpris:length": Variant("x", 95000000), "mpris:trackid": Variant("o", "/track/1")}
        self.player = Player("brave", "Playing", "Video", {
            "Position": 12000000, "CanSeek": True, "Metadata": self.metadata, "Rate": 1.5}, ":1.3")
        self.media.mpris.discover = AsyncMock(return_value=[self.player])
        self.media.mpris.describe = AsyncMock(return_value=self.player)
        self.media.mpris.call = AsyncMock()
        self.msg = {"key": "seek", "positionMs": 47500, "trackId": self.player.timeline()["trackId"]}

    async def test_progress(self):
        data = await self.media.handle({"key": "info"})
        self.assertEqual((data["durationMs"], data["positionMs"], data["rate"]), (95000, 12000, 1.5))
        self.player.status = "Paused"
        self.assertEqual(self.player.timeline()["rate"], 0)
        self.player.status = "Stopped"
        self.assertFalse(self.player.timeline())

    async def test_absolute_seek(self):
        await self.media.handle(self.msg)
        self.media.mpris.call.assert_awaited_once_with(":1.3", PATH, PLAYER, "SetPosition", "ox", ["/track/1", 47500000])

    async def test_relative_seek(self):
        self.metadata.pop("mpris:trackid")
        self.msg.update(trackId=self.player.timeline()["trackId"], positionMs=4000)
        await self.media.handle(self.msg)
        self.media.mpris.call.assert_awaited_once_with(":1.3", PATH, PLAYER, "Seek", "x", [-8000000])

    async def test_stale_track(self):
        self.player.title = "New track"
        self.assertIn("note", await self.media.handle(self.msg))
        self.media.mpris.call.assert_not_awaited()
        self.media.keys.press.assert_not_called()

    async def test_nonseekable(self):
        self.player.properties["CanSeek"] = False
        self.assertFalse((await self.media.handle(self.msg))["canSeek"])
        self.media.mpris.call.assert_not_awaited()
        del self.metadata["mpris:length"]
        self.assertNotIn("durationMs", await self.media.handle({"key": "info"}))

    async def test_invalid(self):
        for value in (-1, True, 95001, None):
            with self.assertRaises(ValueError):
                await self.media.handle(dict(self.msg, positionMs=value))
        with self.assertRaises(ValueError):
            await self.media.handle(dict(self.msg, target="system"))
        self.media.mpris.call.assert_not_awaited()

    async def test_position_fetched_separately(self):
        bus = Mpris()
        data = {"Metadata": Variant("a{sv}", self.metadata), "PlaybackStatus": Variant("s", "Playing")}
        bus.call = AsyncMock(side_effect=[SimpleNamespace(body=[data], sender=":1.3"),
                                          SimpleNamespace(body=[Variant("x", 12345678)])])
        player = await bus.describe(PREFIX + "brave")
        self.assertEqual(player.timeline()["positionMs"], 12345)
        bus.call.assert_awaited_with(":1.3", PATH, "org.freedesktop.DBus.Properties",
                                    "Get", "ss", [PLAYER, "Position"])

    async def test_title_separate_from_artist(self):
        self.metadata.update({"xesam:title": Variant("s", "  Orbit  "),
                              "xesam:artist": Variant("as", ["Singer", "Guest"])})
        bus = Mpris()
        data = {"Metadata": Variant("a{sv}", self.metadata), "PlaybackStatus": Variant("s", "Playing"),
                "Position": Variant("x", 50000)}
        bus.call = AsyncMock(return_value=SimpleNamespace(body=[data], sender=":1.2"))
        player = await bus.describe(PREFIX + "brave")
        self.assertEqual((player.title, player.artist), ("Orbit", "Singer, Guest"))
        self.media.mpris.discover.return_value = [player]
        result = await self.media.handle({"key": "info"})
        self.assertEqual(result["title"], "Orbit")
        self.assertEqual(result["artist"], "Singer, Guest")
