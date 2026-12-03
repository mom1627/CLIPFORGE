import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import facecam


class FillCrop(unittest.TestCase):
    def test_face_left(self):
        # Gesicht bei 20 % der Breite -> Ausschnitt ganz links
        self.assertEqual(facecam.crop_x_from_faces([[(0.15, 0.2, 0.1, 0.2)]] * 3), 0.061)

    def test_face_center(self):
        self.assertAlmostEqual(facecam.crop_x_from_faces([[(0.45, 0.2, 0.1, 0.2)]]), 0.5, places=2)

    def test_face_right_biggest_wins(self):
        frames = [[(0.75, 0.2, 0.15, 0.3), (0.1, 0.1, 0.03, 0.05)]] * 4
        self.assertGreater(facecam.crop_x_from_faces(frames), 0.9)

    def test_no_face(self):
        self.assertIsNone(facecam.crop_x_from_faces([[], []]))


if __name__ == "__main__":
    unittest.main()
