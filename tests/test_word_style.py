import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import captions


class WordStyle(unittest.TestCase):
    def test_one_word_each_censored(self):
        cues = captions.word_cues([(0.0, 0.3, "Trading,"), (0.4, 0.7, "fuck"), (3.0, 3.2, "is")], 5.0)
        self.assertEqual([c[2] for c in cues], ["TRADING", "F**K", "IS"])
        self.assertAlmostEqual(cues[1][1], 1.6)  # max. 1,2 s stehen lassen, nicht bis zum nächsten Wort

    def test_font_shipped(self):
        self.assertTrue(captions.WORD_FONT.is_file())


if __name__ == "__main__":
    unittest.main()


class Attention(unittest.TestCase):
    def test_emphasis(self):
        self.assertTrue(captions.is_emphasis("$2M"))
        self.assertTrue(captions.is_emphasis("NEVER"))
        self.assertFalse(captions.is_emphasis("THE"))

    def test_zoom_alternates_from_normal(self):
        w = [(0.0, 0.4, "a."), (3.0, 3.4, "b."), (6.0, 6.5, "c")]
        f = captions.zoom_filter(w, 1080, 1920)
        self.assertIn("if(lt(t,3.0),1.0,if(lt(t,6.0),1.12,1.0))", f)
        self.assertEqual(captions.zoom_filter([], 1080, 1920), "")
