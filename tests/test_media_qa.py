import importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import mqa  # noqa: E402
from flash import FlashDetector  # noqa: E402

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
TMP = Path(tempfile.mkdtemp())


def ff(*args):
    r = subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", *map(str, args)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r


def tool(name, *args):
    return subprocess.run([sys.executable, str(ROOT / "bin" / name), *map(str, args)], capture_output=True, text=True)


def reject_json_constant(value):
    raise ValueError("invalid JSON constant: %s" % value)


class Cues(unittest.TestCase):
    def test_parse_srt_and_vtt(self):
        srt = "1\n00:00:01,000 --> 00:00:03,500\nHello\n\n2\n00:01:00,250 --> 00:01:02,000\nBye\n"
        vtt = "WEBVTT\n\n00:01.500 --> 00:04.000\nHi\n\n01:00:00.000 --> 01:00:01.000\nLate\n"
        self.assertEqual(mqa.parse_cues(srt), [(1.0, 3.5), (60.25, 62.0)])
        self.assertEqual(mqa.parse_cues(vtt), [(1.5, 4.0), (3600.0, 3601.0)])

    def test_merge_and_overlap(self):
        self.assertEqual(mqa.merge([(0, 2), (1, 3), (5, 6)]), [(0, 3), (5, 6)])
        self.assertEqual(mqa.overlap([(0, 4)], [(1, 2), (3, 6)]), 2.0)


