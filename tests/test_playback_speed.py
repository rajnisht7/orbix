import unittest
from unittest.mock import Mock, AsyncMock, patch
from media import Media, Player, PATH, PLAYER, Variant


class Speed(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.media = Media()
        self.media.keys = Mock()
        self.player = Player("vlc", "Playing", "Film", dict(MinimumRate=.5, MaximumRate=2., Rate=1.), ":1.5")
        bus = self.media.mpris
        bus.discover = AsyncMock(return_value=[self.player])
        bus.describe = AsyncMock(return_value=self.player)
        bus.call = AsyncMock()
        self.bus = bus
        self.change = dict(key="speed", speed=1.5, speedId=self.player.speed()["speedId"])

    async def test_speed_without_timeline(self):
        info = await self.media.handle(dict(key="info"))
        self.assertEqual((info["minSpeed"], info["speed"], info["maxSpeed"]), (.5, 1., 2.))
        self.assertNotIn("durationMs", info)
        self.bus.call.side_effect = lambda *args: self.player.properties.update(Rate=args[-1][-1].value)
        data = await self.media.handle(self.change)
        self.assertEqual(data["speed"], 1.5)
        self.bus.call.assert_awaited_once_with(":1.5", PATH, "org.freedesktop.DBus.Properties", "Set", "ssv",
                                               [PLAYER, "Rate", Variant("d", 1.5)])
        await self.media.handle(self.change)
        self.bus.call.assert_awaited_once()

    async def test_paused_does_not_resume(self):
        self.player.status = "Paused"
        self.player.properties.update(Position=1000, Metadata={"mpris:length": Variant("x", 50000000)})
        self.bus.call.side_effect = lambda *args: self.player.properties.update(Rate=1.5)
        data = await self.media.handle(self.change)
        self.assertEqual((data["rate"], data["speed"], data["status"]), (0, 1.5, "Paused"))

    async def test_invalid_rate_or_target(self):
        for speed in (-1, 0, .25, 2.1, "1.2", True, None, float("nan"), float("inf"), {}):
            result = await self.media.handle(dict(self.change, speed=speed))
            self.assertIn("note", result)
        for change in (dict(speedId="old"), dict(target="gone")):
            self.assertIn("note", await self.media.handle(dict(self.change, **change)))
        with self.assertRaises(ValueError):
            await self.media.handle(dict(self.change, target="system"))
        self.bus.call.assert_not_awaited()
        self.media.keys.press.assert_not_called()

    async def test_fixed_or_read_only(self):
        for change in [dict(MinimumRate=1, MaximumRate=1), dict(Rate=None), dict(CanControl=False),
                       dict(MinimumRate=float("nan")), dict(MaximumRate="2")]:
            with patch.dict(self.player.properties, change):
                self.assertFalse(self.player.speed())
                self.assertIn("note", await self.media.handle(self.change))
        self.bus.call.assert_not_awaited()

    async def test_stale_playback(self):
        self.player.title = "Other"
        result = await self.media.handle(self.change)
        self.assertIn("changed", result["note"])
        self.bus.call.assert_not_awaited()

    async def test_player_refuses_write(self):
        self.bus.call.side_effect = OSError()
        result = await self.media.handle(self.change)
        self.assertIn("not confirm", result["note"])
        self.bus.call.assert_awaited_once()
        self.media.keys.press.assert_not_called()

    async def test_silent_clamp(self):
        with patch("media.asyncio.sleep", new=AsyncMock()):
            result = await self.media.handle(self.change)
        self.assertIn("not confirm", result["note"])
        self.assertEqual(result["speed"], 1.)
        self.bus.call.assert_awaited_once()
