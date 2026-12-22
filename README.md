English | [Español](README.es.md)

# media-qa

Two dependency-free command-line quality checks for video and audio, built on `ffmpeg` and `ffprobe`.

| Tool | What it does |
| --- | --- |
| `bin/video-a11y-check` | Mechanical checks for two WCAG 2.x criteria: **1.2.2 Captions (Prerecorded)** (do the caption cues cover the speech?) and **2.3.1 Three Flashes or Below Threshold** (block-level luminance flash analysis in 1-second windows). |
| `bin/audio-loudness` | Measure loudness in LUFS, check it against a target and true-peak limit, normalize in two passes (`loudnorm`, linear when possible: ffmpeg switches to dynamic mode if the gain would exceed the true-peak limit, or if the source loudness range is above the target or measures 0), and mix voice over music with sidechain ducking. |

## Install

```sh
git clone https://github.com/mateopinto56-go/media-qa.git && cd media-qa
export PATH="$PWD/bin:$PATH"
```

Python 3.8+ and `ffmpeg`/`ffprobe` on the PATH (a build with the `loudnorm`, `silencedetect` and `sidechaincompress` filters, which is the default everywhere).

## Examples

```sh
video-a11y-check talk.mp4                         # sibling talk.srt / talk.vtt or an embedded subtitle stream is used
video-a11y-check talk.mp4 --captions subs.vtt --min-coverage 0.8 --json
video-a11y-check promo.mp4 --skip-captions        # flashes only

audio-loudness measure episode.wav
audio-loudness check episode.wav --lufs -16 --tolerance 1 --max-true-peak -1
audio-loudness normalize raw.wav episode.wav --lufs -16 --true-peak -1.5
audio-loudness mix voice.wav music.wav final.wav --music-db -10 --lufs -14
```

The media and caption file names (`talk.mp4`, `subs.vtt`, `raw.wav`, `voice.wav`, ...) stand for your own files; the repository ships no media. In `normalize` and `mix` the last file name is the output. A passing check may print only `PASS` and the criterion number (for example `PASS 1.2.2`).

Exit codes: `0` passed, `1` failed, `2` error. `examples/talk.example.srt` is a sample caption file; pass it with `--captions`.

## How the checks are defined

- **Captions:** speech is `--speech START:END` or everything that is not silence (`silencedetect`, -35 dB). The check fails if the first cue starts more than `--lead` seconds (default 1) after the speech starts, the last cue ends more than `--lead` seconds before it ends, or the cues cover less than `--min-coverage` (default 70 %) of the speech time. A video without an audio stream needs no captions.
- **Flashes:** the frame is reduced to a grid; a block changes when its relative luminance moves by at least 0.10 and the darker value is below 0.80; at least 7 alternating changes in 1 second (more than three flashes) in blocks that together cover at least 25 % of a 10-degree visual field, anywhere on the picture, fails. That field is the estimate given by WCAG: 341 x 256 pixels on a 1024 x 768 screen, which the video is assumed to fill. Details are in `lib/flash.py`; see also Limits below.

## Limits

This is mechanical help, **not a conformance statement**. It does not judge caption accuracy or speaker labels, does not analyze saturated-red flashes, approximates luminance from gray at the sampling rate (default 30 fps), and rounds flashing areas to whole grid blocks. A video viewed larger than the check assumes (a projector, a very close screen) can break WCAG even if it passes here. A flash pass needs the decoded picture to reach the video length the file declares; truncation cannot be detected in files that declare none or only an estimate (live-muxed WebM, MPEG-TS/PS, AVI, WMV). Review borderline content manually. Loudness values come from `ffmpeg`'s `loudnorm` filter (EBU R128 integrated loudness).

## Tests

```sh
bash tests/run.sh
```

Pure-logic tests always run; the tests that generate media with `ffmpeg` are skipped if it is not installed.

## License

MIT, see [LICENSE](LICENSE).

---

Want it set up for you? → [We install it for you](https://github.com/mateopinto56-go/agent-ops-toolkit/blob/main/docs/lo-instalamos.md?utm_source=github&utm_medium=readme&utm_campaign=media-qa)
