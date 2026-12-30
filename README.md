English | [Español](README.es.md)

# media-qa

Check a video or a recording from the terminal before you publish it:

- Do the captions cover what is said? (WCAG 1.2.2)
- Does the picture flash more than it is safe to? (WCAG 2.3.1)
- Is the sound as loud as you want? If it is not, set it, and mix a voice over music.

Two Python commands without dependencies, built on `ffmpeg` and `ffprobe`.

![Terminal: video-a11y-check fails a talk whose captions end 7 seconds before the speech, and a promo that flashes. audio-loudness fails a recording that is too quiet, at -30.7 LUFS, writes a copy at the right level, and the copy passes.](docs/demo.gif)

| Tool | What it does |
| --- | --- |
| `bin/video-a11y-check` | Fails if the captions start late, end early or leave out too much of the speech, and if a large enough area flashes: about 3 % of a 16:9 picture. |
| `bin/audio-loudness` | `measure` gives the loudness in LUFS, `check` compares it with a target and a true-peak limit, `normalize` sets it in two passes, and `mix` lowers the music while somebody speaks. |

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

The names of the files stand for your own; the repository ships no media. In `normalize` and `mix` the last one is the output. If the input is a list of files, such as `.m3u8`, `.ffconcat` or `.txt`, do not write the output over a file that the list names: the tool does not look inside the list, and that file is lost without a warning.

- **Captions:** without `--captions`, `video-a11y-check` uses `talk.srt` or `talk.vtt` next to the video, or an embedded subtitle stream. `--skip-captions` checks flashes only. `examples/talk.example.srt` is a sample file.
- **Exit codes:** `0` passed, `1` failed, `2` error. A check that passes may print only `PASS` and the number of the criterion.
- **No limit:** `inf` in `--tolerance`, `--max-true-peak` and `--lead`. `nan` is an error, because it would switch a check off without saying so.

## Before you trust a PASS

It is mechanical help, **not a conformance statement**. Look at borderline content yourself.

- It does not know whether the captions say what is said, only when they are on screen.
- It does not apply WCAG's separate rule for saturated red, so a flash between red and a color about as bright can pass. It can miss very small flashes and very faint ones.
- It assumes that the video fills a 1024 x 768 screen. On a larger picture, such as full screen, a flash that passes here can break WCAG.
- It does not see every cut or damaged file. That depends on the format.
- `normalize` and `mix` can end more than 0.5 LUFS away from the target. They print a warning and still exit with `0`.

[How it checks, and everything that it can miss](docs/how-it-checks.md): what counts as speech, how a flash is measured, which formats show a cut, and what happens with the output file.

## Tests

```sh
bash tests/run.sh
```

Pure-logic tests always run; the tests that generate media with `ffmpeg` are skipped if it is not installed.

## License

MIT, see [LICENSE](LICENSE).

---

Want it set up for you? → [We install it for you](https://github.com/mateopinto56-go/agent-ops-toolkit/blob/main/docs/lo-instalamos.md?utm_source=github&utm_medium=readme&utm_campaign=media-qa)
