"""Which file types the converter knows, and what each one can become."""
import os

AUDIO_OUT = ["mp3", "wav", "flac", "m4a", "aac", "ogg", "opus", "aiff", "wma"]
VIDEO_OUT = ["mp4", "mkv", "mov", "webm", "avi", "wmv", "gif"]
IMAGE_OUT = ["jpg", "png", "webp", "bmp", "tiff", "gif", "ico", "tga"]
DOC_OUT = ["docx", "odt", "rtf", "html", "md", "txt", "epub", "tex", "rst"]
DATA_OUT = ["csv", "tsv", "json"]

AUDIO_IN = {"mp3", "wav", "flac", "m4a", "aac", "ogg", "oga", "opus", "aif", "aiff",
            "wma", "ac3", "amr", "mka", "mp2", "caf"}
VIDEO_IN = {"mp4", "m4v", "mkv", "mov", "avi", "webm", "wmv", "flv", "mpg", "mpeg",
            "ts", "mts", "m2ts", "3gp", "ogv", "vob"}
IMAGE_IN = {"jpg", "jpeg", "jfif", "png", "bmp", "gif", "tif", "tiff", "webp", "ico",
            "tga", "ppm", "pgm", "pbm"}
DOC_IN = {"docx", "odt", "rtf", "html", "htm", "md", "markdown", "txt", "epub", "tex",
          "rst", "org", "textile"}
DATA_IN = {"csv", "tsv", "json"}

KINDS = (("audio", AUDIO_IN), ("video", VIDEO_IN), ("image", IMAGE_IN),
         ("document", DOC_IN), ("data", DATA_IN))

KIND_LABEL = {"audio": "Audio", "video": "Video", "image": "Picture",
              "document": "Document", "data": "Data table"}

# The program each kind needs (None: Python does it itself).
TOOL = {"audio": "ffmpeg", "video": "ffmpeg", "image": "ffmpeg",
        "document": "pandoc", "data": None}

# Other spellings of the same format.
ALIASES = {"jpeg": "jpg", "jfif": "jpg", "tif": "tiff", "htm": "html", "aif": "aiff",
           "markdown": "md", "oga": "ogg"}

# Every target, in the order the "Convert to" list shows them.
ALL_TARGETS = []
for _group in (AUDIO_OUT, VIDEO_OUT, IMAGE_OUT, DOC_OUT, DATA_OUT):
    for _t in _group:
        if _t not in ALL_TARGETS:
            ALL_TARGETS.append(_t)


def ext_of(path):
    return os.path.splitext(path)[1].lower().lstrip(".")


def normal(ext):
    ext = ext.lower().lstrip(".")
    return ALIASES.get(ext, ext)


def kind_of(path):
    """'audio', 'video', 'image', 'document', 'data', or None if unknown."""
    ext = ext_of(path)
    for kind, exts in KINDS:
        if ext in exts:
            return kind
    return None


def targets_for(path):
    """The formats this file can be converted to (never its own format)."""
    kind = kind_of(path)
    if kind == "audio":
        out = list(AUDIO_OUT)
    elif kind == "video":
        out = VIDEO_OUT + AUDIO_OUT  # a video's sound alone
    elif kind == "image":
        out = list(IMAGE_OUT)
        if ext_of(path) == "gif":
            out += ["mp4", "webm"]  # animated GIF to video
    elif kind == "document":
        out = list(DOC_OUT)
    elif kind == "data":
        out = list(DATA_OUT)
    else:
        return []
    own = normal(ext_of(path))
    return [t for t in out if t != own]


def can_convert(path, target):
    return target in targets_for(path)
