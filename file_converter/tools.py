"""Finding ffmpeg and pandoc, and installing them with winget when missing.

A program installed by winget is not on this window's PATH until the program
restarts, so the usual winget and install folders are searched as well.
"""
import glob
import os
import shutil
import subprocess

# winget package ids
PACKAGES = {"ffmpeg": "Gyan.FFmpeg", "pandoc": "JohnMacFarlane.Pandoc"}

PURPOSE = {"ffmpeg": "audio, video and pictures", "pandoc": "documents"}

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_CONSOLE = 0x00000010


def _candidates(name, env):
    local = env.get("LOCALAPPDATA", "")
    programs = [env.get("ProgramFiles", r"C:\Program Files"),
                env.get("ProgramFiles(x86)", r"C:\Program Files (x86)")]
    exe = name + ".exe"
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
    else:
        for p in programs:
            yield os.path.join(p, "ffmpeg", "bin", exe)
        yield os.path.join(r"C:\ffmpeg", "bin", exe)


def find(name, env=None):
    """Full path of ffmpeg, ffprobe or pandoc, or None."""
    env = os.environ if env is None else env
    found = shutil.which(name, path=env.get("PATH"))
    if found:
        return found
    if name == "ffprobe":
        ffmpeg = find("ffmpeg", env)
        if ffmpeg:
            probe = os.path.join(os.path.dirname(ffmpeg), "ffprobe.exe")
            return probe if os.path.isfile(probe) else None
        return None
    for path in _candidates(name, env):
        if os.path.isfile(path):
            return path
    return None


def install_command(name):
    return f"winget install --id {PACKAGES[name]} --exact"


def install_in_console(name):
    """Open a console window that runs winget; the user answers its questions there."""
    command = (f"echo Installing {name} with winget... & echo. & "
               f"{install_command(name)} & echo. & "
               f"echo When it has finished, press Check again in File Converter. & pause")
    subprocess.Popen(["cmd", "/c", command], creationflags=CREATE_NEW_CONSOLE)
