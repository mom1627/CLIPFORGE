import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import cinematic_edit as ce


class EditTest(unittest.TestCase):
    def test_lengths_sum_and_rhythm(self):
        lens = ce.shot_lengths(20, 10)
        self.assertAlmostEqual(sum(lens), 20, places=2)
        self.assertLess(lens[0], lens[2])  # kurz-kurz-lang

    def test_stars_rise_1_to_5(self):
        s = [ce.stars_for(i, 10) for i in range(10)]
        self.assertEqual((s[0], s[-1]), (1, 5))
        self.assertEqual(s, sorted(s))


if __name__ == "__main__":
    unittest.main()
