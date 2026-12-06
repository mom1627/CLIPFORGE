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


class KickClips(unittest.TestCase):
    def test_filters_short_gambling_and_old(self):
        import vod_clips
        from datetime import datetime, timezone, timedelta
        now = datetime.now(timezone.utc)
        t = lambda h: (now - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        rows = {"clips": [
            {"id": "a", "title": "10m wallet", "duration": 106, "created_at": t(1), "clip_url": "https://c/a/playlist.m3u8", "view_count": 9},
            {"id": "b", "title": "blackjack", "duration": 180, "created_at": t(1), "clip_url": "https://c/b/playlist.m3u8"},
            {"id": "c", "title": "short", "duration": 30, "created_at": t(1), "clip_url": "https://c/c/playlist.m3u8"},
            {"id": "d", "title": "old", "duration": 120, "created_at": t(100), "clip_url": "https://c/d/playlist.m3u8"},
            {"id": "e", "title": "chat", "duration": 90, "created_at": t(2), "clip_url": "https://c/e/playlist.m3u8",
             "category": {"name": "Slots & Casino"}}]}
        with mock.patch("urllib.request.urlopen", return_value=fake(rows)):
            out = vod_clips.kick_clips("tjr", 24, 10)
        self.assertEqual([c["id"] for c in out], ["a"])
        self.assertTrue(out[0]["kick_clip"])

    def test_same_moment_only_once(self):
        import vod_clips
        from datetime import datetime, timezone, timedelta
        now = datetime.now(timezone.utc)
        t = lambda s: (now - timedelta(seconds=s)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        rows = {"clips": [
            {"id": "a", "title": "x", "duration": 90, "created_at": t(3600), "clip_url": "https://c/a/playlist.m3u8"},
            {"id": "b", "title": "x", "duration": 90, "created_at": t(3570), "clip_url": "https://c/b/playlist.m3u8"},
            {"id": "c", "title": "y", "duration": 90, "created_at": t(600), "clip_url": "https://c/c/playlist.m3u8"}]}
        with mock.patch("urllib.request.urlopen", return_value=fake(rows)):
            out = vod_clips.kick_clips("tjr", 24, 10)
        self.assertEqual([c["id"] for c in out], ["a", "c"])
