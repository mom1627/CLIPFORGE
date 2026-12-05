import json, os, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import captions, update_index  # noqa: E402


class OverrideTest(unittest.TestCase):
    def test_hook_text_env_wins(self):
        with mock.patch.dict(os.environ, {"HOOK_TEXT": "I HATED MYSELF"}):
            self.assertEqual(captions.make_hook("tjr", "irgendwas", "en"), "I HATED MYSELF")

    def test_caption_override_used(self):
        over = json.loads((update_index.ROOT / "docs/caption_overrides.json").read_text(encoding="utf-8"))
        f = "tjr_20250717_161753.mp4"
        index = {f: {"file": f, "streamer": "tjr", "campaign": "tjr", "caption": "TJR's honest trading advice"}}
        update_index.fix_captions(index)
        self.assertEqual(index[f]["caption"], over[f])
        self.assertIn("#TJR", index[f]["caption"])
        self.assertNotIn("Rate this", index[f]["caption"])


if __name__ == "__main__":
    unittest.main()
