# File Converter

A simple Windows program that converts common audio, video, picture, document
and data files. Add files, pick a format, press **Convert**. Works offline.

## Start

- Double-click **Create Desktop Shortcut.bat** once. It puts *File Converter* on
  the desktop and in the right-click **Send to** menu.
- Then start it from the desktop icon, drop files on the icon, or select files in
  Explorer and choose **Send to > File Converter**.
- Without the shortcut: double-click **Start FileConverter.bat**.

Needs Python 3.11 or newer (standard library only). If Python is missing, the
start files offer to install it.

## What it converts

| Kind | From | To | Uses |
|---|---|---|---|
| Audio | mp3, wav, flac, m4a, aac, ogg, opus, aiff, wma, ac3, amr, mka, mp2, caf | mp3, wav, flac, m4a, aac, ogg, opus, aiff, wma | ffmpeg |
| Video | mp4, m4v, mkv, mov, avi, webm, wmv, flv, mpg, ts, mts, m2ts, 3gp, ogv, vob | mp4, mkv, mov, webm, avi, wmv, gif, and any audio format (the sound only) | ffmpeg |
| Picture | jpg, png, webp, bmp, tiff, gif, ico, tga, ppm/pgm/pbm | jpg, png, webp, bmp, tiff, gif, ico, tga (animated gif also to mp4/webm) | ffmpeg |
| Document | docx, odt, rtf, html, md, txt, epub, tex, rst, org, textile | docx, odt, rtf, html, md, txt, epub, tex, rst | pandoc |
| Data table | csv, tsv, json | csv, tsv, json | Python itself |

ffmpeg and pandoc are free programs. If one is missing, the window shows an
**Install…** button that opens a console running `winget install` for it; press
**Check again** when it has finished. They are found even before Windows
updates the PATH.

## Rules it follows

- Never overwrites: if `song.mp3` exists, it writes `song (1).mp3`.
- Writes to a temporary file first, so a cancelled or failed conversion leaves
  nothing behind.
- Saves next to each file, or in one folder you choose.
- Audio: 24-bit sources stay 24-bit in wav/aiff; tags are kept.
- Pictures: transparent parts become white in jpg and bmp.
- Video: H.264 + AAC for mp4/mov/mkv, VP9 + Opus for webm.
- CSV is written for Excel with Norwegian settings: `;` between columns, UTF-8
  with BOM. CSV input with `,` `;` tab or `|` is detected; old Windows-1252
  files (æøå) are read correctly.
- PDF output is not included (it would need LaTeX or LibreOffice).

Settings (last format and folder, window size) are kept in
`%LOCALAPPDATA%\FileConverter\settings.json`.

## Files

- `file_converter/formats.py`: known file types and what each can become
- `file_converter/convert.py`: ffmpeg/pandoc commands and the csv/tsv/json code
- `file_converter/tools.py`: finding and installing ffmpeg and pandoc
- `file_converter/app.py`: the window (Tkinter)
- `tools/make_icon.ps1`: builds `icon.ico` (violet tile, two arrows)

## Tests

```
python -m unittest discover -s tests -t .
```

or double-click **Run Tests.bat**.
