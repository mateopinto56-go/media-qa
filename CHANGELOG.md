# Changelog

What changed in each release, newest first. Versions follow [Semantic Versioning](https://semver.org).

## [v0.3.0](https://github.com/mateopinto56-go/media-qa/releases/tag/v0.3.0) - 2026-12-30

`video-a11y-check` counted captions that nobody would see. **A video that passed may fail now**, and the message says why:

- A cue with no text, or with only spaces, invisible characters or empty tags, counted as a caption.
- A `.vtt` file whose first line is not `WEBVTT`, such as an `.srt` with a new name, passed. Browsers show none of it.
- So did a `.vtt` with times like `00:00:01,500`, with a comma. Browsers leave out those cues.
- The text of a `.vtt` cue after an empty line counted. Browsers leave it out.

It also missed flashes of strong colors. Brightness was taken from a gray copy of the picture, where a strong color comes out darker than it is, so a whole screen flashing between black and red, purple or dark green passed. It is taken from red, green and blue now, and the gray copy is still measured too, so what failed before still fails. The colors of a large video that does not say how they are stored are read as players do, as BT.709. **Here too, a video that passed may fail.**

An `.srt` in UTF-16 with a byte order mark, as some Windows programs save it, failed with "no cues". It is read now.

The README is shorter and has a recording. How each check works, and everything that it can miss, moved to [docs/how-it-checks.md](docs/how-it-checks.md).

## [v0.2.0](https://github.com/mateopinto56-go/media-qa/releases/tag/v0.2.0) - 2026-12-24

**If you ran `video-a11y-check` with a low `--fps`, run it again.** In v0.1.0, a value below the video's own frame rate could pass a dangerous flash. So could the default of 30 on faster video, such as 50 or 60 frames per second, and on video with a variable frame rate. A PASS obtained that way does not count: repeat the check with this version. At any `--fps`, v0.1.0 could also pass a soft flash that starts from a still, medium brightness, so it is worth repeating the others too.

This version fixes that, other checks that passed or failed when they should not, and a way to lose your source audio. All of it is present in v0.1.0. **Errors now exit with 2 instead of 1, and `worst_area` in the JSON output has a new meaning.**

### What was wrong in `video-a11y-check`

- It looked at a fixed number of frames per second, 30 unless you set `--fps`. A flash between two of those frames was not seen.
- It measured the first change from the first frame only. If the video started at a brightness halfway between the two sides of a soft flash (a change of 0.10 to 0.20 in relative luminance), no flash was counted.
- It compared the flashing area with the whole frame. WCAG uses a 10-degree visual field, so a flashing block that filled that field passed.
- It passed when the end of a damaged video could not be decoded, and when it had nothing to check.
- For files that declare no duration, such as some browser recordings, it could say that there was no speech to caption.
- It counted the picture without sound as speech. A well captioned video failed if its picture started before the audio or went on after it.
- With the video on a pipe, it could check only part of it and pass.

### What was wrong in `audio-loudness`

- `normalize` and `mix` cut or emptied the source if the output was the same file written another way, through a link for example.
- `mix` could cut the end of the music, by a different amount each time (in our tests with ffmpeg 7.1, with 3 seconds of music under a 10-second voice, up to 1.4 seconds of a WAV and 2.9 seconds of a FLAC with large blocks), so the same mix could also come out with a different loudness. The voice was complete.
- They could not write `.opus` from a 44.1 kHz source, or `.mp3` from a 96 kHz one.
- If `normalize` or `mix` failed or was stopped halfway, the output that was there before was lost.
- `check` passed a file cut short if the part that was left was fine.
- When they missed the target, for example because of the true-peak limit or a source with a wide loudness range, they said nothing.
- `measure --json` printed invalid JSON for a silent file.
- A file with a title that is not UTF-8, common in WAV, ended in a Python error.

In both, `nan` as a limit (`--lufs`, `--max-true-peak`, `--lead`) switched its check off, so a file that should fail could pass. Errors exited with 1, the code for a failed check, instead of the documented 2.

### What changes in `video-a11y-check`

- Every frame of the video is measured, at its own time, at any frame rate, fixed or variable. If the frame times cannot be read, the check exits with 2 instead of passing.
- Video that flashes exactly three times per second, which WCAG allows, no longer fails by a rounding error. It can still fail with an uneven frame rate, after a still picture or in a smooth wave: seven changes then fit in less than a second, and the check is slightly stricter than WCAG.
- `--fps` is still accepted, so your scripts keep working, but it has no effect and prints a note. Video above 30 frames per second takes longer to check than before.
- The flash area is measured against that visual field, wherever it falls on the picture, and blocks at the edge of a flash count whole. Near the limit you will see more false alarms: a finer `--grid` is more exact.
- A very wide and low picture, such as a 640 x 32 banner, or a very tall and narrow one, such as 32 x 640, now passes even if all of it flashes, because it covers less than a quarter of that field. v0.1.0 failed it.
- In the JSON output, `worst_area` is now a fraction of that field, not of the frame, and `frames` is the number of frames in the video.
- Speech is looked for between the start and the end of the audio. In files that do not say reliably where that is, such as AVI, FLV, WMV and MPEG-TS/PS, the picture without sound can still count: use `--speech START:END`.
- Wrong values in `--speech`, `--grid`, `--fps` and `--min-coverage` are usage errors. `--min-coverage` is a fraction from 0 to 1: write 0.7, not 70. `--grid 0x0` used to run forever.
- A list of images (`.ffconcat`) that gives a `duration` to its last image now exits with 2, as if it were cut short: ffmpeg does not show that image for all that time.
- An audio file with a cover picture no longer fails the flash check.
- For a video given as `file:talk.mp4`, the `talk.srt` next to it is now found.
- A check that needs to read the video more than once refuses a pipe or `-`, with exit code 2: save the video to a file first.

### What changes in `audio-loudness`

- `mix` does not work with ffmpeg 4.4, the one in Ubuntu 22.04: it exits with 2. It did not work in v0.1.0 either. It does with 5.1, 6.1 and 7.1.
- `mix` keeps the music to its end, or to the end of the voice if that comes first, and gives the same result every time: with ffmpeg 7.1, 30 runs of each of five test mixes gave one single result each. Mixes made with v0.1.0 may be worth making again.
- `mix` has a new option, `--full-music`: music that is longer than the voice goes on to its end. Without it, the mix lasts as long as the voice, as before.
- `normalize` and `mix` measure the result, which takes one more pass, and print a warning if it is more than 0.5 LUFS from `--lufs`. They still exit with 0.
- If the output format does not have the sample rate of the source, the output is written at 48 kHz.
- An output that is one of the inputs is refused, also with `file:` in front. An output with another ffmpeg prefix that can end in a local file, such as `md5:` or `tee:`, is refused too, even for a new file; network addresses are still accepted.
- If the input has such a prefix (`async:`, `cache:`, `concat:`...), an output that already exists is refused, because the name does not say plainly which files are read. So `concat:a.wav|b.wav` can no longer replace a file, even an unrelated one: choose a new name for the output.
- The tool does not look inside a list that names other files, such as `.ffconcat` or `.m3u8`: do not write the output over a file that the list names. v0.1.0 has the same limit.
- If `normalize` or `mix` fails, or is stopped with Ctrl-C or by closing the terminal, the output that was there stays, also if that happens while it measures the result. For an HLS output that is the playlist, not its segments. If the output cannot be put back, the copy is kept and the message says where it is. Replacing an existing output now needs free temporary space for a copy of it: if there is none, or no temporary folder, nothing is written and the exit code is 2.
- `normalize` and `mix` refuse a pipe or `-` as input, with exit code 2, because they read it more than once.
- `check` exits with 2 if an MP4/M4A, Matroska/WebM, FLAC or AIFF file declares more sound than it has. A cut WAV, CAF, MP3, Ogg, AVI or MPEG-TS file can still pass, and so can a FLAC cut exactly between two frames. So can a cut file with more than one track: with several audio tracks, only the end of the shortest one is checked, and in Matroska a file with picture is only checked if its audio track declares its own length, which a cut can remove (mkvmerge writes it at the end). `measure`, `normalize` and `mix` do not look for this.
- For a silent file, the text says `silent (no measurable loudness)`, and the JSON has `null` and `"silent": true`. As in v0.1.0, `check --tolerance inf` looks only at the peak, so a silent file passes it.

In both, `nan` is an error. `--lufs` has to be a finite number, and `--max-true-peak` cannot be `-inf`. `inf` means no limit in `--tolerance`, `--max-true-peak` and `--lead`.

### What you need to do

- Check your videos again: some that passed before can fail now, for a flash or because the captions only covered the part without sound.
- If you check a list of images (`.ffconcat`) and its last image has a `duration`, the list passed before and now exits with 2. Remove that `duration`, or repeat the image at the end of the list without one.
- If a script reads the exit code, treat 2 as "could not check".
- If you gave `--speech` only to get round the false failure, you can drop it.
- If your script treats any text on stderr as an error, expect the new warning.

This is mechanical help, not a conformance statement. It reads interlaced video by whole frames, so it misses a flash between the two fields of a frame. Damage in the middle of a file is not detected: ffmpeg skips the pictures it cannot decode, so read its messages before trusting a pass. The README lists what else it cannot see.

Thanks to @adhirajdevtiwari for the valid JSON on silent files, and to @mwc0 for the clear message when `video-a11y-check` finds no flashing.

## [v0.1.0](https://github.com/mateopinto56-go/media-qa/releases/tag/v0.1.0) - 2026-12-11

### What's Changed
- Enable Dependabot for GitHub Actions ([#1](https://github.com/mateopinto56-go/media-qa/pull/1))
- Add CONTRIBUTING guide ([#4](https://github.com/mateopinto56-go/media-qa/pull/4))
- fix(audio-loudness): reject a negative --tolerance that can never pass ([#24](https://github.com/mateopinto56-go/media-qa/pull/24))
- fix(video-a11y-check): reject --skip-captions with --skip-flash instead of silently passing ([#22](https://github.com/mateopinto56-go/media-qa/pull/22))
- fix(audio-loudness): keep the input sample rate in normalize and mix ([#20](https://github.com/mateopinto56-go/media-qa/pull/20))
- fix(video-a11y-check): name the captions file when it has no cues ([#14](https://github.com/mateopinto56-go/media-qa/pull/14))
- fix(video-a11y-check): reject negative --lead ([#12](https://github.com/mateopinto56-go/media-qa/pull/12))
- chore(deps): bump actions/checkout from 4 to 7 by dependabot[bot] ([#3](https://github.com/mateopinto56-go/media-qa/pull/3))
- chore(deps): bump actions/setup-python from 5 to 7 by dependabot[bot] ([#2](https://github.com/mateopinto56-go/media-qa/pull/2))
- fix(captions): compare coverage against threshold before rounding ([#27](https://github.com/mateopinto56-go/media-qa/pull/27))
- docs: add FUNDING.yml and an install-for-you link ([#28](https://github.com/mateopinto56-go/media-qa/pull/28))