class FlashLogic(unittest.TestCase):
    def run_series(self, values, fps=30, blocks=4, hot_blocks=4, **kw):
        det = FlashDetector(blocks, **kw)
        for i, v in enumerate(values):
            frame = [v if b < hot_blocks else 0.5 for b in range(blocks)]
            det.feed(i / float(fps), frame)
        return det.result()

    def test_steady_frame_passes(self):
        self.assertTrue(self.run_series([0.5] * 60)["passed"])

    def test_fast_alternation_fails(self):
        series = ([0.0] * 1 + [1.0] * 1) * 15 + [0.0] * 5  # 15 Hz at 30 fps
        r = self.run_series(series)
        self.assertFalse(r["passed"]); self.assertGreaterEqual(r["worst_area"], 0.25)

    def test_three_flashes_per_second_is_allowed(self):
        series = []
        for _ in range(3):
            series += [0.0] * 5 + [1.0] * 5  # 3 full flashes in 1 s
        series += [0.0] * 20
        self.assertTrue(self.run_series(series)["passed"])

    def test_small_area_is_allowed(self):
        series = ([0.0] + [1.0]) * 15
        self.assertTrue(self.run_series(series, blocks=16, hot_blocks=2)["passed"])  # 12.5 % of the frame

    def test_low_contrast_is_not_a_flash(self):
        series = ([0.50] + [0.55]) * 15
        self.assertTrue(self.run_series(series)["passed"])

    def test_bright_pair_is_not_a_flash(self):
        series = ([0.85] + [0.99]) * 15  # darker image is not below 0.8
        self.assertTrue(self.run_series(series)["passed"])


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class VideoCli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.flashing = TMP / "flashing.mp4"
        ff("-f", "lavfi", "-i", "color=c=black:s=64x64:r=30:d=2,geq=lum='if(lt(mod(floor(T*12),2),1),0,255)':cb=128:cr=128", "-pix_fmt", "yuv420p", cls.flashing)
        cls.steady = TMP / "steady.mp4"
        ff("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=30:d=2", "-pix_fmt", "yuv420p", cls.steady)
        # 4 s: tone for 2 s then silence for 2 s
        cls.speech = TMP / "speech.mp4"
        ff("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=10:d=4", "-f", "lavfi", "-i", "sine=f=440:d=4,volume='if(lt(t,2),1,0)':eval=frame",
           "-pix_fmt", "yuv420p", "-shortest", cls.speech)

    def test_flashing_video_fails(self):
        r = tool("video-a11y-check", self.flashing, "--skip-captions")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertIn("FAIL 2.3.1", r.stdout)

    def test_steady_video_passes(self):
        r = tool("video-a11y-check", self.steady, "--json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(json.loads(r.stdout)["passed"])

    def test_speech_without_captions_fails(self):
        r = tool("video-a11y-check", self.speech, "--skip-flash")
        self.assertEqual(r.returncode, 1); self.assertIn("no captions", r.stdout)

    def test_good_captions_pass(self):
        srt = TMP / "good.srt"
        srt.write_text("1\n00:00:00,100 --> 00:00:02,000\nSpoken words\n")
        r = tool("video-a11y-check", self.speech, "--captions", srt, "--skip-flash")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_late_and_partial_captions_fail(self):
        srt = TMP / "late.srt"
        srt.write_text("1\n00:00:01,500 --> 00:00:01,900\nToo late\n")
        r = tool("video-a11y-check", self.speech, "--captions", srt, "--skip-flash")
        self.assertEqual(r.returncode, 1); self.assertIn("first cue", r.stdout)

    def test_sibling_srt_is_found(self):
        d = TMP / "sib"; d.mkdir(exist_ok=True)
        v = d / "clip.mp4"; shutil.copy(self.speech, v)
        (d / "clip.srt").write_text("1\n00:00:00,000 --> 00:00:02,100\nWords\n")
        self.assertEqual(tool("video-a11y-check", v, "--skip-flash").returncode, 0)

    def test_silent_video_needs_no_captions(self):
        r = tool("video-a11y-check", self.steady, "--skip-flash", "--json")
        self.assertIn("no speech", json.loads(r.stdout)["checks"][0]["note"])

    def test_unreadable_file_is_error_exit(self):
        bad = TMP / "bad.mp4"; bad.write_text("not a video")
        self.assertNotEqual(tool("video-a11y-check", bad).returncode, 0)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class AudioCli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.loud = TMP / "loud.wav"
        ff("-f", "lavfi", "-i", "sine=f=440:d=6,volume=-6dB", "-ar", "48000", cls.loud)
        cls.quiet = TMP / "quiet.wav"
        ff("-f", "lavfi", "-i", "sine=f=330:d=6,volume=-30dB", "-ar", "48000", cls.quiet)
        cls.silent = TMP / "silent.wav"
        ff("-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "3", cls.silent)

    def lufs(self, path):
        return json.loads(tool("audio-loudness", "measure", path, "--json").stdout)["lufs"]

    def test_measure_orders_levels(self):
        self.assertGreater(self.lufs(self.loud), self.lufs(self.quiet) + 15)

    def test_check_fails_then_normalize_passes(self):
        self.assertEqual(tool("audio-loudness", "check", self.quiet, "--lufs", "-16").returncode, 1)
        out = TMP / "norm.wav"
        r = tool("audio-loudness", "normalize", self.quiet, out, "--lufs", "-16", "--true-peak", "-1.5")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(abs(self.lufs(out) + 16), 1.0)
        self.assertEqual(tool("audio-loudness", "check", out, "--lufs", "-16", "--tolerance", "1").returncode, 0)

    def test_true_peak_limit_is_reported(self):
        r = tool("audio-loudness", "check", self.loud, "--lufs", "-9", "--tolerance", "20", "--max-true-peak", "-40")
        self.assertEqual(r.returncode, 1); self.assertIn("true peak", r.stdout)

    def test_measure_json_is_strict_for_a_silent_file(self):
        r = tool("audio-loudness", "measure", self.silent, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout, parse_constant=reject_json_constant)
        self.assertIsNone(out["lufs"])
        self.assertIsNone(out["true_peak_db"])
        self.assertTrue(out["silent"])

    def test_measure_json_marks_an_audible_file(self):
        r = tool("audio-loudness", "measure", self.loud, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout, parse_constant=reject_json_constant)
        self.assertFalse(out["silent"])
        self.assertIsInstance(out["lufs"], float)

    def test_measure_text_reports_silence(self):
        r = tool("audio-loudness", "measure", self.silent)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("silent (no measurable loudness)", r.stdout)
        self.assertNotIn("-inf", r.stdout)

    def test_check_reports_silence(self):
        r = tool("audio-loudness", "check", self.silent)
        self.assertEqual(r.returncode, 1)
        self.assertIn("silent (no measurable loudness)", r.stdout)
        self.assertNotIn("-inf", r.stdout)

    def test_mix_ducks_and_normalizes(self):
        out = TMP / "mix.wav"
        r = tool("audio-loudness", "mix", self.loud, self.quiet, out, "--lufs", "-16")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(abs(self.lufs(out) + 16), 1.5)


if __name__ == "__main__":
    unittest.main()
