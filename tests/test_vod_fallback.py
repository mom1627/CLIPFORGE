import sys, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import vod_clips as vc


class HelixEmptyFallback(unittest.TestCase):
    def test_uses_ytdlp_when_helix_empty(self):
        now = datetime.now(timezone.utc)
        helix = [{"data": [{"id": "1"}]}, {"data": []}]
        fake = {"id": "2952158941", "url": "https://www.twitch.tv/videos/2952158941",
                "duration": 17908, "title": "x", "channel": "shroud",
                "created_at": (now - timedelta(hours=6)).isoformat()}
        with mock.patch.object(vc, "helix_get", side_effect=helix), \
             mock.patch.object(vc, "cmd", return_value=SimpleNamespace(stdout="v2952158941\n")), \
             mock.patch.object(vc, "url_vod", return_value=fake):
            out = vc.list_recent_vods("shroud", "t", now - timedelta(hours=72), 2, "")
        self.assertEqual([v["id"] for v in out], ["2952158941"])

    def test_fallback_respects_cutoff(self):
        now = datetime.now(timezone.utc)
        old = {"id": "1", "duration": 100, "title": "", "channel": "a",
               "created_at": (now - timedelta(days=10)).isoformat()}
        with mock.patch.object(vc, "cmd", return_value=SimpleNamespace(stdout="v1\n")), \
             mock.patch.object(vc, "url_vod", return_value=old):
            self.assertEqual(vc.ytdlp_recent_vods("a", now - timedelta(hours=72), 2, ""), [])


if __name__ == "__main__":
    unittest.main()
