English | [Español](README.es.md)

# media-qa

Two dependency-free command-line quality checks for video and audio, built on `ffmpeg` and `ffprobe`.

| Tool | What it does |
| --- | --- |
| `bin/video-a11y-check` | Mechanical checks for two WCAG 2.x criteria: **1.2.2 Captions (Prerecorded)** (do the caption cues cover the speech?) and **2.3.1 Three Flashes or Below Threshold** (block-level luminance flash analysis in 1-second windows). |
| `bin/audio-loudness` | Measure loudness in LUFS, check it against a target and true-peak limit, normalize in two passes (`loudnorm`, linear when possible: ffmpeg switches to dynamic mode if the gain would exceed the true-peak limit, or if the source loudness range is above the target or measures 0), and mix voice over music with sidechain ducking. |

> **If you use v0.1.0, you can lose a recording:** its `audio-loudness normalize` and `mix` can overwrite the source if the output is the same file written another way, such as `./voice.wav`, a link or `file:voice.wav`. It is fixed in v0.2.0. If you stay on v0.1.0, write to a new file name in another folder.

## Install

```sh
git clone https://github.com/mateopinto56-go/media-qa.git && cd media-qa
export PATH="$PWD/bin:$PATH"
```

Python 3.8+ and `ffmpeg`/`ffprobe` on the PATH (a build with the `loudnorm`, `silencedetect` and `sidechaincompress` filters, which ffmpeg includes by default). `mix` does not work with ffmpeg 4.4, the one in Ubuntu 22.04.

## Examples

```sh
video-a11y-check talk.mp4
video-a11y-check talk.mp4 --captions subs.vtt --min-coverage 0.8 --json
video-a11y-check promo.mp4 --skip-captions

audio-loudness measure episode.wav
audio-loudness check episode.wav --lufs -16 --tolerance 1 --max-true-peak -1
audio-loudness normalize raw.wav episode.wav --lufs -16 --true-peak -1.5
audio-loudness mix voice.wav music.wav final.wav --music-db -10 --lufs -14
```

Without `--captions`, `video-a11y-check` uses `talk.srt` or `talk.vtt` next to the video, or an embedded subtitle stream. `--skip-captions` checks flashes only.

The media and caption file names (`talk.mp4`, `subs.vtt`, `raw.wav`, `voice.wav`, ...) stand for your own files; the repository ships no media. In `normalize` and `mix` the last file name is the output. The output must be a plain path or `file:`. `ffmpeg` prefixes that can end in a local file, such as `tee:` or `md5:`, are refused; network addresses, such as `icecast://`, are still accepted. If the input is a list that names other files, such as `.ffconcat` or `.m3u8`, the tool does not look inside it: do not write the output over a file that the list names. A passing check may print only `PASS` and the criterion number (for example `PASS 1.2.2`).

`mix` lasts as long as the voice: longer music is cut there, and after shorter music the voice goes on alone. With `--full-music`, longer music goes on to its end; if the voice is a video, its picture still ends where it ended. `normalize` and `mix` can miss `--lufs`, above all in dynamic mode, for example when the loudness range of the source is above the target (`--lra`, 11 by default). They measure the result, and if it is more than 0.5 LUFS away they print a warning on stderr and still exit `0`. If they fail, the output that was there stays; for an HLS output that is the playlist, not its segments. Replacing an existing output needs free temporary space for a copy of it.

Exit codes: `0` passed, `1` failed, `2` error. In `--tolerance`, `--max-true-peak` and `--lead`, `inf` means no limit; `nan` is an error, because it would switch a check off without saying so. `examples/talk.example.srt` is a sample caption file; pass it with `--captions`.

## How the checks are defined

