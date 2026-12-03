import io, json, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import monitor


def fake(payload):
    return mock.MagicMock(__enter__=lambda s: io.BytesIO(json.dumps(payload).encode()), __exit__=lambda *a: False)


class KickLive(unittest.TestCase):
    def test_live_channel_is_found(self):
        data = {"playback_url": "https://x.example/live.m3u8",
                "livestream": {"is_live": True, "viewer_count": 812, "categories": [{"name": "Just Chatting"}]}}
        with mock.patch("urllib.request.urlopen", return_value=fake(data)):
            out = monitor.kick_live(["tjr"])
        self.assertEqual(out["tjr"]["viewers"], 812)
        self.assertEqual(monitor.KICK_URLS["tjr"], "https://x.example/live.m3u8")
        self.assertTrue(monitor.still_in_game("tjr", ["gta"], set()))

    def test_offline_channel_is_skipped(self):
        with mock.patch("urllib.request.urlopen", return_value=fake({"livestream": None, "playback_url": "u"})):
            self.assertEqual(monitor.kick_live(["offline_x"]), {})

    def test_api_error_does_not_crash(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("blocked")):
            self.assertEqual(monitor.kick_live(["tjr2"]), {})

    def test_kick_channel_picked_in_any_category(self):
        live = {"tjr": {"viewers": 500, "game": "Trading", "kick": True}}
        self.assertEqual(monitor.pick_live(live, ["gta v"], {}, 0, 3600, {"tjr"}), "tjr")


if __name__ == "__main__":
    unittest.main()
