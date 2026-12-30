"""Shared helpers: run ffmpeg/ffprobe, parse subtitles, detect speech."""
import argparse, json, math, os, re, shutil, subprocess, sys, unicodedata

SRT_TIME = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")
VTT_TIME = re.compile(r"\s*(?:(\d+):)?([0-5]\d):([0-5]\d)\.(\d{3})\s*-->\s*(?:(\d+):)?([0-5]\d):([0-5]\d)\.(\d{3})(?!\d)")


def die(message):
    """Print message on stderr and exit 2, the documented code for errors (1 means a check failed)."""
    print(message, file=sys.stderr)
    raise SystemExit(2)


def finite(text, low=-sys.float_info.max, high=sys.float_info.max, wanted="a finite number"):
    """argparse type: nan makes every comparison false, so it would switch a check off without saying so."""
    try:
        v = float(text)
    except ValueError:
        v = math.nan
    if not low <= v <= high:
        raise argparse.ArgumentTypeError("%r is not %s" % (text, wanted))
    return v


def upper_limit(text):
    """inf is the explicit way to ask for no limit."""
    return finite(text, high=math.inf, wanted="a number, or inf for no limit")


def non_negative(text):
    return finite(text, 0.0, math.inf, "a number >= 0, or inf for no limit")


def need(tool):
    if not shutil.which(tool):
        die("error: %s is not installed or not on PATH" % tool)


def run(cmd):
    # ffmpeg prints the tags of a file as they are, and old files hold Latin-1
    return subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace")


def on_disk(path):
    """The name for Python of a path for ffmpeg, which also takes file:NAME."""
    return path[5:] if path.startswith("file:") else path


def read_once(path):
    """True for a pipe: what one program reads from it is gone for the next one. /dev/stdin is a file with < voice.wav."""
    prefix = re.match(r"(file|async|cache|concat|crypto):(.*)", path, re.S)
    if prefix:
        return any(map(read_once, prefix.group(2).split("|") if prefix.group(1) == "concat" else [prefix.group(2)]))
    return (path == "-" or path.startswith(("pipe:", "fd:"))
            or os.path.exists(path) and not os.path.isfile(path) and not os.path.isdir(path))


def need_file(path):
    """Call it before a second read: the start of a pipe is gone by then, and what is left could pass."""
    if read_once(path):
        die("error: %s can be read only once, and this needs more than one read: save it to a file first" % path)


def local_file(path):
    """The local file that ffmpeg opens for this name: "" if it is none, and None if the name does not say it plainly.

    ffmpeg takes PREFIX:NAME, and options after "file," and "subfile,"; several prefixes (async, cache, concat, crypto, subfile...) end in a local file."""
    if path.startswith("file:"):
        return path[5:]
    if re.match(r"-\Z|pipe:|fd:|(https?|ftp|sftp|smb|icecast|rtmp\w*|rtsp|s?rtp|srt|sctp|rist|gophers?|amqp|tcp|tls|dtls|udp|udplite)://", path):
        return ""
    return None if re.match(r"[A-Za-z0-9+.-]{2,}:|file,|subfile,.*:", path, re.S) else path  # one letter is a Windows drive


def probe(path):
    need("ffprobe")
    r = run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", "-i", path])
    if r.returncode != 0:
        die("error: cannot read %s: %s" % (path, r.stderr.strip()[:200]))
    info = json.loads(r.stdout)
    form = info.get("format", {})
    for s in info.get("streams", []) if "matroska" in form.get("format_name", "") and not read_once(path) else []:
        # Matroska declares no start or duration per stream. If one starts late (after about 5 s or 5 MB), ffprobe stops looking
        # before it and gives it those of the whole file: ask for its first packet.
        if s.get("codec_type") in ("audio", "video") and (s.pop("duration", None) or not form.get("duration")):
            first = re.match(r"-?\d+\.\d+", run(["ffprobe", "-v", "error", "-select_streams", str(s["index"]), "-show_entries", "packet=pts_time",
                                                 "-read_intervals", "%+#1", "-of", "csv=p=0", "-i", path]).stdout)
            if first:
                s["start_time"] = first.group()
    return info


def sync_option():
    """The ffmpeg option that takes "passthrough": -vsync until 5.0, -fps_mode since 5.1."""
    return "-fps_mode" if "-fps_mode" in run(["ffmpeg", "-v", "error", "-h", "long"]).stdout else "-vsync"


