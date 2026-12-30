English | [Español](how-it-checks.es.md)

# How media-qa checks, and what it can miss

## Captions

**What counts as speech.** What you give in `--speech START:END`, or all the sound that is not silence (`silencedetect`, -35 dB).

- The picture before the audio starts or after it ends is not speech. In files that do not say reliably when that is, such as AVI, FLV, WMV and MPEG-TS/PS, it can still count: give `--speech` there.
- A gap inside the audio stream does count. Give `--speech` there too.
- A video without an audio stream needs no captions.

**The check fails** if one of these is true:

- The first cue starts more than `--lead` seconds (1 by default) after the speech starts.
- The last cue ends more than `--lead` seconds before the speech ends.
- The cues cover less than `--min-coverage` (70 % by default) of the speech time.

**What counts as a cue.** One that shows some text. A `.vtt` file is read as browsers do: it fails if its first line is not `WEBVTT` or if a time is not written as in `00:00:01.500` or `00:01.500`.

It does not judge whether the captions say what is said, or their speaker labels.

## Flashes

**How it measures.** Each frame is reduced to a grid of blocks.

- A block changes when its relative luminance, from red, green and blue with the weights of WCAG, moves by at least 0.10 and the darker value is below 0.80. A gray copy of the picture is measured in the same way, and the worse of the two decides.
- The check fails with at least 7 alternating changes in 1 second, in blocks that together cover at least 25 % of a 10-degree visual field, anywhere on the picture. That is three and a half flashes, slightly stricter than WCAG's more than three.
- The field is the estimate given by WCAG: 341 x 256 pixels on a 1024 x 768 screen, which the video is assumed to fill.
- Every frame is measured, at its own time, whatever the frame rate, fixed or variable. If the frame times cannot be read, the check exits with `2` instead of passing.

`--fps` is still accepted but has no effect: in v0.1.0 a value below the video's own rate, and the default of 30 on faster video, could pass a dangerous flash. Repeat any check made that way. The code is in [`lib/flash.py`](../lib/flash.py).

**It can pass a video that it should fail:**

- WCAG's separate rule for flashes of saturated red is not applied, so one between red and a color about as bright can pass.
- Patterns about the size of a block or finer, and faint ones that fill no block.
- In bright, low-contrast flashes, edges that cover less than about a sixth of a block, so an area just over the limit can pass.
- A very wide and low picture (a 640 x 32 banner) or a very tall and narrow one (32 x 640) covers less than 25 % of the field, so it passes even if all of it flashes.
- A video viewed larger than the check assumes. That includes full screen on an ordinary 1920 x 1080 monitor: W3C's guidance counts the 341 x 256 field in CSS pixels, which there is a much smaller part of the picture.
- Interlaced video is read by whole frames, so a flash between the two fields of a frame is missed.

**It can fail a video that it should pass:** flashing areas are rounded up to whole blocks, so an area well under the limit can fail, above all several small lights in a moving picture. Blocks next to the flash that keep changing for another reason, such as camera shake, count too. A finer `--grid`, such as `96x54`, measures it more closely but needs more time and memory.

## Loudness

The values come from `ffmpeg`'s `loudnorm` filter (EBU R128 integrated loudness).

- `normalize` works in two passes, linear when possible. `ffmpeg` switches to dynamic mode if the gain would exceed the true-peak limit, or if the source loudness range is above the target (`--lra`, 11 by default) or measures 0.
- `normalize` and `mix` can miss `--lufs`, above all in dynamic mode. They measure the result, and if it is more than 0.5 LUFS away they print a warning on stderr and still exit `0`.

## Damaged and cut files

- **Flashes:** a pass needs the decoded picture to reach the video length that the file declares. A cut cannot be detected in files that declare none or only an estimate: live-muxed WebM, MPEG-TS/PS, AVI and WMV.
- **Loudness:** `check` detects a cut only in MP4/M4A, Matroska/WebM, FLAC and AIFF files that declare their length, and never through a pipe. A cut WAV, CAF, MP3, Ogg, AVI or MPEG-TS file can still pass, and so can a FLAC cut exactly between two frames. `measure`, `normalize` and `mix` do not look for cuts.
- **More than one track:** with several audio tracks, only the end of the shortest one is checked. In Matroska, a file with picture is only checked if its audio track declares its own length, which a cut can remove (mkvmerge writes it at the end). If a file has two video tracks, only one is checked.
- **Damage in the middle of a file** is not detected: `ffmpeg` skips the pictures that it cannot decode, so read its messages before you trust a pass.

## Output files

- In `normalize` and `mix` the last file name is the output. It must be a plain path or `file:`. `ffmpeg` prefixes that can end in a local file, such as `tee:` or `md5:`, are refused; network addresses, such as `icecast://`, are still accepted.
- If the input is a list that names other files, such as `.ffconcat` or `.m3u8`, the tool does not look inside it: do not write the output over a file that the list names.
- If they fail, the output that was there stays; for an HLS output that is the playlist, not its segments. Replacing an existing output needs free temporary space for a copy of it.
- `mix` lasts as long as the voice: longer music is cut there, and after shorter music the voice goes on alone. With `--full-music`, longer music goes on to its end; if the voice is a video, its picture still ends where it ended.
