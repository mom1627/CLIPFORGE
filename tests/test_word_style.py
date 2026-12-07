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


class ProEdit(unittest.TestCase):
    def test_pro_edit_has_push_flash_punch_grade(self):
        w = [(0.0, 0.4, "a."), (3.0, 3.4, "b."), (6.0, 6.5, "c."), (7.0, 7.3, "never"), (10.0, 10.3, "x")]
        f = captions.pro_edit_filter(w, 1080, 1920, duration=12)
        self.assertIn("1.0+0.04*(t-0.0)", f)        # Ken-Burns-Push in Einstellung 1
        self.assertIn("0.28*gte(t,6.0)", f)          # Weiß-Blitz nur an jedem 2. Schnitt
        self.assertNotIn("0.28*gte(t,3.0)", f)
        self.assertIn("0.07*gte(t,7.0)", f)          # Punch auf "never"
        self.assertIn("eq=contrast=1.08", f)
        self.assertIn("vignette", f)


class Phrases(unittest.TestCase):
    def test_chunks_break_on_punctuation_and_size(self):
        w = [(0, .2, "You"), (.2, .4, "are"), (.4, .6, "six"), (.6, .8, "months"), (.8, 1.0, "away."), (1.1, 1.3, "Kill")]
        ch = captions.phrase_chunks(w, 5.0)
        self.assertEqual([c[2] for c in ch], [["YOU", "ARE", "SIX"], ["MONTHS", "AWAY"], ["KILL"]])

    def test_render_hook_and_phrases(self):
        import tempfile
        from pathlib import Path
        w = [(0.5, 0.9, "You"), (0.9, 1.3, "are"), (1.3, 2.0, "broke."), (3.5, 4.0, "Million")]
        with tempfile.TemporaryDirectory() as d:
            lst = captions.build_overlay_frames(w, "He was broke at 22", 1080, 1920, 6.0, Path(d), style="word")
            txt = lst.read_text()
            durs = [float(l.split()[1]) for l in txt.splitlines() if l.startswith("duration")]
            self.assertAlmostEqual(sum(durs), 6.0, places=2)
            self.assertGreater(txt.count("file"), 6)
