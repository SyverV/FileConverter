"""Converting one file: building the ffmpeg/pandoc command, or doing it in Python.

Output goes to a temporary name first and is renamed when finished, so a
cancelled or failed conversion never leaves a half-written file behind, and an
existing file is never overwritten ("name (1).mp3" instead).
"""
import csv
import io
import json
import os
import subprocess
import tempfile

from . import formats, tools

CREATE_NO_WINDOW = 0x08000000

# Videos: H.264 needs even width and height.
EVEN_SIZE = "scale=trunc(iw/2)*2:trunc(ih/2)*2"

# Pictures without transparency: put transparent parts on white (not black).
ON_WHITE = ("format=rgba,split[bg][fg];[bg]drawbox=c=white:t=fill:replace=1[w];"
            "[w][fg]overlay=format=auto,format=rgb24")

GIF_PALETTE = ("fps=12,scale='min(640,iw)':-2:flags=lanczos,split[a][b];"
               "[a]palettegen[p];[b][p]paletteuse")

# pandoc format names
PANDOC_IN = {"md": "markdown", "txt": "markdown", "html": "html", "docx": "docx",
             "odt": "odt", "rtf": "rtf", "epub": "epub", "tex": "latex", "rst": "rst",
             "org": "org", "textile": "textile"}
PANDOC_OUT = {"md": "markdown", "txt": "plain", "html": "html", "docx": "docx",
              "odt": "odt", "rtf": "rtf", "epub": "epub", "tex": "latex", "rst": "rst"}
TEXT_INPUTS = {"md", "txt", "html", "tex", "rst", "org", "textile"}
HAS_PICTURES = {"docx", "odt", "epub"}

# CSV files are written for Excel with Norwegian settings: ";" and a BOM.
CSV_DELIMITER = ";"


class ConvertError(Exception):
    """A conversion failed; the message is shown to the user."""


class Cancelled(Exception):
    pass


# ---------------------------------------------------------------- file names

def output_path(src, target, folder=None):
    """A free name for the converted file: same name, new extension."""
    folder = folder or os.path.dirname(os.path.abspath(src))
    stem = os.path.splitext(os.path.basename(src))[0]
    path = os.path.join(folder, f"{stem}.{target}")
    n = 1
    while os.path.exists(path):
        path = os.path.join(folder, f"{stem} ({n}).{target}")
        n += 1
    return path


def _temp_path(folder, target):
    fd, path = tempfile.mkstemp(prefix=".converting-", suffix="." + target, dir=folder)
    os.close(fd)
    return path


# ---------------------------------------------------------------- ffmpeg

def ffmpeg_args(target, kind, src_ext="", deep_audio=False):
    """ffmpeg options (between input and output) for this target."""
    src_ext = formats.normal(src_ext)
    pcm = "24" if deep_audio else "16"
    audio = {
        "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
        "wav": ["-c:a", f"pcm_s{pcm}le"],
        "aiff": ["-c:a", f"pcm_s{pcm}be"],
        "flac": ["-c:a", "flac"],
        "m4a": ["-c:a", "aac", "-b:a", "256k"],
        "aac": ["-c:a", "aac", "-b:a", "256k"],
        "ogg": ["-c:a", "libvorbis", "-q:a", "6"],
        "opus": ["-c:a", "libopus", "-b:a", "160k"],
        "wma": ["-c:a", "wmav2", "-b:a", "192k"],
    }
    if target in audio:
        return ["-vn", "-map_metadata", "0"] + audio[target]

    if kind == "image" and target not in ("mp4", "webm") and not (
            target == "gif" and src_ext == "gif"):
        args = ["-frames:v", "1", "-update", "1"]
        if target in ("jpg", "bmp"):
            args = ["-filter_complex", ON_WHITE] + args
        if target == "jpg":
            args += ["-q:v", "2"]
        elif target == "webp":
            args += ["-c:v", "libwebp", "-quality", "90"]
        elif target == "ico":
            args += ["-vf", "scale='min(256,iw)':'min(256,ih)':"
                            "force_original_aspect_ratio=decrease,format=bgra"]
        elif target == "gif":
            args += ["-vf", "split[a][b];[a]palettegen[p];[b][p]paletteuse"]
        return args

    if target == "gif":
        return ["-vf", GIF_PALETTE, "-loop", "0", "-an"]
    h264 = ["-c:v", "libx264", "-crf", "20", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-vf", EVEN_SIZE]
    video = {
        "mp4": h264 + ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"],
        "mov": h264 + ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"],
        "mkv": h264 + ["-c:a", "aac", "-b:a", "192k"],
        "webm": ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-row-mt", "1",
                 "-pix_fmt", "yuv420p",
                 "-c:a", "libopus", "-b:a", "128k"],
        "avi": ["-c:v", "mpeg4", "-q:v", "3", "-c:a", "libmp3lame", "-q:a", "2"],
        "wmv": ["-c:v", "wmv2", "-b:v", "6M", "-c:a", "wmav2", "-b:a", "192k"],
    }
    if target in video:
        return video[target]
    raise ConvertError(f"Can't convert to {target}.")