- **Captions:** speech is `--speech START:END` or all the sound that is not silence (`silencedetect`, -35 dB). The picture before the audio starts or after it ends is not speech. In files that do not say reliably when that is, such as AVI, FLV, WMV and MPEG-TS/PS, it can still count; a gap inside the audio stream does count. In those cases, give `--speech`. The check fails if the first cue starts more than `--lead` seconds (default 1) after the speech starts, the last cue ends more than `--lead` seconds before it ends, or the cues cover less than `--min-coverage` (default 70 %) of the speech time. A video without an audio stream needs no captions. A cue that shows no text does not count. A `.vtt` file is read as browsers do: it fails if its first line is not `WEBVTT` or if a time is not written as in `00:00:01.500` or `00:01.500`.
- **Flashes:** the frame is reduced to a grid; a block changes when its relative luminance, from red, green and blue with the weights of WCAG, moves by at least 0.10 and the darker value is below 0.80 (a gray copy of the picture is measured in the same way, and the worse of the two decides); at least 7 alternating changes in 1 second (three and a half flashes, slightly stricter than WCAG's more than three) in blocks that together cover at least 25 % of a 10-degree visual field, anywhere on the picture, fails. Blocks at the edge of a flashing area count whole, even if it covers them only in part, and so do blocks next to it that keep changing for another reason, such as camera shake. That field is the estimate given by WCAG: 341 x 256 pixels on a 1024 x 768 screen, which the video is assumed to fill. A very wide and low picture (a 640 x 32 banner) or a very tall and narrow one (32 x 640) covers less than 25 % of that field, so it passes even if all of it flashes. Every frame of the video is measured, at its own time, whatever its frame rate, fixed or variable; if the frame times cannot be read, the check exits `2` instead of passing. `--fps` is still accepted but has no effect: in v0.1.0 a value below the video's own rate, and the default of 30 on faster video, could pass a dangerous flash. Repeat any check made that way. Details are in `lib/flash.py`; see also Limits below.

## Limits

This is mechanical help, **not a conformance statement**. It does not judge caption accuracy or speaker labels, does not apply WCAG's separate rule for flashes of saturated red, so one between red and a color about as bright can pass, and can miss patterns about the size of a grid block or finer, or faint ones that fill no block. Flashing areas are rounded up to whole blocks, so with the default grid an area well under the limit can fail, above all several small lights in a moving picture; a finer `--grid`, such as `96x54`, measures it more closely but needs more time and memory. In bright, low-contrast flashes, edges that cover less than about a sixth of a block can be missed, so an area just over the limit can pass. A video viewed larger than the check assumes can break WCAG even if it passes here. That includes full screen on an ordinary 1920 x 1080 monitor: W3C's guidance counts the 341 x 256 field in CSS pixels, which there is a much smaller part of the picture. A flash pass needs the decoded picture to reach the video length the file declares; truncation cannot be detected in files that declare none or only an estimate (live-muxed WebM, MPEG-TS/PS, AVI, WMV). A loudness pass detects truncation only in MP4/M4A, Matroska/WebM, FLAC and AIFF files that declare their length, and never through a pipe; a cut WAV, CAF, MP3, Ogg, AVI or MPEG-TS file can still pass, and so can a FLAC cut exactly between two frames. So can a cut file with more than one track: with several audio tracks, only the end of the shortest one is checked, and in Matroska a file with picture is only checked if its audio track declares its own length, which a cut can remove (mkvmerge writes it at the end). `measure`, `normalize` and `mix` do not look for truncation. Pure red comes out darker than it is, so a flash between red and black can also be missed as a general flash. If a file has two video tracks, only one is checked. Damage in the middle of a file is not detected: ffmpeg skips the pictures it cannot decode, so read its messages before trusting a pass. Interlaced video is read by whole frames, so a flash between the two fields of a frame is missed. Review borderline content manually. Loudness values come from `ffmpeg`'s `loudnorm` filter (EBU R128 integrated loudness).

## Tests

```sh
bash tests/run.sh
```

Pure-logic tests always run; the tests that generate media with `ffmpeg` are skipped if it is not installed.

## License

MIT, see [LICENSE](LICENSE).

---

Want it set up for you? → [We install it for you](https://github.com/mateopinto56-go/agent-ops-toolkit/blob/main/docs/lo-instalamos.md?utm_source=github&utm_medium=readme&utm_campaign=media-qa)
