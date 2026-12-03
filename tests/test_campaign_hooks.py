import sys, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import captions


class CampaignHooks(unittest.TestCase):
    def test_each_clip_own_hook(self):
        camp = {"titles": ["A", "B", "C", "D"]}
        captions._USED.clear()
        with mock.patch("campaign.load", return_value=camp), mock.patch("campaign.title", return_value=""), \
                mock.patch.object(captions, "recent_hooks", side_effect=lambda *a: set(captions._USED)):
            hooks = [captions.pick_hook("tjr", f"clip{i}.mp4", "en") for i in range(4)]
        self.assertEqual(len(set(hooks)), 4)


if __name__ == "__main__":
    unittest.main()