def filter_value(path):
    """A path as the value of an option in a filter graph: ffmpeg undoes one level for the graph and one for the option."""
    return re.sub(r"([\\'\[\],;])", r"\\\1", re.sub(r"([\\':])", r"\\\1", path))


def printed_times(path):
    """Microseconds of each frame in a file written by ffmpeg's metadata=print after settb=AVTB; None if one has no time."""
    try:
        with open(path) as fh:
            return [int(m) if m.lstrip("-").isdigit() else None for m in re.findall(r"^frame:\s*\d+\s+pts:\s*(\S+)", fh.read(), re.M)]
    except OSError:
        return []


def duration(info):
    return float(info.get("format", {}).get("duration") or 0)


# these containers estimate the length of a stream, or give it the length of the longest one
ESTIMATED = ("asf", "avi", "mpeg", "mpegts")


def tag_end(stream):
    """Matroska/WebM keep the length in a tag that holds the end time. None if there is no such tag."""
    # exact name first: a DURATION-eng copied over from an earlier mux can be stale
    tags = stream.get("tags", {})
    tag = tags.get("DURATION") or next((v for k, v in tags.items() if k.upper().split("-")[0] == "DURATION"), "")
    m = re.match(r"(\d+):(\d\d):(\d\d(?:\.\d+)?)$", tag)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None


def audio_span(info):
    """(start, end) of the sound in the time of the file, as declared; end is None if some audio stream does not say."""
    if info.get("format", {}).get("format_name") in ESTIMATED:
        return 0.0, None
    zero = float(info.get("format", {}).get("start_time") or 0)
    starts, ends = [], []
    for s in info.get("streams", []):
        if s.get("codec_type") == "audio":
            starts.append(float(s.get("start_time") or 0))
            ends.append(starts[-1] + float(s["duration"]) if s.get("duration") else tag_end(s))
    return max(0.0, min(starts, default=0.0) - zero), None if None in ends or not ends else max(ends) - zero


