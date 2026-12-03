import os, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import facecam


class SpeakerCut(unittest.TestCase):
    def test_segments_switch_and_smooth(self):
        fps = int(facecam.SPK_FPS)
        # 0-4 s Person 0 redet, 4-4.5 s kurz Person 1 (zu kurz), 4.5-10 s Person 0, 10-16 s Person 1
        act, times = [], []
        for i in range(16 * fps):
            t = i / fps
            spk = 1 if (4 <= t < 4.5 or t >= 10) else 0
            act.append([1.0 if spk == 0 else 0.1, 1.0 if spk == 1 else 0.1]); times.append(t)
        self.assertEqual(facecam.speaker_segments(act, times), [(0.0, 0), (10.0, 1)])

    def test_tracks(self):
        per = [[(0.1, 0.2, 0.1, 0.2), (0.7, 0.2, 0.1, 0.2)]] * 10
        self.assertEqual([round(t, 2) for t in facecam._tracks(per)], [0.15, 0.75])

    def test_render_crop_path(self):
        import live_capture as lc
        with tempfile.TemporaryDirectory() as t:
            src, dst = Path(t) / "s.mp4", Path(t) / "d.mp4"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=8",
                            "-f", "lavfi", "-i", "sine=duration=8", "-shortest", str(src)], check=True)
            os.environ.update(CROP_X="0.1", CROP_PATH="0.0:0.1;3.0:0.9;6.0:0.2", VIDEO_WIDTH="360")
            try:
                lc.render_vertical(src, dst, 0.0, 8, 8.0, fit="fill")
            finally:
                os.environ.pop("CROP_PATH", None)
            self.assertTrue(dst.exists() and dst.stat().st_size > 10_000)


if __name__ == "__main__":
    unittest.main()
