"""Finding the helper programs, and installing them with winget when missing.

A program installed by winget is not on this window's PATH until the program
restarts, so the usual winget and install folders are searched as well.

Tools: ffmpeg (audio, video, pictures), pandoc (documents), qpdf (PDF pages),
poppler (pdftoppm/pdftotext: page pictures and text), tesseract (OCR).
"""
import glob
import os
import shutil
import subprocess

# tool -> winget package id
PACKAGES = {"ffmpeg": "Gyan.FFmpeg", "pandoc": "JohnMacFarlane.Pandoc",
            "qpdf": "QPDF.QPDF", "poppler": "oschwartz10612.Poppler",
            "tesseract": "tesseract-ocr.tesseract", "edge": "Microsoft.Edge"}

PURPOSE = {"ffmpeg": "audio, video and pictures", "pandoc": "documents",
           "qpdf": "PDF pages", "poppler": "reading PDFs", "tesseract": "OCR",
           "edge": "making PDFs"}

# tool -> its main program; other programs that come with a tool
EXE = {"poppler": "pdftoppm", "edge": "msedge"}
SIBLING = {"ffprobe": "ffmpeg", "pdftotext": "poppler"}

# OCR languages (Tesseract names) and where their files come from
OCR_LANGS = ("nor", "eng")
TESSDATA_URL = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/{}.traineddata"

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_CONSOLE = 0x00000010


def _candidates(name, env):
    local = env.get("LOCALAPPDATA", "")
    programs = [env.get("ProgramFiles", r"C:\Program Files"),
                env.get("ProgramFiles(x86)", r"C:\Program Files (x86)")]
    exe = EXE.get(name, name) + ".exe"
    if local:
        yield os.path.join(local, "Microsoft", "WinGet", "Links", exe)
        pattern = os.path.join(local, "Microsoft", "WinGet", "Packages",
                               PACKAGES.get(name, name) + "*", "**", exe)
        yield from sorted(glob.glob(pattern, recursive=True), reverse=True)
    if name == "pandoc":
        if local:
            yield os.path.join(local, "Pandoc", exe)
        for p in programs:
            yield os.path.join(p, "Pandoc", exe)
    elif name == "qpdf":
        for p in programs:
            yield from sorted(glob.glob(os.path.join(p, "qpdf*", "bin", exe)), reverse=True)
    elif name == "edge":  # comes with Windows
        for p in programs:
            yield os.path.join(p, "Microsoft", "Edge", "Application", exe)
    elif name == "tesseract":
        if local:
            yield os.path.join(local, "Programs", "Tesseract-OCR", exe)
        for p in programs:
            yield os.path.join(p, "Tesseract-OCR", exe)
    elif name == "ffmpeg":
        for p in programs:
            yield os.path.join(p, "ffmpeg", "bin", exe)
        yield os.path.join(r"C:\ffmpeg", "bin", exe)


def find(name, env=None):
    """Full path of a tool's program (ffmpeg, ffprobe, pandoc, qpdf, poppler,
    pdftotext, tesseract), or None."""
    env = os.environ if env is None else env
    if name in SIBLING:
        main = find(SIBLING[name], env)
        if main:
            path = os.path.join(os.path.dirname(main), name + ".exe")
            return path if os.path.isfile(path) else None
        return None
    found = shutil.which(EXE.get(name, name), path=env.get("PATH"))
    if found:
        return found
    for path in _candidates(name, env):
        if os.path.isfile(path):
            return path
    return None


# ---------------------------------------------------------------- OCR languages

def tessdata_dir(env=None):
    """Our own Tesseract language folder (Program Files needs admin rights)."""
    env = os.environ if env is None else env
    base = env.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "FileConverter", "tessdata")


def ocr_languages(env=None):
    """(language folder, "nor+eng") with the languages that are there, or (None, "").

    Copies the languages Tesseract came with into our folder, so one folder holds all.
    """
    exe = find("tesseract", env)
    if not exe:
        return None, ""
    ours = tessdata_dir(env)
    theirs = os.path.join(os.path.dirname(exe), "tessdata")
    for lang in OCR_LANGS + ("osd",):
        mine = os.path.join(ours, lang + ".traineddata")
        src = os.path.join(theirs, lang + ".traineddata")
        if not os.path.isfile(mine) and os.path.isfile(src):
            try:
                os.makedirs(ours, exist_ok=True)
                shutil.copyfile(src, mine)
            except OSError:
                pass
    have = [lang for lang in OCR_LANGS
            if os.path.isfile(os.path.join(ours, lang + ".traineddata"))]
    if have:
        return ours, "+".join(have)
    have = [lang for lang in OCR_LANGS
            if os.path.isfile(os.path.join(theirs, lang + ".traineddata"))]
    return (theirs, "+".join(have)) if have else (None, "")


# ---------------------------------------------------------------- installing

def install_command(name):
    return f"winget install --id {PACKAGES[name]} --exact"


def install_in_console(name):
    """Open a console window that runs winget; the user answers its questions there."""
    command = (f"echo Installing {name} with winget... & echo. & "
               f"{install_command(name)} & echo. & ")
    if name == "tesseract":
        folder = tessdata_dir()
        for lang in OCR_LANGS:
            target = os.path.join(folder, lang + ".traineddata")
            command += (f"echo Getting the {lang} OCR language... & "
                        f"powershell -NoProfile -Command \"New-Item -ItemType Directory -Force "
                        f"'{folder}' | Out-Null; Invoke-WebRequest -UseBasicParsing "
                        f"'{TESSDATA_URL.format(lang)}' -OutFile '{target}'\" & ")
    command += "echo. & echo When it has finished, press Check again in File Converter. & pause"
    subprocess.Popen(["cmd", "/c", command], creationflags=CREATE_NEW_CONSOLE)