def probe(ffprobe, src):
    """(duration in seconds or None, True if the sound is deeper than 16 bit)."""
    if not ffprobe:
        return None, False
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,bits_per_raw_sample,bits_per_sample",
             "-of", "json", src],
            capture_output=True, text=True, timeout=30, creationflags=CREATE_NO_WINDOW)
        info = json.loads(out.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, False
    try:
        duration = float(info.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        duration = None
    deep = False
    for s in info.get("streams", []):
        if s.get("codec_type") != "audio":
            continue
        for key in ("bits_per_raw_sample", "bits_per_sample"):
            try:
                if int(s.get(key) or 0) > 16:
                    deep = True
            except ValueError:
                pass
    return duration, deep


# ---------------------------------------------------------------- pandoc

def pandoc_args(src, dst, target, src_ext, media_dir=None):
    src_ext = formats.normal(src_ext)
    args = [src, "-f", PANDOC_IN[src_ext], "-t", PANDOC_OUT[target], "-s", "-o", dst]
    if media_dir and src_ext in HAS_PICTURES and target in ("md", "html", "rst", "tex"):
        args += ["--extract-media", media_dir]
    return args


def read_text(path):
    """Text of a file: UTF-8 if it is, else Windows-1252 (old Notepad files)."""
    with open(path, "rb") as f:
        data = f.read()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


# ---------------------------------------------------------------- data tables

def read_table(path):
    """(header, rows) from a csv, tsv or json file."""
    ext = formats.ext_of(path)
    text = read_text(path)
    if ext == "json":
        try:
            data = json.loads(text)
        except ValueError as e:
            raise ConvertError(f"Not valid JSON: {e}") from None
        return _table_from_json(data)
    if ext == "tsv":
        delimiter = "\t"
    else:
        try:
            delimiter = csv.Sniffer().sniff(text[:20000], delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    rows = [r for r in rows if any(cell.strip() for cell in r)]
    if not rows:
        return [], []
    return rows[0], rows[1:]


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _table_from_json(data):
    if isinstance(data, dict):
        lists = [v for v in data.values() if isinstance(v, list)]
        data = lists[0] if len(lists) == 1 and len(data) == 1 else [data]
    if not isinstance(data, list):
        return ["value"], [[_cell(data)]]
    if data and all(isinstance(x, dict) for x in data):
        header = []
        for item in data:
            for key in item:
                if key not in header:
                    header.append(key)
        return [str(k) for k in header], [[_cell(item.get(k)) for k in header] for item in data]
    if data and all(isinstance(x, list) for x in data):
        return [_cell(c) for c in data[0]], [[_cell(c) for c in row] for row in data[1:]]
    return ["value"], [[_cell(x)] for x in data]


def write_table(path, target, header, rows):
    width = max([len(header)] + [len(r) for r in rows]) if (header or rows) else 0
    header = list(header) + [f"column{i + 1}" for i in range(len(header), width)]
    if target == "json":
        records = [{header[i]: (row[i] if i < len(row) else "") for i in range(width)}
                   for row in rows]
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
            f.write("\n")
        return
    delimiter = "\t" if target == "tsv" else CSV_DELIMITER
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=delimiter)
        writer.writerow(header)
        writer.writerows(rows)


# ---------------------------------------------------------------- one file

class Converter:
    """Converts files one at a time; cancel() stops the running one."""

    def __init__(self, find=tools.find):
        self.find = find
        self._proc = None
        self._cancelled = False

    def cancel(self):
        self._cancelled = True
        proc = self._proc
        if proc and proc.poll() is None:
            proc.kill()

    def convert(self, src, target, folder=None, on_progress=None):
        """Convert src to target; returns the new file's path."""
        self._cancelled = False
        if not os.path.isfile(src):
            raise ConvertError("The file is gone.")
        if not formats.can_convert(src, target):
            raise ConvertError(f"Can't make {target} from {formats.ext_of(src) or 'this file'}.")
        kind = formats.kind_of(src)
        folder = folder or os.path.dirname(os.path.abspath(src))
        if not os.path.isdir(folder):
            raise ConvertError(f"The folder {folder} does not exist.")
        tool = formats.TOOL[kind]
        exe = self.find(tool) if tool else None
        if tool and not exe:
            raise ConvertError(f"{tool} is not installed (needed for {tools.PURPOSE[tool]}).")

        tmp = _temp_path(folder, target)
        extra_files = []
        try:
            if kind == "data":
                header, rows = read_table(src)
                write_table(tmp, target, header, rows)
            elif tool == "pandoc":
                extra_files = self._pandoc(exe, src, tmp, target, folder)
            else:
                self._ffmpeg(exe, src, tmp, target, kind, on_progress)
            if self._cancelled:
                raise Cancelled()
            if os.path.getsize(tmp) == 0:
                raise ConvertError("The result was empty.")
            final = output_path(src, target, folder)
            os.replace(tmp, final)
            return final
        except BaseException:
            for path in [tmp] + extra_files:
                try:
                    os.remove(path)
                except OSError:
                    pass
            raise
        finally:
            self._proc = None

    def _run(self, cmd, on_line=None):
        """Run a tool; raises ConvertError with its last error lines if it fails."""
        with tempfile.TemporaryFile() as err:
            self._proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=err, stdin=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW)
            for raw in self._proc.stdout:
                if on_line:
                    on_line(raw.decode("utf-8", "replace").strip())
            code = self._proc.wait()
            if self._cancelled:
                raise Cancelled()
            if code != 0:
                err.seek(0)
                lines = [ln.strip() for ln in err.read().decode("utf-8", "replace").splitlines()
                         if ln.strip()]
                raise ConvertError(" / ".join(lines[-3:]) or f"Failed (code {code}).")

    def _ffmpeg(self, ffmpeg, src, dst, target, kind, on_progress):
        duration, deep = probe(self.find("ffprobe"), src)
        args = ffmpeg_args(target, kind, formats.ext_of(src), deep)
        cmd = ([ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", src] + args
               + ["-progress", "pipe:1", "-nostats", dst])

        def on_line(line):
            if on_progress and duration and line.startswith("out_time_us="):
                try:
                    done = int(line.split("=", 1)[1]) / 1e6
                except ValueError:
                    return
                on_progress(max(0.0, min(1.0, done / duration)))

        self._run(cmd, on_line)

    def _pandoc(self, pandoc, src, dst, target, folder):
        """Returns files to delete if the conversion fails."""
        src_ext = formats.ext_of(src)
        stem = os.path.splitext(os.path.basename(src))[0]
        media = os.path.join(folder, f"{stem} pictures")
        cleanup = []
        source = src
        if formats.normal(src_ext) in TEXT_INPUTS:
            # pandoc reads UTF-8 only; give it a UTF-8 copy of older files.
            with open(src, "rb") as f:
                data = f.read()
            try:
                data.decode("utf-8")
            except UnicodeDecodeError:
                fd, source = tempfile.mkstemp(suffix="." + src_ext)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(data.decode("cp1252", errors="replace"))
                cleanup.append(source)
        try:
            self._run([pandoc] + pandoc_args(source, dst, target, src_ext, media))
        finally:
            for path in cleanup:
                try:
                    os.remove(path)
                except OSError:
                    pass
        return []
