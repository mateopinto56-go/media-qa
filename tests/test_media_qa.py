import argparse, importlib.machinery, importlib.util, io, json, math, os, re, shutil, struct, signal, subprocess, sys, tempfile, time, types, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import flash, mqa  # noqa: E402
from flash import FlashDetector  # noqa: E402

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
TMP = Path(tempfile.mkdtemp())


def ff(*args):
    r = subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", *map(str, args)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def tool(name, *args, **kw):
    return subprocess.run([sys.executable, str(ROOT / "bin" / name), *map(str, args)], capture_output=True, text=True, **kw)


PASSTHROUGH = (mqa.sync_option() if HAVE_FFMPEG else "-vsync", "passthrough")


def fake_ffmpeg(script, **env):
    """An environment where ffmpeg is this script."""
    d = Path(tempfile.mkdtemp(dir=TMP))
    (d / "ffmpeg").write_text("#!/bin/sh\n" + script); (d / "ffmpeg").chmod(0o755)
    return dict(os.environ, PATH=str(d) + os.pathsep + os.environ["PATH"], **env)


def reject_json_constant(value):
    raise ValueError("invalid JSON constant: %s" % value)


# for a fake ffmpeg: go to the folder where the times of the frames are asked for, if they are
TO_THE_TIMES = r"""for a; do case "$a" in *file=*/frames.txt*) cd "$(printf %s "$a" | sed 's|.*file=\(.*\)/frames.txt.*|\1|')";; esac; done
"""
# for a fake ffmpeg: 30 black 32x18 frames in one second, with their times
ONE_SECOND = """for i in 0 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29; do
echo "frame:$i pts:$((i * 33333)) pts_time:0"; done | tee frames.txt > ticks.txt
head -c 103680 /dev/zero
"""


class Cues(unittest.TestCase):
    def test_parse_srt_and_vtt(self):
        srt = "1\n00:00:01,000 --> 00:00:03,500\nHello\n\n2\n00:01:00,250 --> 00:01:02,000\nBye\n"
        vtt = "WEBVTT\n\n00:01.500 --> 00:04.000\nHi\n\n01:00:00.000 --> 01:00:01.000\nLate\n"
        self.assertEqual(mqa.parse_cues(srt), [(1.0, 3.5), (60.25, 62.0)])
        self.assertEqual(mqa.parse_cues(vtt), [(1.5, 4.0), (3600.0, 3601.0)])
        self.assertEqual(mqa.parse_cues(vtt, vtt=True), [(1.5, 4.0), (3600.0, 3601.0)])

    def test_a_cue_that_shows_nothing_is_not_a_cue(self):
        time = "%d\n00:00:0%d,000 --> 00:00:0%d,500\n%s\n\n"
        for blank in ("", " ", "\u00a0", "\u200b\ufeff", "\u2800", "&nbsp;", "<i></i>", "{\\an8}"):
            srt = "".join(time % (n, n, n, text) for n, text in enumerate((blank, "Words", blank), 1))
            self.assertEqual(mqa.parse_cues(srt), [(2.0, 2.5)], blank)
            vtt = "WEBVTT\n\n" + srt.replace(",", ".").replace("2\n", "a name\n", 1)
            self.assertEqual(mqa.parse_cues(vtt, vtt=True), [(2.0, 2.5)], blank)
        for text in ("42", "\u266a", "<i>Yes</i>", "\nafter a blank line", "\u00bfQu\u00e9?", "\u5b57", "<music>", "<m\u00fasica>"):
            self.assertEqual(mqa.parse_cues(time % (1, 1, 1, text) + time % (2, 2, 2, "Words")), [(1.0, 1.5), (2.0, 2.5)], text)
        unnumbered = "00:00:01,000 --> 00:00:02,000\n2\n\n00:00:03,000 --> 00:00:04,000\n1\n"
        self.assertEqual(mqa.parse_cues(unnumbered), [(1.0, 2.0), (3.0, 4.0)])
        self.assertEqual(mqa.parse_cues("WEBVTT\n\n00:01.000 --> 00:02.000\n<music>\n", vtt=True), [])  # a browser takes it for a tag
        cue = "WEBVTT\n\n00:01.000 --> 00:02.000 align:start position:0%%\n%s\nyeah<00:01.500><c> right</c>"
        self.assertEqual((mqa.parse_cues(cue % " ", vtt=True), mqa.parse_cues(cue % "", vtt=True)), ([(1.0, 2.0)], []))  # YouTube writes the first

    def test_vtt_follows_the_rules_of_browsers(self):
        good = "WEBVTT - title\n\n1:02:03.500 --> 01:02:04.500 align:start\nHi\n\n00:01.000-->00:02.000\nHi\n"
        self.assertEqual((mqa.vtt_problems(good), len(mqa.parse_cues(good, vtt=True))), ([], 2))
        for text in ("", "1\n00:00:01,000 --> 00:00:02,000\nHi\n", "\nWEBVTT\n", "WEBVTTX\n", "webvtt\n"):
            self.assertIn("first line is not WEBVTT", mqa.vtt_problems(text)[0], text)
        for time in ("00:00:01,000 --> 00:00:02,000", "00:00:01.00 --> 00:00:02.00", "0:01.000 --> 0:02.000", "00:61:00.000 --> 00:62:00.000",
                     "00:00:01 --> 00:00:02", "00:00:01:000 --> 00:00:02:000", "00:00:01.0000 --> 00:00:02.0000", "00.01:01.000 --> 00.01:02.000"):
            bad = "WEBVTT\n\n%s\nHi\n\n00:03.000 --> 00:04.000\nHi\n" % time
            self.assertEqual(mqa.parse_cues(bad, vtt=True), [(3.0, 4.0)], time)
            self.assertIn("leave out 1 cue(s) with times like '%s'" % time, mqa.vtt_problems(bad)[0])

    def test_merge_and_overlap(self):
        self.assertEqual(mqa.merge([(0, 2), (1, 3), (5, 6)]), [(0, 3), (5, 6)])
        self.assertEqual(mqa.overlap([(0, 4)], [(1, 2), (3, 6)]), 2.0)


class CliValidation(unittest.TestCase):
    def test_negative_lead_is_rejected(self):
        # A negative lead is nonsense: with --lead -1 the caption timing checks
        # are inverted and a cue that starts 0.1s after speech is reported as
        # "first cue starts 0.1s after speech starts". It must be rejected as
        # bad input, not silently accepted. The option is validated before the
        # media is read, so a missing file is never opened here.
        r = tool("video-a11y-check", "whatever.mp4", "--lead", "-1")
        self.assertIn("lead", r.stderr.lower(), r.stdout + r.stderr)
        self.assertNotIn("cannot read", r.stderr.lower(), r.stdout + r.stderr)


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

    def test_gradual_fade_is_counted(self):
        # 4 Hz sine sampled at 240 fps: no step between samples reaches 0.10, but every swing does
        series = [0.5 + 0.5 * math.sin(2 * math.pi * 4 * i / 240.0) for i in range(480)]
        self.assertFalse(self.run_series(series, fps=240)["passed"])

    def test_flash_around_the_first_level_is_counted(self):
        # each side of the flash is less than 0.10 away from the picture it starts from, but 0.17 from the other side
        self.assertFalse(self.run_series([0.29] * 60 + [0.21, 0.21, 0.38, 0.38] * 15)["passed"])

    def test_soft_wave_around_the_first_level_is_counted(self):
        series = [0.40 + 0.09 * math.sin(2 * math.pi * 5 * i / 60.0) for i in range(120)]
        self.assertFalse(self.run_series(series, fps=60)["passed"])

    def test_slow_light_changes_and_three_soft_flashes_pass(self):
        three = [0.21 if i % 10 < 5 else 0.38 for i in range(90)]
        wave = [0.40 + 0.09 * math.sin(2 * math.pi * 3 * i / 60.0) for i in range(180)]
        drift = [0.2 + 0.5 * i / 300.0 for i in range(300)]
        fade = [0.5 * max(0.0, 1 - i / 20.0) for i in range(60)]
        weak = [0.29] * 30 + [0.25, 0.25, 0.34, 0.34] * 15  # 0.09 from side to side
        for name, series, fps in (("three", [0.29] * 60 + three, 30), ("wave", wave, 60), ("drift", drift, 30), ("fade", fade, 30), ("weak", weak, 30)):
            # times in whole frames, as the tool uses whole microseconds: seconds as fractions would round
            self.assertTrue(self.run_series(series, fps=1, window=fps)["passed"], name)