def audio_end(info):
    """Where the sound ends in the time of the file, as declared (of the first to end, if there are several), or 0 if it does not say."""
    # the others estimate it, or ffprobe already takes the cut into account, as in WAV
    if not {"mov", "matroska", "flac", "aiff"} & set(info.get("format", {}).get("format_name", "").split(",")):
        return 0
    zero = float(info["format"].get("start_time") or 0)
    ends = [float(s.get("start_time") or 0) + float(s["duration"]) if s.get("duration") else tag_end(s) or (duration(info) if len(info["streams"]) == 1 else 0)
            for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    return min(ends, default=0) - zero


def video_duration(info):
    """Seconds of picture the file declares, or 0 if it does not say. Cover art is not picture."""
    if info.get("format", {}).get("format_name") in ESTIMATED:
        return 0
    streams = info.get("streams", [])
    found = []
    for s in streams:
        if s.get("codec_type") != "video" or s.get("disposition", {}).get("attached_pic"):
            continue
        if s.get("duration"):
            found.append(float(s["duration"]))
            continue
        end = tag_end(s)
        if end is not None:
            found.append(end - max(0.0, float(s.get("start_time") or 0)))
        elif len(streams) == 1:
            found.append(duration(info) - max(0.0, float(s.get("start_time") or 0)))
    return min(found, default=0)


def picture(info):
    """The video stream that ffmpeg reads: the first one that is not a cover image."""
    videos = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    return next((v for v in videos if not v.get("disposition", {}).get("attached_pic")), videos[0])


def picture_size(info):
    """(width, height) of the picture as displayed: with the pixel aspect ratio and the rotation that ffmpeg applies."""
    s = picture(info)
    width, height = s.get("width") or 4, s.get("height") or 3  # unknown: the shape of the assumed screen
    sar = re.match(r"([1-9]\d*):([1-9]\d*)$", s.get("sample_aspect_ratio", ""))
    if sar:
        width = width * int(sar.group(1)) / float(sar.group(2))
    turn = next((d["rotation"] for d in s.get("side_data_list", []) if "rotation" in d), s.get("tags", {}).get("rotate", 0))
    return (height, width) if round(float(turn) / 90) % 2 else (width, height)


def _secs(h, m, s, ms):
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000.0


def read_captions(path):
    """The text of a caption file. Windows programs also save SRT in UTF-16; browsers read WebVTT only in UTF-8."""
    with open(path, "rb") as fh:
        data = fh.read()
    utf16 = data[:2] in (b"\xff\xfe", b"\xfe\xff") and not path.lower().endswith(".vtt")
    return data.decode("utf-16" if utf16 else "utf-8-sig", "replace")


def visible(text, vtt=False):
    """False for a cue that shows nothing: only spaces, invisible characters or tags. In SRT, <music> is text."""
    tag = r"<[^>]*>" if vtt else r"(?i)</?(?:b|i|u|s|font)\b[^>]*>"
    text = re.sub(tag + r"|\{\\[^}]*\}|&(nbsp|lrm|rlm);", "", text)
    return any(unicodedata.category(c) not in ("Cc", "Cf", "Zs", "Zl", "Zp") and c not in "\u2800\u3164" for c in text)  # and two blank letters


def parse_cues(text, vtt=False):
    """[(start, end), ...] of the cues that show something, from SRT or, with the rules that browsers follow, WebVTT."""
    lines, cues = re.split(r"\r\n|\r|\n", text), []
    times = [n for n, line in enumerate(lines) if SRT_TIME.search(line)]
    for n, following in zip(times, times[1:] + [None]):
        m, body = (VTT_TIME.match if vtt else SRT_TIME.search)(lines[n]), lines[n + 1:following]
        if vtt:  # an empty line ends the cue; one with a space, as YouTube writes, does not
            body = (body + [""])[:(body + [""]).index("")]
        elif following and body and body[-1].strip().isdigit():  # the number of the next cue
            body = body[:-1]
        if m and visible("\n".join(body), vtt):
            start, end = _secs(*m.groups()[:4]), _secs(*m.groups()[4:])
            if end > start:
                cues.append((start, end))
    return sorted(cues)


def vtt_problems(text):
    """What makes a browser leave out cues of a WebVTT file, or all of them."""
    if not re.match(r"WEBVTT(?![^ \t\r\n])", text):
        return ["the first line is not WEBVTT, or the file is not in UTF-8, so browsers show none of it"]
    bad = [line.strip() for line in re.split(r"[\r\n]+", text) if re.search(r"\d\s*-->\s*\d", line) and not VTT_TIME.match(line)]
    return ["browsers leave out %d cue(s) with times like %r: WebVTT needs 00:00:01.500 --> 00:00:03.000" % (len(bad), bad[0][:60])] if bad else []


def merge(ranges):
    out = []
    for s, e in sorted(ranges):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def overlap(a, b):
    """Total overlap in seconds between two lists of merged ranges."""
    total, i, j = 0.0, 0, 0
    while i < len(a) and j < len(b):
        lo, hi = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if hi > lo:
            total += hi - lo
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return total


def speech_ranges(path, info):
    """Speech = all the sound that is not silence (ffmpeg silencedetect). [] if there is no audio."""
    need_file(path)
    r = run(["ffmpeg", "-nostdin", "-i", path, "-vn", "-af", "silencedetect=n=-35dB:d=0.5", "-f", "null", "-"])
    if r.returncode:
        die("error: ffmpeg failed: %s" % r.stderr.strip()[-300:])
    times = re.findall(r"\btime=(\d+):(\d\d):(\d\d(?:\.\d+)?)", r.stderr)
    decoded = _secs(times[-1][0], times[-1][1], 0, "0") + float(times[-1][2]) if times else 0
    total = duration(info)
    first, last = audio_span(info)
    if total <= 0:
        total = decoded  # live-muxed files (browser recorders) declare no duration
        if total <= 0:
            die("error: cannot tell how long the audio of %s is: pass --speech START:END" % path)
    elif last is not None:
        # The picture can go on after the sound. If less was decoded than declared, the file is damaged:
        # the lost part still counts as speech, so that the cues cannot pass for what is left.
        total = min(total, max(last, decoded))
    silences, start = [], None
    for line in r.stderr.splitlines():
        m = re.search(r"silence_start:\s*(-?[\d.]+)", line)
        if m:
            start = max(0.0, float(m.group(1)))
        m = re.search(r"silence_end:\s*([\d.]+)", line)
        if m and start is not None:
            silences.append((start, float(m.group(1)))); start = None
    if start is not None:
        silences.append((start, total))
    speech, pos = [], first
    for s, e in merge(silences):
        if s > pos:
            speech.append((pos, s))
        pos = max(pos, e)
    if pos < total:
        speech.append((pos, total))
    return [(s, e) for s, e in speech if e - s > 0.05]