class FlashArea(unittest.TestCase):
    """WCAG 2.3.1 limits flashing to 25 % of any 10 degree visual field, which its Note 1 estimates as a
    341 x 256 pixel rectangle anywhere on a 1024 x 768 screen. No media is made: ffmpeg's output is faked."""

    @classmethod
    def setUpClass(cls):
        loader = importlib.machinery.SourceFileLoader("video_a11y_check", str(ROOT / "bin" / "video-a11y-check"))
        cls.cli = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(cls.cli)

    def test_grid_sides_go_from_1_to_1000(self):
        self.assertEqual([self.cli.grid_size(x) for x in ("1x1", "1000x1000")], [(1, 1), (1000, 1000)])
        for bad in ("0x1", "1x0", "1001x1", "1x1001"):
            self.assertRaises(argparse.ArgumentTypeError, self.cli.grid_size, bad)

    def check(self, hot, width=1024, height=768, grid=(32, 18), **stream):
        """2 s at 30 fps where the blocks (column, row) in hot flash 5 times per second over black.
        They flash white, or the gray level given if hot is a dict."""
        levels = hot if isinstance(hot, dict) else dict.fromkeys(hot, 255)
        lit = b"".join(bytes([levels.get((x, y), 0)] * 3) for y in range(grid[1]) for x in range(grid[0])) * 2  # in color, and below it in gray
        raw = b"".join(lit if i // 3 % 2 else bytes(len(lit)) for i in range(60))

        def ffmpeg(cmd, **kw):
            folder = re.search(r"file=([^,]*)/frames\.txt", " ".join(cmd)).group(1)
            for name in ("frames.txt", "ticks.txt"):
                Path(folder, name).write_text("".join("frame:%d pts:%d pts_time:0\nk=1\n" % (i, i * 1000000 // 30) for i in range(60)))
            return types.SimpleNamespace(stdout=io.BytesIO(raw), wait=lambda: 0)
        info = {"streams": [dict(stream, codec_type="video", width=width, height=height, duration="2.0")]}
        with mock.patch.object(self.cli.subprocess, "Popen", side_effect=ffmpeg), mock.patch.object(self.cli.mqa, "sync_option", return_value="-vsync"):
            return self.cli.check_flashes("fake.mp4", info, argparse.Namespace(grid=grid))

    def rect(self, col, row, cols, rows):
        return {(x, y) for x in range(col, col + cols) for y in range(row, row + rows)}

    def averaged(self, left, top, right, bottom, gray, side):
        """Gray level of each square block of `side` pixels when that pixel rectangle is lit over black."""
        def part(lo, hi, block):
            return max(0, min(hi, (block + 1) * side) - max(lo, block * side)) / float(side)
        return {(x, y): int(gray * part(left, right, x) * part(top, bottom, y) + 0.5)
                for x in range(1920 // side) for y in range(1080 // side)}

    def test_blocks_covered_in_part_count(self):
        # 33 % of the 639 x 480 px field, but only 20 whole blocks of 60 px (23 %): the rest of it falls on the edges
        for gray in (255, 96):  # white, and a swing just above 0.10
            r = self.check(self.averaged(40, 40, 679, 200, gray, 60), 1920, 1080)
            self.assertFalse(r["passed"], (gray, r))

    def test_finer_grid_clears_a_small_area(self):
        # 16 % of the field: the default grid rounds it up past 25 %, a finer one does not
        r = self.check(self.averaged(40, 40, 340, 200, 255, 20), 1920, 1080, grid=(96, 54))
        self.assertTrue(r["passed"], r)

    def test_faint_changes_only_count_at_the_edge_of_a_flash(self):
        hot = dict.fromkeys(self.rect(2, 2, 7, 5), 1)           # one gray level of noise around it
        hot.update(dict.fromkeys(self.rect(3, 3, 5, 3), 255))   # 15 blocks of the 64 in a field
        hot.update(dict.fromkeys(self.rect(10, 3, 3, 3), 40))   # below 0.10, same field, not touching it
        r = self.check(hot)
        self.assertTrue(r["passed"], r)

    def test_field_larger_than_the_picture(self):
        self.assertFalse(self.check(self.rect(0, 0, 1, 1), grid=(1, 1))["passed"])
        # 4000 x 400 is 102 px high on the assumed screen, so a field is 10.7 x 45 blocks and only 18 rows exist
        self.assertFalse(self.check(self.rect(5, 0, 10, 18), 4000, 400)["passed"])  # 38 %
        self.assertTrue(self.check(self.rect(5, 0, 6, 18), 4000, 400)["passed"])    # 23 %

    def test_one_full_visual_field_fails_wherever_it_is(self):
        # 11 x 6 blocks of 32 x 42.7 px = 341 x 256 px: the whole field, but only 11 % of the frame
        for col, row in ((0, 0), (10, 7), (21, 12)):
            r = self.check(self.rect(col, row, 11, 6))
            self.assertFalse(r["passed"], (col, row, r))

    def test_less_than_a_quarter_of_the_field_passes(self):
        # 15 blocks of the 64 in a field, alone or repeated further apart than one field
        corners = [self.rect(c, r, 5, 3) for c in (0, 27) for r in (0, 15)]
        self.assertTrue(self.check(corners[0])["passed"])
        self.assertTrue(self.check(set().union(*corners))["passed"])

    def test_field_follows_the_displayed_shape(self):
        hot = self.rect(3, 3, 5, 5)  # 29 % of the field in landscape 16:9, 16 % in portrait 9:16
        wide = self.check(hot, 1920, 1080)
        self.assertFalse(wide["passed"], wide)
        self.assertTrue(self.check(hot, 1080, 1920)["passed"])
        self.assertTrue(self.check(hot, 1920, 1080, side_data_list=[{"rotation": -90}])["passed"])
        anamorphic = self.check(hot, 1440, 1080, sample_aspect_ratio="4:3")
        self.assertEqual(anamorphic["worst_area"], wide["worst_area"])


DETAILS = "docs/how-it-checks.md", "docs/how-it-checks.es.md"


class Docs(unittest.TestCase):
    def read(self, *names):
        return [(n, (ROOT / n).read_text(encoding="utf-8")) for n in names]

    def test_install_command_can_be_pasted(self):
        for name, text in self.read("README.md", "README.es.md"):
            self.assertIn("git clone https://github.com/mateopinto56-go/media-qa.git && cd media-qa\n", text, name)

    def test_dynamic_loudnorm_fallback_is_documented(self):
        for name, text in self.read(*DETAILS, "bin/audio-loudness"):
            self.assertRegex(text, r"dynamic mode|modo dinámico", name)

    def test_flash_sampling_is_documented(self):
        self.assertNotIn("sampling rate", flash.__doc__)  # there is none: every frame is measured
        for name, text in self.read(*DETAILS):
            self.assertRegex(text, r"Every frame is measured|Se miden todos los cuadros", name)
            self.assertRegex(text, r"`--fps`[^.]*(no effect|no hace nada)", name)
        for name, text in self.read(*DETAILS, "lib/flash.py"):
            self.assertRegex(text, r"(?i)interlaced|entrelazado", name)

    def test_full_screen_on_an_ordinary_monitor_is_a_documented_limit(self):
        for name, text in self.read(*DETAILS, "lib/flash.py"):
            self.assertIn("1920 x 1080", text, name)

    def test_false_alarms_from_motion_next_to_a_flash_are_documented(self):
        for name, text in self.read(*DETAILS, "lib/flash.py"):
            self.assertNotIn("same rhythm", text, name)
            self.assertRegex(text, r"camera shake|cámara en mano|other motion next to a flash", name)

    def test_faint_edges_of_bright_flashes_are_a_documented_limit(self):
        for name, text in self.read(*DETAILS, "lib/flash.py"):
            self.assertRegex(text, r"about a sixth|un sexto", name)

    def test_limits_of_the_loudness_check_are_documented(self):
        for name, text in self.read(*DETAILS, "bin/audio-loudness"):
            self.assertRegex(text, r"needs free temporary space for a copy|necesita espacio temporal libre para una copia", name)
        for name, text in self.read(*DETAILS):
            self.assertRegex(text, r"(?i)a cut WAV, CAF, MP3|un WAV, CAF, MP3[^.]* cortado", name)

    def test_minimum_python_is_the_same_everywhere(self):
        found = {re.search(r"Python (3\.\d+)", text).group(1) for _, text in self.read("README.md", "README.es.md", "CONTRIBUTING.md")}
        self.assertEqual(found, {"3.8"})

    def test_readmes_link_to_the_details(self):
        for (name, text), page in zip(self.read("README.md", "README.es.md"), DETAILS):
            self.assertIn("](%s)" % page, text, name)
        for name, text in self.read(*DETAILS):
            self.assertIn("[`lib/flash.py`](../lib/flash.py)", text, name)

    def test_readmes_name_the_sample_file_and_how_to_use_it(self):
        for name, text in self.read("README.md", "README.es.md"):
            line = next(l for l in text.splitlines() if "`examples/" in l)
            sample = re.search(r"`(examples/[^`]*)`", line).group(1)
            self.assertTrue((ROOT / sample).is_file(), "%s: %s" % (name, sample))
            self.assertIn("`--captions`", line, name)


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
        cls.good, cls.late = TMP / "cues-good.srt", TMP / "cues-late.srt"
        cls.good.write_text("1\n00:00:00,100 --> 00:00:02,000\nSpoken words\n")
        cls.late.write_text("1\n00:00:01,500 --> 00:00:01,900\nToo late\n")

    def test_flashing_video_fails(self):
        r = tool("video-a11y-check", self.flashing, "--skip-captions")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr); self.assertIn("FAIL 2.3.1", r.stdout)

    def test_steady_video_passes(self):
        r = tool("video-a11y-check", self.steady, "--json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(json.loads(r.stdout)["passed"])

    def test_steady_video_text_output_has_no_none(self):
        r = tool("video-a11y-check", self.steady, "--skip-captions")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("PASS 2.3.1 no flashing detected", r.stdout)
        self.assertNotIn("None", r.stdout)

    def test_speech_without_captions_fails(self):
        r = tool("video-a11y-check", self.speech, "--skip-flash")
        self.assertEqual(r.returncode, 1); self.assertIn("no captions", r.stdout)

    def test_good_captions_pass(self):
        r = tool("video-a11y-check", self.speech, "--captions", self.good, "--skip-flash")
        self.assertEqual(r.returncode, 0, r.stdout); self.assertNotIn("flashing", r.stdout)

    def test_late_and_partial_captions_fail(self):
        r = tool("video-a11y-check", self.speech, "--captions", self.late, "--skip-flash")
        self.assertEqual(r.returncode, 1); self.assertIn("first cue starts 1.5s after speech starts", r.stdout)

    def test_captions_file_without_cues_is_named(self):
        srt = TMP / "nocues.srt"
        srt.write_text("this file has no timing lines\n")
        r = tool("video-a11y-check", self.speech, "--captions", srt, "--skip-flash")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("no cues in %s" % srt, r.stdout)
        self.assertNotIn("no file", r.stdout)

    def test_captions_that_nobody_would_see_fail(self):
        srt = "1\n00:00:00,100 --> 00:00:02,000\n%s\n"
        for name, data, code, word in (("blank.srt", srt % " ", 1, "no cues in"), ("renamed.vtt", srt % "Words", 1, "not WEBVTT"),
                                       ("comma.vtt", "WEBVTT\n\n" + srt % "Words", 1, "leave out 1 cue(s)"), ("good.vtt", "WEBVTT\n\n" + (srt % "Words").replace(",", "."), 0, "PASS 1.2.2")):
            (TMP / name).write_text(data)
            r = tool("video-a11y-check", self.speech, "--captions", TMP / name, "--skip-flash")
            self.assertEqual(r.returncode, code, name + r.stdout + r.stderr); self.assertIn(word, r.stdout, name)
        (TMP / "windows.srt").write_bytes((srt % "Words").encode("utf-16"))
        self.assertEqual(tool("video-a11y-check", self.speech, "--captions", TMP / "windows.srt", "--skip-flash").returncode, 0)

    def test_sibling_srt_is_found(self):
        d = TMP / "sib"; d.mkdir(exist_ok=True)
        v = d / "clip.mp4"; shutil.copy(self.speech, v)
        (d / "clip.srt").write_text("1\n00:00:00,000 --> 00:00:02,100\nWords\n")
        self.assertEqual(tool("video-a11y-check", v, "--skip-flash").returncode, 0)

    def test_coverage_just_below_threshold_fails(self):
        # Two cues covering (3.498 + 3.498) = 6.996 s of 10 s of speech: 69.96 % coverage,
        # which is below the default 70 % minimum. It must fail even though the rounded
        # 3-decimal value rounds up to 0.7.
        srt = TMP / "coverage.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:03,498\nOne\n\n2\n00:00:06,502 --> 00:00:10,000\nTwo\n")
        r = tool("video-a11y-check", self.speech, "--speech", "0:10", "--captions", srt, "--skip-flash", "--json")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("below 70%", r.stdout)

    def test_silent_video_needs_no_captions(self):
        r = tool("video-a11y-check", self.steady, "--skip-flash", "--json")
        self.assertIn("no speech", json.loads(r.stdout)["checks"][0]["note"])

    def test_min_coverage_must_be_a_fraction(self):
        for bad in ("70", "-0.1", "abc"):
            r = tool("video-a11y-check", self.speech, "--min-coverage", bad, "--skip-flash")
            self.assertEqual(r.returncode, 2, bad + r.stdout + r.stderr)

    def test_lead_takes_inf_but_not_nan(self):
        args = ("video-a11y-check", self.speech, "--captions", self.late, "--skip-flash", "--min-coverage", "0")
        self.assertEqual(tool(*args).returncode, 1)
        for bad in ("nan", "-nan", "-inf", "-1", "abc"):
            with self.subTest(bad=bad):
                r = tool(*args, "--lead=" + bad)
                self.assertEqual(r.returncode, 2, bad + r.stdout + r.stderr)
                self.assertEqual(r.stdout, "", bad)
                self.assertIn("argument --lead: '%s' is not a number >= 0" % bad, r.stderr)
        for good, code in (("0", 1), ("1.6", 0), ("1000", 0), ("inf", 0)):
            self.assertEqual(tool(*args, "--lead", good).returncode, code, good)

    def test_speech_must_be_start_before_end(self):
        for bad in ("abc", "5", "0:01:07", "2:2", "6:1", "-1:2"):
            r = tool("video-a11y-check", self.speech, "--speech", bad, "--captions", self.good, "--skip-flash")
            self.assertEqual(r.returncode, 2, bad + r.stdout + r.stderr)
            self.assertNotIn("Traceback", r.stderr, bad)
        r = tool("video-a11y-check", self.speech, "--speech", "0:2", "--captions", self.good, "--skip-flash")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_grid_and_fps_must_be_positive(self):
        # timeout: --grid 0x0 used to loop forever, so a regression must fail, not hang the suite
        for opt, bad in (("--grid", "32"), ("--grid", "axb"), ("--grid", "0x0"), ("--grid", "32x-1"), ("--grid", "5000x5000"), ("--fps", "0"), ("--fps", "-5")):
            r = tool("video-a11y-check", self.steady, "--skip-captions", opt, bad, timeout=20)
            self.assertEqual(r.returncode, 2, bad + r.stdout + r.stderr)
            self.assertNotIn("Traceback", r.stderr, bad)
        r = tool("video-a11y-check", self.steady, "--skip-captions", "--grid", "16x9", "--fps", "10")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_skipping_every_check_is_usage_error(self):
        r = tool("video-a11y-check", self.steady, "--skip-captions", "--skip-flash")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "")

    def test_unreadable_file_is_error_exit(self):
        bad = TMP / "bad.mp4"; bad.write_text("not a video")
        r = tool("video-a11y-check", bad)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("cannot read", r.stderr)

    def test_missing_video_is_error_exit(self):
        r = tool("video-a11y-check", TMP / "nope.mp4")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)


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

    def test_file_without_audio_is_named(self):
        video = TMP / "silentvideo.mp4"
        ff("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=10:d=1", "-pix_fmt", "yuv420p", video)
        for cmd in (("measure", video), ("check", video)):
            r = tool("audio-loudness", *cmd)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("silentvideo.mp4 has no audio stream", r.stderr)
            self.assertNotIn("does not contain any stream", r.stderr)

    def test_missing_file_is_error_exit(self):
        r = tool("audio-loudness", "measure", TMP / "nope.wav")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("cannot read", r.stderr)

    def piped(self, name, *args, source):
        # cat, and not a file as standard input: this is what a shell pipe gives
        with subprocess.Popen(["cat", str(source)], stdout=subprocess.PIPE) as cat:
            return tool(name, *args, stdin=cat.stdout)

    def test_piped_sound_is_measured_whole(self):
        # loud first and quiet later: whoever reads the start before ffmpeg does, measures only the quiet part
        for ext, codec in (("wav", "pcm_s16le"), ("flac", "flac"), ("mp3", "libmp3lame"), ("aac", "aac")):
            path = TMP / ("piped." + ext)
            ff("-f", "lavfi", "-i", "sine=f=440:d=40,volume=eval=frame:volume='if(lt(t,5),4,0.2)'", "-c:a", codec, path)
            whole = tool("audio-loudness", "measure", path).stdout
            for name in ("-", "/dev/stdin"):
                r = self.piped("audio-loudness", "measure", name, source=path)
                self.assertEqual((r.returncode, r.stdout), (0, whole), "%s %s: %s" % (ext, name, r.stderr))

    def test_piped_clipping_at_the_start_is_not_a_pass(self):
        path = TMP / "clips.aac"
        ff("-f", "lavfi", "-i", "sine=f=440:d=60,volume=eval=frame:volume='if(lt(t,1),12,1)'", "-b:a", "128k", path)
        for name, source in ((path, path), ("-", path), ("/dev/stdin", path)):
            r = self.piped("audio-loudness", "check", name, "--lufs", "-20", "--tolerance", "15", "--max-true-peak", "-1", source=source)
            self.assertEqual(r.returncode, 1, "%s: %s%s" % (name, r.stdout, r.stderr))
            self.assertIn("true peak", r.stdout)

    def test_piped_input_that_must_be_read_twice_is_refused(self):
        voice, out = TMP / "piped-voice.mp3", TMP / "piped-out.wav"
        ff("-i", self.loud, voice)
        for args in (("normalize", "-", out), ("normalize", "file:/dev/stdin", out), ("mix", "-", self.quiet, out), ("mix", self.loud, "/dev/stdin", out)):
            r = self.piped("audio-loudness", *args, source=voice)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("save it to a file", r.stderr)
            self.assertFalse(out.exists())
        clip = TMP / "piped-flash.ts"  # it flashes only at the start, and then goes on long enough to hide it
        ff("-f", "lavfi", "-i", "nullsrc=s=320x240:r=30:d=2,geq=lum='if(lt(mod(N,6),3),16,235)':cb=128:cr=128",
           "-f", "lavfi", "-i", "nullsrc=s=320x240:r=30:d=8,geq=lum='random(1)*20+100':cb=128:cr=128", "-f", "lavfi", "-i", "sine=f=440:d=10",
           "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]", "-map", "2:a", "-c:v", "mpeg2video", "-q:v", "2", "-shortest", clip)
        self.assertEqual(tool("video-a11y-check", clip, "--skip-captions").returncode, 1)
        for args in (("--skip-captions",), ("--skip-flash",)):
            for name in ("-", "/dev/stdin", "file:/dev/stdin", "cache:pipe:0", "async:cache:pipe:0", "async:file:/dev/stdin", "concat:/dev/stdin|%s" % clip):
                r = self.piped("video-a11y-check", name, *args, source=clip)
                self.assertEqual(r.returncode, 2, "%s %s: %s%s" % (name, args, r.stdout, r.stderr))
                self.assertIn("save it to a file", r.stderr)

    def test_latin1_title_is_not_a_crash(self):
        # ffmpeg prints the tag as it is; WAV INFO tags are often Latin-1
        data, title = self.loud.read_bytes(), "Canci\u00f3n\0".encode("latin-1")
        info = b"INFOINAM" + struct.pack("<I", len(title)) + title
        body = data[8:12] + b"LIST" + struct.pack("<I", len(info)) + info + data[12:]
        tagged = TMP / "latin1.wav"
        tagged.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
        self.assertEqual(self.lufs(tagged), self.lufs(self.loud))
        for args in (("audio-loudness", "check", tagged, "--tolerance", "60", "--max-true-peak", "0"),
                     ("audio-loudness", "normalize", tagged, TMP / "latin1-out.wav")):
            r = tool(*args)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = tool("video-a11y-check", tagged)
        self.assertIn("speech found but no captions", r.stdout, r.stderr)

    def test_unwritable_output_is_error_exit(self):
        r = tool("audio-loudness", "normalize", self.quiet, TMP / "nodir" / "out.wav")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("ffmpeg failed", r.stderr)

    def test_negative_tolerance_is_usage_error(self):
        r = tool("audio-loudness", "check", self.loud, "--tolerance", "-1")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "")

    def test_check_limits_take_inf_but_not_nan(self):
        # each command fails on its own: a value that switches the comparison off would turn it into a PASS
        for opt, others, no_limit in (("--lufs", ("--max-true-peak", "0"), 2), ("--tolerance", ("--max-true-peak", "0"), 0),
                                      ("--max-true-peak", ("--tolerance", "99", "--max-true-peak", "-60"), 0)):
            args = ("audio-loudness", "check", self.quiet, *others)
            self.assertEqual(tool(*args).returncode, 1, opt)
            self.assertEqual(tool(*args, opt, "inf").returncode, no_limit, opt)
            for bad in ("nan", "-nan", "-inf", "abc"):
                with self.subTest(opt=opt, bad=bad):
                    r = tool(*args, "%s=%s" % (opt, bad))
                    self.assertEqual(r.returncode, 2, opt + bad + r.stdout + r.stderr)
                    self.assertEqual(r.stdout, "", opt + bad)
                    self.assertIn("argument %s: '%s' is not a" % (opt, bad), r.stderr)
        r = tool("audio-loudness", "check", self.quiet, "--lufs", "-70", "--tolerance", "1000", "--max-true-peak", "100")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_true_peak_limit_is_reported(self):
        r = tool("audio-loudness", "check", self.loud, "--lufs", "-9", "--tolerance", "20", "--max-true-peak", "-40")
        self.assertEqual(r.returncode, 1); self.assertIn("true peak", r.stdout)

    def test_output_that_is_an_input_under_another_name_is_refused(self):
        (TMP / "sub").mkdir(exist_ok=True)
        for cmd in ("normalize", "mix"):
            for kind in ("dotted", "symlink", "hard link"):
                src = TMP / ("own-%s-%s.wav" % (cmd, kind))
                src.write_bytes(self.quiet.read_bytes())
                out = TMP / ("own-%s-%s-out.wav" % (cmd, kind))
                if kind == "dotted": out = "%s/sub/../%s" % (TMP, src.name)
                elif kind == "symlink": out.symlink_to(src)
                else: os.link(src, out)
                inputs = [src] if cmd == "normalize" else [self.loud, src]
                with self.subTest(cmd=cmd, kind=kind):
                    r = tool("audio-loudness", cmd, *inputs, out)
                    self.assertEqual(src.read_bytes(), self.quiet.read_bytes(), "the source was overwritten")
                    self.assertEqual(r.returncode, 2, r.stdout); self.assertIn("same file", r.stderr)

    def own_folder(self):
        """A folder with own.wav, a link and a hard link to it, and other.wav; and the arguments for each place own.wav can take."""
        here = Path(tempfile.mkdtemp(dir=TMP)).resolve()
        (here / "sub").mkdir()
        for name in ("own.wav", "other.wav"):
            (here / name).write_bytes(self.quiet.read_bytes())
        (here / "link.wav").symlink_to("own.wav"); os.link(here / "own.wav", here / "hard.wav")
        return here, lambda src: (("normalize", src), ("mix", src, "other.wav"), ("mix", "other.wav", src))

    def assert_refused(self, here, args, message, **kw):
        with self.subTest(args=args):
            r = tool("audio-loudness", *args, cwd=here, **kw)
            left = (here / "own.wav").read_bytes()
            (here / "own.wav").write_bytes(self.quiet.read_bytes())
            self.assertEqual(left, self.quiet.read_bytes(), "the source was overwritten")
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr); self.assertIn(message, r.stderr)

    def test_output_that_is_an_input_is_refused_however_it_is_written(self):
        here, places = self.own_folder()
        names = ["own.wav", "./own.wav", "%s/own.wav" % here, "sub/../own.wav", "link.wav", "hard.wav"]
        if (here / "OWN.WAV").exists():  # macOS and Windows
            names.append("OWN.WAV")
        for out in names + ["file:" + n for n in names]:
            for src in ("own.wav", "file:own.wav"):
                for args in places(src):
                    self.assert_refused(here, args + (out,), "same file")

    @unittest.skipUnless(os.path.exists("/dev/stdin"), "no /dev/stdin")
    def test_output_that_is_the_standard_input_is_refused(self):
        here, places = self.own_folder()
        for name in ("-", "/dev/stdin", "/dev/fd/0", "/dev/fd/00"):
            if name != "-" and not os.path.exists(name): continue  # Linux does not take /dev/fd/00
            for args in places(name):
                with open(here / "own.wav", "rb") as source:
                    self.assert_refused(here, args + ("own.wav",), "same file", stdin=source)

    @unittest.skipUnless(os.path.exists("/dev/stdin"), "no /dev/stdin")
    def test_a_file_as_standard_input_can_be_read_again(self):
        # < voice.wav is a file and not a pipe: every program that opens it gets it from the start
        here, _ = self.own_folder()
        for src, out in (("own.wav", "by-name.wav"), ("/dev/stdin", "by-stdin.wav")):
            with open(here / "own.wav", "rb") as source:
                r = tool("audio-loudness", "normalize", src, out, cwd=here, stdin=source)
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((here / "by-stdin.wav").read_bytes(), (here / "by-name.wav").read_bytes())

    def test_network_addresses_are_not_local_files(self):
        for scheme in ("http", "https", "rtmp", "rtmps", "udp", "icecast", "srtp", "sctp", "rist", "gopher", "gophers", "udplite", "dtls", "amqp"):
            with self.subTest(scheme=scheme):
                self.assertEqual(mqa.local_file(scheme + "://127.0.0.1:9/x.mp3"), "")

    def test_nothing_is_written_if_the_name_does_not_say_which_file_it_is(self):
        here, places = self.own_folder()
        for src in ("async:own.wav", "async:file:own.wav", "async:/%s/own.wav" % here, "cache:own.wav", "concat:own.wav|other.wav",
                    "subfile,,start,0,end,0,,:own.wav", "file,blocksize,512:own.wav", "file,,blocksize,512,,:own.wav"):
            for args in places(src):
                self.assert_refused(here, args + ("own.wav",), "cannot tell")
        for out in ("crypto:own.wav", "md5:own.wav", "tee:own.wav", "file,blocksize,512:own.wav", "file,,blocksize,512,,:own.wav"):
            for args in places("own.wav"):
                self.assert_refused(here, args + (out,), "cannot tell")

    def test_outputs_that_are_not_an_input_are_still_written(self):
        here, _ = self.own_folder()
        for src, out in (("own.wav", "file:new.wav"), ("file:own.wav", "./12:30, take:2.wav"), ("own.wav", "other.wav"), ("concat:own.wav|other.wav", "joined.wav")):
            r = tool("audio-loudness", "normalize", src, out, cwd=here)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertLess(abs(self.lufs(here / out.replace("file:", "")) + 14), 1.0)

    @unittest.skipUnless(os.name == "posix", "Windows does not allow these names")
    def test_plain_names_with_a_comma_and_a_colon_are_not_prefixes(self):
        here, places = self.own_folder()
        for name in ("2026-12-22,10:30.wav", "take,12:30.wav", "Hello, a: b.wav"):
            for args in places("own.wav"):  # as a new output
                r = tool("audio-loudness", *args, name, cwd=here)
                with self.subTest(args=args, out=name):
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertTrue((here / name).exists())
            (here / name).write_bytes(self.quiet.read_bytes())
            for args in places(name):  # as an input, over a file that is not one
                (here / "old.wav").write_bytes(b"old")
                r = tool("audio-loudness", *args, "old.wav", cwd=here)
                with self.subTest(args=args):
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertGreater((here / "old.wav").stat().st_size, 1000)
                self.assert_refused_over_itself(here, args, name)

    def assert_refused_over_itself(self, here, args, name):
        r = tool("audio-loudness", *args, name, cwd=here)
        with self.subTest(args=args, out=name):
            self.assertEqual(r.returncode, 2, r.stdout); self.assertIn("same file", r.stderr)
            self.assertEqual((here / name).read_bytes(), self.quiet.read_bytes())

    def test_the_sample_rate_of_the_voice_is_kept(self):
        voice, out = TMP / "44100.wav", TMP / "rate.wav"  # not 48000, which is what the program uses when it cannot tell
        ff("-f", "lavfi", "-i", "sine=d=2:r=44100", voice)
        for args in (("normalize", voice, out), ("mix", voice, self.quiet, out)):
            with self.subTest(args[0]):
                r = tool("audio-loudness", *args); self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(mqa.probe(str(out))["streams"][0]["sample_rate"], "44100")

    def check_cut(self, path):
        return tool("audio-loudness", "check", path, "--lufs", "-23", "--tolerance", "3")

    def test_check_of_a_truncated_file_is_not_a_pass(self):
        # quiet for 5 s, then too loud for 1 s: the half that is left would pass
        sound = ("-f", "lavfi", "-i", "aevalsrc='if(lt(t,5),0.1,0.9)*sin(2*PI*440*t)':s=48000:d=6")
        picture = ("-f", "lavfi", "-i", "testsrc=s=64x64:r=10:d=11")
        for name, args in (("cut.m4a", (*sound, "-c:a", "aac", "-movflags", "+faststart")), ("cut.mka", (*sound, "-c:a", "aac")),
                           ("cut.flac", sound), ("cut.aiff", sound),
                           ("late.mkv", (*picture, "-itsoffset", "5", *sound, "-c:v", "mpeg4", "-q:v", "9", "-c:a", "pcm_s16le"))):
            with self.subTest(name=name):
                whole, half = TMP / name, TMP / ("half-" + name)
                ff(*args, whole)
                data = whole.read_bytes()
                half.write_bytes(data[:len(data) * (7 if name == "late.mkv" else 5) // 10])
                self.assertEqual(self.check_cut(whole).returncode, 1)
                r = self.check_cut(half)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("decoded only", r.stderr); self.assertEqual(r.stdout, "")

    def test_check_of_a_truncated_matroska_that_only_declares_its_whole_length(self):
        whole, half = TMP / "no-tag.mka", TMP / "half-no-tag.mka"
        ff("-f", "lavfi", "-i", "sine=d=6", "-c:a", "aac", whole)
        data = whole.read_bytes()
        self.assertEqual(data.count(b"DURATION"), 1)
        data = data.replace(b"DURATION", b"SOMETHIN")
        whole.write_bytes(data); half.write_bytes(data[:len(data) // 2])
        self.assertIsNone(mqa.tag_end(mqa.probe(str(whole))["streams"][0]))
        for path, code in ((whole, 0), (half, 2)):
            r = tool("audio-loudness", "check", path, "--tolerance", "60")
            self.assertEqual(r.returncode, code, path.name + r.stdout + r.stderr)

    def test_check_accepts_whole_files_whatever_they_declare(self):
        whole = {name: TMP / name for name in ("gap.mka", "last-gap.mka", "short.m4a", "short.mka", "short.aiff", "blocks.mka", "longer.mp4", "late.mp4", "two.m4a", "source.flac", "copied.flac")}
        ff("-f", "lavfi", "-i", "sine=d=6", "-af", "asetpts='PTS+gt(T,2)*5/TB'", "-c:a", "aac", whole["gap.mka"])
        ff("-f", "lavfi", "-i", "sine=d=6", "-af", "asetpts='PTS+gt(T,5)*5/TB'", "-c:a", "aac", whole["last-gap.mka"])
        for name in ("short.m4a", "short.mka", "short.aiff"):
            ff("-f", "lavfi", "-i", "sine=d=2", whole[name])
        ff("-f", "lavfi", "-i", "sine=d=8:r=48000", "-c:a", "tta", whole["blocks.mka"])  # blocks of 1 s
        ff("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=10:d=9", "-i", self.loud, "-c:v", "mpeg4", "-c:a", "aac", whole["longer.mp4"])
        ff("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=10:d=9", "-itsoffset", "4", "-i", self.loud, "-c:v", "mpeg4", "-c:a", "aac", whole["late.mp4"])
        ff("-f", "lavfi", "-i", "sine=d=8", "-f", "lavfi", "-i", "sine=d=2", "-map", "0", "-map", "1", "-c:a", "aac", whole["two.m4a"])
        ff("-f", "lavfi", "-i", "sine=d=10", whole["source.flac"])
        ff("-i", whole["source.flac"], "-t", "4", "-c", "copy", whole["copied.flac"])  # its header still says 10 s
        for name, path in whole.items():
            r = tool("audio-loudness", "check", path, "--tolerance", "30")
            self.assertEqual(r.returncode, 0, name + r.stdout + r.stderr)

    def test_a_name_that_starts_with_a_dash_is_a_file(self):
        here = Path(tempfile.mkdtemp(dir=TMP))
        (here / "-odd.wav").write_bytes(self.quiet.read_bytes())
        for args in (("measure", "--", "-odd.wav"), ("check", "--tolerance", "60", "--", "-odd.wav"), ("normalize", "--", "-odd.wav", "out.wav")):
            r = tool("audio-loudness", *args, cwd=here)
            with self.subTest(args=args):
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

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

    def test_mix_reaches_the_target(self):
        out = TMP / "mix.wav"
        r = tool("audio-loudness", "mix", self.loud, self.quiet, out, "--lufs", "-16")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(abs(self.lufs(out) + 16), 1.5)

    def test_mix_ends_with_the_voice_unless_the_full_music_is_asked_for(self):
        short, long, out = TMP / "short.wav", TMP / "long.wav", TMP / "mixlen.wav"
        ff("-f", "lavfi", "-i", "sine=d=3:r=48000", short)
        ff("-f", "lavfi", "-i", "sine=f=300:d=10:r=48000", long)
        for voice, music, option, seconds in ((short, long, (), 3), (short, long, ("--full-music",), 10),
                                              (long, short, (), 10), (long, short, ("--full-music",), 10)):
            r = tool("audio-loudness", "mix", voice, music, out, *option)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertAlmostEqual(mqa.duration(mqa.probe(str(out))), seconds, delta=0.05)

    def test_mix_keeps_the_end_of_the_music_and_gives_the_same_every_time(self):
        # sidechaincompress stops when one input ends and drops what it holds of the other. With ffmpeg 7.1, music in large blocks
        # that ends long before the voice loses its end in about half of the runs, so 12 runs do not miss it.
        voice, music, out = TMP / "end-voice.wav", TMP / "end-music.flac", TMP / "end-out.wav"
        ff("-f", "lavfi", "-i", "sine=f=440:d=10:r=48000", voice)
        ff("-f", "lavfi", "-i", "sine=f=6000:d=3:r=48000,volume=6dB", "-ac", "2", "-frame_size", "65535", music)
        for option in ((), ("--full-music",)):
            with self.subTest(option=option):
                peaks, results = [], set()
                for _ in range(12):
                    r = tool("audio-loudness", "mix", voice, music, out, *option)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    results.add(out.read_bytes())
                    peaks.append(self.peak(out, "highpass=f=4000:p=2,highpass=f=4000:p=2,atrim=2.9:2.98"))
                self.assertGreater(min(peaks), -40, peaks)
                self.assertEqual(len(results), 1)
                self.assertEqual(mqa.probe(str(out))["streams"][0]["channels"], 2)

    def peak(self, path, af):
        r = subprocess.run(["ffmpeg", "-nostdin", "-i", str(path), "-af", af + ",volumedetect", "-f", "null", "-"], capture_output=True, text=True)
        return float(re.search(r"max_volume: (-?[\d.]+)", r.stderr).group(1))

    def test_music_stays_ducked_under_the_voice_and_comes_back_after_it(self):
        voice, music, out = TMP / "duck-voice.wav", TMP / "duck-music.wav", TMP / "duck.wav"
        ff("-f", "lavfi", "-i", "sine=f=440:d=4:r=48000,volume=12dB", voice)
        ff("-f", "lavfi", "-i", "sine=f=6000:d=10:r=48000,volume=6dB", music)
        self.assertEqual(tool("audio-loudness", "mix", voice, music, out, "--full-music").returncode, 0)
        only_music = "highpass=f=4000:p=2,highpass=f=4000:p=2,"
        self.assertGreater(self.peak(out, only_music + "atrim=7:9"), self.peak(out, only_music + "atrim=1:3") + 15)  # 25 dB with the compressor, 7 without it

    def test_44100_hz_input_can_be_written_as_opus(self):
        # Opus has no 44100 Hz. The 15 kHz tone would not survive a rate that is too low.
        src, out = TMP / "cd.wav", TMP / "cd.opus"
        ff("-f", "lavfi", "-i", "sine=f=15000:d=5:r=44100", src)
        for args in (("normalize", src), ("mix", src, src)):
            r = tool("audio-loudness", *args, out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertGreater(self.peak(out, "highpass=f=12000"), -30, args[0])

    def test_missed_target_is_reported(self):
        # quiet sound with short loud peaks: the true-peak limit does not leave room for the gain
        src, out = TMP / "peaky.wav", TMP / "peaky-out.wav"
        ff("-f", "lavfi", "-i", "aevalsrc='(if(lt(mod(t,10),5),0.05,0.012)+if(lt(mod(t,5),0.01),0.6,0))*sin(2*PI*440*t)':s=48000:d=40", src)
        r = tool("audio-loudness", "normalize", src, out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(tool("audio-loudness", "check", out, "--max-true-peak", "0").returncode, 1)
        said = float(re.search(r"warning: the output measures (-?[\d.]+) LUFS, not the -14\.0 asked for", r.stderr).group(1))
        self.assertAlmostEqual(said, self.lufs(out), delta=0.1)

    def test_reached_target_has_no_warning(self):
        for args in (("normalize", self.quiet), ("mix", self.loud, self.quiet)):
            r = tool("audio-loudness", *args, TMP / "reached.wav")
            self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_check_still_applies_the_true_peak_limit_without_loudness(self):
        # Shorter than the 400 ms gating block, so there is no integrated
        # loudness, but the burst has a finite true peak that is over the limit.
        burst = TMP / "burst.wav"
        ff("-f", "lavfi", "-i", "sine=f=440:d=0.2", "-ar", "48000", burst)
        r = tool("audio-loudness", "check", burst, "--max-true-peak", "-40")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("silent (no measurable loudness)", r.stdout)
        self.assertIn("true peak", r.stdout)
        self.assertIn("-40.0", r.stdout)
        self.assertNotIn("-inf", r.stdout)

    def test_without_a_loudness_limit_a_short_sound_is_checked_by_its_peak(self):
        burst = TMP / "short.wav"
        ff("-f", "lavfi", "-i", "sine=f=440:d=0.2", "-ar", "48000", burst)
        for peak, code in (("-1", 0), ("-40", 1)):
            r = tool("audio-loudness", "check", burst, "--tolerance", "inf", "--max-true-peak", peak)
            self.assertEqual(r.returncode, code, r.stdout + r.stderr)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class BadInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tone = TMP / "tone.wav"
        ff("-f", "lavfi", "-i", "sine=f=440:d=1", cls.tone)

    def test_missing_captions_file_is_error_exit(self):
        r = tool("video-a11y-check", self.tone, "--captions", TMP / "nope.srt")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("cannot read", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_audio_only_with_captions_skipped_is_not_a_pass(self):
        r = tool("video-a11y-check", self.tone, "--skip-captions")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("nothing to check", r.stderr)

@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class UnknownDuration(unittest.TestCase):
    def live(self, name, source):
        # A live-muxed WebM (what browser recorders write) has no duration in its header.
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", source, "-t", "3", "-c:a", "libopus",
                            "-f", "webm", "-live", "1", "-"], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        path = TMP / name
        path.write_bytes(r.stdout)
        self.assertEqual(mqa.duration(mqa.probe(str(path))), 0)
        return path

    def test_audio_without_duration_is_not_a_pass(self):
        r = tool("video-a11y-check", self.live("live.webm", "sine=d=3"), "--skip-flash")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("speech found", r.stdout)

    def test_silence_without_duration_still_passes(self):
        r = tool("video-a11y-check", self.live("silent.webm", "anullsrc=r=48000:cl=mono"), "--skip-flash")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class AudioSpan(unittest.TestCase):
    """The picture lasts 10 s; only the part with sound can hold speech."""

    def check(self, name, cues, *audio):
        video, srt = TMP / name, TMP / (name + ".srt")
        ff("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=10:d=10", *audio, "-c:v", "mpeg4", "-c:a", "aac", video)
        srt.write_text("1\n00:00:%s,000 --> 00:00:%s,000\nWords\n" % cues)
        return self.captions(video, srt)

    def captions(self, video, srt):
        r = tool("video-a11y-check", video, "--captions", srt, "--skip-flash", "--json")
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return json.loads(r.stdout)["checks"][0]

    def test_picture_after_the_sound_is_not_speech(self):
        for ext in ("mp4", "mov", "mkv"):
            res = self.check("short-audio." + ext, ("00", "04"), "-f", "lavfi", "-i", "sine=d=4")
            self.assertTrue(res["passed"], res)
            self.assertAlmostEqual(res["speech_seconds"], 4, delta=0.1)

    def test_picture_before_the_sound_is_not_speech(self):
        res = self.check("late-audio.mp4", ("05", "10"), "-itsoffset", "5", "-f", "lavfi", "-i", "sine=d=5")
        self.assertTrue(res["passed"], res)
        self.assertAlmostEqual(res["speech_seconds"], 5, delta=0.1)

    def test_sound_or_picture_that_starts_late_in_matroska(self):
        picture, sound = ("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=10:d=%d"), ("-f", "lavfi", "-i", "sine=d=%d")
        srt = TMP / "late.srt"
        srt.write_text("1\n00:00:08,000 --> 00:00:10,000\nWords\n")
        for name, codecs in (("late-sound.mkv", ("-c:v", "mpeg4", "-c:a", "aac")), ("late-sound.webm", ("-c:v", "libvpx", "-c:a", "libopus"))):
            video = TMP / name
            ff(*picture[:3], picture[3] % 14, "-itsoffset", "8", *sound[:3], sound[3] % 2, *codecs, video)
            with self.subTest(name=name):
                r = tool("audio-loudness", "check", video, "--tolerance", "60")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                res = self.captions(video, srt)
                self.assertTrue(res["passed"], res)
                self.assertAlmostEqual(res["speech_seconds"], 2, delta=0.1)
        video = TMP / "late-picture.mkv"
        ff("-itsoffset", "8", *picture[:3], picture[3] % 4, *sound[:3], sound[3] % 14, "-c:v", "mpeg4", "-c:a", "aac", video)
        r = tool("video-a11y-check", video, "--skip-captions")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_speech_without_cues_still_fails(self):
        for name, cues, seconds in (("half.mp4", ("00", "02"), 8), ("over-the-silent-part.mp4", ("01", "10"), 2)):
            res = self.check(name, cues, "-f", "lavfi", "-i", "sine=d=%d" % seconds)
            self.assertFalse(res["passed"], res)

    def test_sound_beyond_its_declared_end_counts(self):
        video = TMP / "declares-less.mp4"
        ff("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=10:d=10", "-f", "lavfi", "-i", "sine=d=4", "-c:v", "mpeg4", "-c:a", "aac", video)
        info = mqa.probe(str(video))
        next(s for s in info["streams"] if s["codec_type"] == "audio")["duration"] = "1.0"
        self.assertAlmostEqual(mqa.speech_ranges(str(video), info)[-1][1], 4, delta=0.1)

    def test_longest_audio_stream_sets_the_end(self):
        res = self.check("two-audios.mp4", ("00", "04"), "-f", "lavfi", "-i", "sine=d=4", "-f", "lavfi", "-i", "sine=d=9", "-map", "0", "-map", "1", "-map", "2")
        self.assertFalse(res["passed"], res)

    def test_sound_lost_in_a_damaged_file_still_counts(self):
        whole, half, srt = TMP / "sound.mp4", TMP / "cut-sound.mp4", TMP / "cut-sound.srt"
        ff("-f", "lavfi", "-i", "testsrc=s=64x64:r=10:d=10", "-f", "lavfi", "-i", "sine=d=10", "-c:v", "mpeg4", "-q:v", "2", "-c:a", "aac", "-movflags", "+faststart", whole)
        data = whole.read_bytes()
        half.write_bytes(data[:len(data) // 2])
        srt.write_text("1\n00:00:00,000 --> 00:00:05,000\nWords\n")
        res = self.captions(half, srt)
        self.assertFalse(res["passed"], res)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class FlashSampling(unittest.TestCase):
    """The verdict must come from every picture of the file: sampling fewer can turn a flash into a still picture."""

    def video(self, name, rate, hz, seconds=2, *args):
        """Full-frame black and white square wave of hz flashes per second; hz 0 is plain gray."""
        lum = "if(lt(mod(floor(N*%d/%d),2),1),0,255)" % (2 * hz, rate) if hz else "128"
        ff("-f", "lavfi", "-i", "color=c=black:s=64x64:r=%d:d=%s,geq=lum='%s':cb=128:cr=128" % (rate, seconds, lum),
           "-c:v", "mpeg4", "-q:v", "2", *args, TMP / name)
        return TMP / name

    def check(self, video, code, *args):
        r = tool("video-a11y-check", video, "--skip-captions", *args)
        self.assertEqual(r.returncode, code, "%s %s\n%s%s" % (video.name, args, r.stdout, r.stderr))
        return r

    def test_low_fps_never_hides_a_flash(self):
        for hz in (5, 15):
            video = self.video("flash%d.mp4" % hz, 30, hz)
            for fps in (1, 5, 6, 8, 10, 15, 30):
                self.check(video, 1, "--fps", fps)

    def test_a_video_of_one_picture_per_second_is_whole(self):
        self.check(self.video("slow.mp4", 1, 0, 3), 0)  # its last picture lasts a second: vstack forgets it up to ffmpeg 7.1

    def test_default_sees_flashes_of_50_and_60_fps_video(self):
        for rate in (50, 60):
            self.check(self.video("fast%d.mp4" % rate, rate, rate // 2), 1)

    def test_flash_in_the_fast_part_of_a_variable_rate_video(self):
        # five seconds at 1 picture per second, then one at 60: the average rate says 11 pictures per second
        video = TMP / "vfr.mkv"
        ff("-f", "lavfi", "-i", "color=c=black:s=64x64:r=60:d=6,geq=lum='if(gte(T,5)*mod(N,2),255,0)':cb=128:cr=128,"
           "select='gte(t,5)+not(mod(n,60))'", "-c:v", "mpeg4", "-q:v", "2", *PASSTHROUGH, video)
        self.check(video, 1)
        self.check(video, 1, "--fps", 11)

    def test_flash_around_the_first_gray(self):
        # two seconds of still gray, then the whole picture between 0.21 and 0.38 of luminance, 7.5 times per second
        video = TMP / "around.mkv"
        ff("-f", "lavfi", "-i", "color=c=gray:s=160x90:r=30:d=4,geq=lum='if(lt(T,2),143,if(lt(mod(N,4),2),124,158))':cb=128:cr=128", "-c:v", "ffv1", video)
        self.check(video, 1)

    def test_flash_just_over_the_threshold(self):
        # black and green 105 of 255, a change of 0.101: two levels lost on the way to RGB would hide it, and in gray it is 0.04
        video = TMP / "just-over.mkv"
        ff("-f", "lavfi", "-i", "color=c=black:s=64x64:r=30:d=2", "-f", "lavfi", "-i", "color=c=0x006900:s=64x64:r=30:d=2",
           "-filter_complex", "[0][1]blend=all_expr='if(lt(mod(N,4),2),A,B)',format=yuv420p", "-c:v", "ffv1", video)
        self.check(video, 1)

    def test_large_video_without_a_color_matrix(self):
        # black and a red that is 0.109 in BT.709 and 0.089 in BT.601: players read large videos as the first, small ones as the second
        for size, tag, code in (("1280x720", "unknown", 1), ("640x360", "unknown", 0), ("1280x720", "smpte170m", 0), ("640x360", "bt709", 1)):
            video = TMP / ("matrix-%s-%s.mkv" % (size, tag))
            ff("-f", "lavfi", "-i", "color=c=black:s=16x16:r=30:d=2,geq=lum='if(lt(mod(N,4),2),16,50)':cb='if(lt(mod(N,4),2),128,109)':cr='if(lt(mod(N,4),2),128,211)',"
               "scale=%s:flags=neighbor,setparams=colorspace=%s" % (size, tag), "-colorspace", tag, "-c:v", "ffv1", video)  # ffmpeg 5.1 takes the tag from the option only
            self.check(video, code)

    def test_flash_between_two_colors(self):
        # seen in RGB and stored without loss, so that each picture has the color written here
        def video(name, one, other):
            ff("-f", "lavfi", "-i", "color=c=%s:s=64x64:r=30:d=2" % one, "-f", "lavfi", "-i", "color=c=%s:s=64x64:r=30:d=2" % other,
               "-filter_complex", "[0]format=gbrp[a];[1]format=gbrp[b];[a][b]blend=all_expr='if(lt(mod(N,4),2),A,B)'", "-c:v", "ffv1", TMP / name)
            return TMP / name
        for n, (one, other, code) in enumerate((
                ("0x000000", "0xff0000", 1), ("0x000000", "0x800080", 0), ("0x000000", "0xb000b0", 1), ("0x000000", "0x007800", 1),
                ("0x00ff00", "0x969696", 1), ("0x000000", "0x0000ff", 0),  # blue on black changes luminance by 0.07 only
                ("0xff0000", "0x808080", 1), ("0x00c800", "0xacacac", 1))):  # the same luminance, seen in gray
            self.check(video("colors%d.mkv" % n, one, other), code)

    def test_three_flashes_per_second_pass_at_any_rate(self):
        for rate in (24, 30, 60):
            self.check(self.video("three%d.mkv" % rate, rate, 3, 3), 0)

    def test_picture_size_that_changes_halfway(self):
        for name, hz, code in (("calm", 0, 0), ("flash", 5, 1)):
            whole = TMP / ("sizes-%s.ts" % name)
            whole.write_bytes(self.video("small-%s.ts" % name, 30, 0).read_bytes()
                              + self.video("large-%s.ts" % name, 30, hz, 2, "-vf", "scale=128:96", "-output_ts_offset", "2").read_bytes())
            r = self.check(whole, code, "--json")
            self.assertEqual(json.loads(r.stdout)["checks"][0]["frames"], 120)

    def test_every_name_that_ffmpeg_opens_from_this_folder(self):
        # image sequences, file: and concat: worked in v0.1.0; none of them is the name of a file that exists
        here = Path(tempfile.mkdtemp(dir=TMP))
        for name, hz, code in (("calm", 0, 0), ("flash", 5, 1)):
            clip = self.video(str(here / (name + ".ts")), 30, hz)
            ff("-i", clip, here / (name + "%03d.png"))
            for source in (name + "%03d.png", here / (name + "%03d.png"), "file:" + name + ".ts", "concat:%s.ts|%s.ts" % (name, name), name + ".ts"):
                r = tool("video-a11y-check", source, "--skip-captions", cwd=here)
                self.assertEqual(r.returncode, code, "%s: %s%s" % (source, r.stdout, r.stderr))

    @unittest.skipUnless(os.name == "posix", "Windows does not allow these names")
    def test_temporary_folder_with_signs_that_filters_use(self):
        odd = TMP / "a:b'c,d[e];f\\g=h %d \u00e9"
        odd.mkdir()
        r = tool("video-a11y-check", self.video("odd-tmp.mp4", 30, 5), "--skip-captions", env=dict(os.environ, TMPDIR=str(odd)))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_still_picture_at_the_end_is_not_a_truncated_file(self):
        video = TMP / "still-end.mp4"
        ff("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=10:d=6", "-vf", "select='lt(t,1)+eq(n,50)'", "-c:v", "mpeg4", *PASSTHROUGH, video)
        self.check(video, 0)


@unittest.skipUnless(HAVE_FFMPEG and os.name == "posix", "ffmpeg not installed or no sh")
class PreviousOutput(unittest.TestCase):
    """If the output cannot be written, the file that was there is still there."""
    def setUp(self):
        self.here = Path(tempfile.mkdtemp(dir=TMP))
        self.temp = self.here / "temp"
        self.temp.mkdir()
        ff("-f", "lavfi", "-i", "sine=d=2", self.here / "voice.wav")
        self.out = self.here / "out.wav"
        self.out.write_bytes(b"previous")

    def env(self, then):
        """An ffmpeg that measures, but empties the output and then does what it is told, as the real one when it fails."""
        return fake_ffmpeg('for last; do :; done\n[ "$last" = - ] && exec %s "$@"\n%s\n' % (shutil.which("ffmpeg"), then), TMPDIR=str(self.temp))

    def test_a_failure_keeps_it(self):
        for args in (("normalize", "voice.wav"), ("mix", "voice.wav", "voice.wav")):
            for out in ("out.wav", "file:out.wav"):
                with self.subTest(args=args, out=out):
                    self.out.write_bytes(b"previous")
                    r = tool("audio-loudness", *args, out, cwd=self.here, env=self.env(': > "${last#file:}"; exit 1'))
                    self.assertEqual(r.returncode, 2, r.stdout + r.stderr); self.assertIn("ffmpeg failed", r.stderr)
                    self.assertEqual(self.out.read_bytes(), b"previous")

    def test_a_failure_before_ffmpeg_opens_it_does_not_touch_it(self):
        os.utime(self.out, (1, 1))
        self.assertEqual(tool("audio-loudness", "normalize", "voice.wav", "out.wav", cwd=self.here, env=self.env("exit 1")).returncode, 2)
        self.assertEqual(self.out.stat().st_mtime, 1)

    # to run the program with a slow or a broken way to put the output back
    PATCHED = """
import runpy, shutil, sys, time
real, sys.argv = shutil.copyfile, sys.argv[1:]
def copy(src, dst):
    if dst == "out.wav":
        open(dst, "wb").close()
        %s
    return real(src, dst)
shutil.copyfile = copy
runpy.run_path(sys.argv[0], run_name="__main__")
"""

    def test_a_second_signal_does_not_stop_it_from_being_put_back(self):
        for first, second in ((signal.SIGHUP, signal.SIGHUP), (signal.SIGTERM, signal.SIGINT), (signal.SIGINT, signal.SIGINT)):
            with self.subTest(first=first, second=second):
                self.out.write_bytes(b"previous")
                self.stopped(first, second, start=("-c", self.PATCHED % "time.sleep(1)"))
                self.assertEqual(self.out.read_bytes(), b"previous")
                self.assertEqual(list(self.temp.iterdir()), [])

    def test_the_copy_is_kept_if_it_cannot_be_put_back(self):
        r = subprocess.run([sys.executable, "-c", self.PATCHED % "raise OSError(28, 'No space left on device')", str(ROOT / "bin" / "audio-loudness"),
                            "normalize", "voice.wav", "out.wav"], cwd=self.here, env=self.env(': > "$last"; exit 1'), capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        copies = [p for p in self.temp.rglob("*") if p.is_file()]
        self.assertEqual([p.read_bytes() for p in copies], [b"previous"])
        self.assertIn(str(copies[0]), r.stderr)

    def test_a_signal_while_the_result_is_measured_keeps_it(self):
        # the real ffmpeg, except that it waits when it is asked to measure the output
        env = fake_ffmpeg('case "$*" in *"-i out.wav"*) : > measuring; exec sleep 20;; esac\nexec %s "$@"\n' % shutil.which("ffmpeg"), TMPDIR=str(self.temp))
        with subprocess.Popen([sys.executable, str(ROOT / "bin" / "audio-loudness"), "normalize", "voice.wav", "out.wav"], cwd=self.here, env=env) as p:
            end = time.time() + 60
            while not (self.here / "measuring").exists() and time.time() < end:
                time.sleep(0.05)
            p.send_signal(signal.SIGTERM)
        self.assertEqual(p.returncode, 128 + signal.SIGTERM)
        self.assertEqual(self.out.read_bytes(), b"previous")
        self.assertEqual(list(self.temp.iterdir()), [])

    def stopped(self, *signals, start=(), **kw):
        kw.setdefault("preexec_fn", lambda: [signal.signal(s, signal.SIG_DFL) for s in (signal.SIGINT, signal.SIGHUP)])  # a job in the background ignores them
        with subprocess.Popen([sys.executable, *start, str(ROOT / "bin" / "audio-loudness"), "normalize", "voice.wav", "out.wav"], cwd=self.here,
                              env=self.env(': > "$last"; exec sleep 20'), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw) as p:
            end = time.time() + 15
            while self.out.stat().st_size and time.time() < end:
                time.sleep(0.05)
            self.assertEqual(self.out.stat().st_size, 0)
            for s in signals:
                p.send_signal(s)
                time.sleep(0.3)
        return p.returncode

    def test_a_signal_keeps_it(self):
        for name in ("SIGTERM", "SIGHUP"):
            with self.subTest(name=name):
                self.out.write_bytes(b"previous")
                self.assertEqual(self.stopped(getattr(signal, name)), 128 + getattr(signal, name))
                self.assertEqual(self.out.read_bytes(), b"previous")
                self.assertEqual(list(self.temp.iterdir()), [])

    def test_nohup_is_respected(self):
        code = self.stopped(signal.SIGHUP, signal.SIGTERM, preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN))
        self.assertEqual(code, 128 + signal.SIGTERM)

    def test_no_temporary_folder_writes_nothing(self):
        # what tempfile does if it cannot write in any of the usual folders
        code = ("import runpy, sys, tempfile; tempfile.tempdir = '/does/not/exist'; sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')")
        r = subprocess.run([sys.executable, "-c", code, str(ROOT / "bin" / "audio-loudness"), "normalize", "voice.wav", "out.wav"], cwd=self.here,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("cannot keep a copy of out.wav", r.stderr); self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(self.out.read_bytes(), b"previous")

    def test_no_room_for_the_copy_writes_nothing(self):
        loader = importlib.machinery.SourceFileLoader("audio_loudness", str(ROOT / "bin" / "audio-loudness"))
        cli = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(cli)
        err = io.StringIO()
        with mock.patch.object(signal, "signal"), mock.patch.object(shutil, "copyfile", side_effect=OSError(28, "No space left on device")), mock.patch.object(sys, "stderr", err):
            with self.assertRaises(SystemExit) as e:
                cli.main(["normalize", str(self.here / "voice.wav"), str(self.out)])
        self.assertEqual(e.exception.code, 2)
        self.assertIn("free some space or choose another output", err.getvalue())
        self.assertEqual(self.out.read_bytes(), b"previous")


@unittest.skipUnless(HAVE_FFMPEG and os.name == "posix", "ffmpeg not installed or no sh")
class FailingFfmpeg(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.video = TMP / "rc.mkv"
        srt = TMP / "rc-subs.txt"
        srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
        ff("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=10:d=1", "-f", "lavfi", "-i", "sine=d=1", "-f", "srt", "-i", srt,
           "-c:v", "mpeg4", "-c:a", "aac", "-c:s", "srt", cls.video)

    def fake(self, body):
        return fake_ffmpeg(TO_THE_TIMES + body)

    def assert_error(self, r, message="ffmpeg"):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(message, r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_flash_decode_failure(self):
        # ten black 32x18 frames, then a failure
        env = self.fake("head -c 34560 /dev/zero\nexit 1\n")
        self.assert_error(tool("video-a11y-check", self.video, "--skip-captions", env=env))

    def test_silencedetect_failure(self):
        self.assert_error(tool("video-a11y-check", self.video, "--skip-flash", env=self.fake("exit 1\n")))

    def test_embedded_subtitle_failure(self):
        env = self.fake("printf '1\\n00:00:00,000 --> 00:00:01,000\\nhi\\n'\nexit 1\n")
        self.assert_error(tool("video-a11y-check", self.video, "--skip-flash", "--speech", "0:1", env=env))

    def test_captions_next_to_the_video_that_cannot_be_read(self):
        for ext in (".srt", ".vtt"):
            for kind in ("folder", "no permission"):
                here = Path(tempfile.mkdtemp(dir=TMP))
                shutil.copy(self.video, here / "talk.mkv")
                captions = here / ("talk" + ext)
                if kind == "folder":
                    captions.mkdir()
                else:
                    captions.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
                    captions.chmod(0)
                    if os.access(captions, os.R_OK):
                        continue  # root reads everything
                r = tool("video-a11y-check", here / "talk.mkv", "--skip-flash")
                with self.subTest(ext=ext, kind=kind):
                    self.assert_error(r, "cannot read %s" % captions)

    def test_captions_next_to_a_video_given_as_file(self):
        here = Path(tempfile.mkdtemp(dir=TMP))
        shutil.copy(self.video, here / "talk.mkv")
        (here / "talk.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
        r = tool("video-a11y-check", "file:talk.mkv", "--skip-flash", "--speech", "0:1", cwd=here)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_embedded_subtitles_in_latin1_are_read(self):
        env = self.fake("printf '1\\n00:00:00,000 --> 00:00:01,000\\nse\\361or\\n'\n")
        r = tool("video-a11y-check", self.video, "--skip-flash", "--speech", "0:1", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_frames_without_times_are_not_a_pass(self):
        for times in ("", "echo 'frame:0 pts:NOPTS pts_time:NOPTS' > frames.txt\n", "printf 'frame:0 pts:5\\nframe:1 pts:3\\n' > frames.txt\n"):
            env = self.fake(times + "head -c %d /dev/zero\n" % (3456 * max(1, times.count("frame:"))))
            self.assert_error(tool("video-a11y-check", self.video, "--skip-captions", env=env))

    def test_loudness_failure(self):
        body = ("echo '{\"input_i\":\"-14\",\"input_tp\":\"-2\",\"input_lra\":\"1\",\"input_thresh\":\"-24\",\"target_offset\":\"0\"}' >&2\nexit 1\n")
        self.assert_error(tool("audio-loudness", "check", self.video, env=self.fake(body)))

    def test_loudness_options_reach_ffmpeg(self):
        log = TMP / "asked.txt"
        body = ("printf '%%s\\n' \"$*\" >> '%s'\n" % log +
                "echo '{\"input_i\":\"-14\",\"input_tp\":\"-2\",\"input_lra\":\"1\",\"input_thresh\":\"-24\",\"target_offset\":\"0\"}' >&2\n")
        env, out = self.fake(body), TMP / "asked.wav"
        for args, wanted in ((("normalize", self.video, out), ("loudnorm=I=-14.0:TP=-1.5:LRA=11.0:",)),
                             (("normalize", self.video, out, "--lufs", "-16", "--true-peak", "-3", "--lra", "7"), ("loudnorm=I=-16.0:TP=-3.0:LRA=7.0:",)),
                             (("mix", self.video, self.video, out), ("volume=-10.0dB,", "loudnorm=I=-14.0:TP=-1.5:LRA=11:")),
                             (("mix", self.video, self.video, out, "--music-db", "-20", "--lufs", "-16", "--true-peak", "-3"), ("volume=-20.0dB,", "loudnorm=I=-16.0:TP=-3.0:LRA=11:"))):
            log.write_text("")
            r = tool("audio-loudness", *args, env=env)
            self.assertEqual(r.returncode, 0, r.stderr)
            written = [line for line in log.read_text().splitlines() if line.endswith(str(out)) and " -y " in line]
            self.assertTrue(written, log.read_text())
            for text in wanted:
                self.assertIn(text, written[0])

    def test_warning_trusts_the_file_and_not_what_loudnorm_says(self):
        # with a high loudness range, loudnorm says -14.0 (output_i) and the file measures less
        body = ("echo '{\"input_i\":\"%s\",\"input_tp\":\"-2\",\"input_lra\":\"17\",\"input_thresh\":\"-24\",\"target_offset\":\"0\",\"output_i\":\"-14.0\"}' >&2\n")
        out = TMP / "said.wav"
        out.write_bytes(b"x")
        for real, warned in (("-14.6", True), ("-13.4", True), ("-14.4", False)):
            r = tool("audio-loudness", "normalize", self.video, out, env=self.fake(body % real))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual("the output measures %s LUFS, not the -14.0 asked for" % real in r.stderr, warned, r.stderr)

    def test_warnings_with_exit_0_are_not_errors(self):
        env = self.fake("echo 'File ended prematurely' >&2\n" + ONE_SECOND)
        r = tool("video-a11y-check", self.video, "--skip-captions", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class TruncatedVideo(unittest.TestCase):
    PICTURE = ("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=10:d=4")

    def flash(self, path, *args, **kw):
        return tool("video-a11y-check", path, "--skip-captions", *args, **kw)

    def assert_truncated(self, r):
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("decoded only", r.stderr)
        self.assertNotIn("PASS", r.stdout)

    def cut(self, name, *args):
        whole, half = TMP / name, TMP / ("cut-" + name)
        ff("-f", "lavfi", "-i", "testsrc=s=64x64:r=10:d=4", "-c:v", "mpeg4", "-q:v", "2", *args, whole)
        data = whole.read_bytes()
        half.write_bytes(data[:len(data) // 2])
        self.assertEqual(self.flash(whole).returncode, 0)
        return half

    def test_truncated_mp4_is_not_a_pass(self):
        self.assert_truncated(self.flash(self.cut("trunc.mp4", "-movflags", "+faststart")))

    def test_truncated_mkv_is_not_a_pass(self):
        self.assert_truncated(self.flash(self.cut("trunc.mkv")))

    @unittest.skipUnless(os.name == "posix", "no sh")
    def test_partial_decode_with_exit_0_is_not_a_pass(self):
        video = TMP / "partial.mp4"
        ff(*self.PICTURE, "-c:v", "mpeg4", video)
        self.assert_truncated(self.flash(video, env=fake_ffmpeg(TO_THE_TIMES + ONE_SECOND)))  # 1 s of 4 s

    def test_audio_longer_than_video_passes(self):
        for name in ("longaudio.mp4", "longaudio.mkv", "longaudio.wmv", "longaudio.ts"):
            ff(*self.PICTURE, "-f", "lavfi", "-i", "sine=d=7", "-c:v", "mpeg4", "-c:a", "aac", TMP / name)
            r = self.flash(TMP / name)
            self.assertEqual(r.returncode, 0, name + r.stdout + r.stderr)

    def test_steady_video_passes_with_a_low_fps(self):
        video = TMP / "odd.mp4"
        ff("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=10:d=4.4", "-c:v", "mpeg4", video)
        r = self.flash(video, "--fps", "1")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
