# File Converter

A simple Windows program with two tabs:

- **Convert files**: converts common audio, video, picture, document and data
  files. Add files, pick a format, press **Convert**.
- **PDF pages**: a grid of page pictures. Pick pages, drag them to a new place,
  rotate, delete, combine several PDFs, add pictures as A4 pages, make scanned
  pages searchable (OCR, Norwegian + English), save all or only the picked pages.
  Double-click a page for the viewer: zoom, find text, draw, highlight, write.

Works offline. Dark mode by default; the Light mode / Dark mode button at the
top right switches (remembered). The helper programs are listed at the bottom
only when one is missing.

## PDF pages

- Click a page to pick it; Ctrl+click and Shift+click pick more; Ctrl+A picks all.
- Drag picked pages to move them (a violet line shows where they land).
- The toolbar: Add, Close all | Left, Right (rotate; Ctrl+L / Ctrl+R), Delete |
  Undo (Ctrl+Z, 50 steps) | OCR, and Save picked… / Save PDF… on the right.
  Buttons that can't act right now are greyed out (Rotate and Delete need
  picked pages); resting the mouse on one shows what it does.
  Right-click for Rotate 180°, Move to start/end and the rest.
- **Save PDF…** writes all pages, **Save picked…** only the picked ones (to
  split a PDF). Saving over the file you opened is safe: the program works on
  copies in a temporary folder.
- Pages are copied by qpdf without being redrawn, so text, quality and links
  stay as they were. Bookmarks of the original files are not kept.
- **Make searchable (OCR)** adds invisible text to pages that have none (scans,
  photos) so you can search and copy. Pages that already have text are left
  alone. An OCR'd page becomes a 300 dpi picture with the text on top.
- Pictures (jpg, png, ...) become A4 pages, portrait or landscape by their shape.
- Starting the program with only PDFs (drop on the icon, Send to) opens them in
  this tab.

## Start

- Double-click **Create Desktop Shortcut.bat** once. It puts *File Converter* on
  the desktop and in the right-click **Send to** menu.
- Then start it from the desktop icon, drop files on the icon, or select files in
  Explorer and choose **Send to > File Converter**.
- Without the shortcut: double-click **Start FileConverter.bat**.

Needs Python 3.11 or newer (standard library only). If Python is missing, the
start files offer to install it.

## The page viewer (double-click a page)

Opens in the same tab, like a PDF in a browser. **Pages** or Esc goes back.

- A column of page pictures on the left: click one to go there; the current
  page is marked and kept in view. The button beside **Pages** hides or shows
  it (remembered).
- Page arrows (and Page Up / Page Down) go round: past the last page to page 1
  and back. Type a page number in the box and press Enter to jump there.
- Rotate this page.
- **Select text** like in a browser: drag over words (the cursor turns into a
  text cursor over text); double-click selects a word, Shift+click extends,
  Ctrl+A selects the whole page, Esc clears. Ctrl+C or the copy button copies
  (lines stay lines). Right-click: Copy, **Highlight** (highlighter exactly on
  the selected words, line by line), select/copy all. Works on OCR'd scans too.
  Dragging where there is no text moves the page; the middle button always does.
- Zoom: − / + (Ctrl+wheel, Ctrl+plus/minus), **Width**, **Page** (Ctrl+0).
- **Find** (Ctrl+F): finds text on all pages and boxes each match; Enter for the
  next, Shift+Enter for the previous. Works on OCR'd scans too: this is the way
  to check OCR in the program. The copy button copies the selected text, or the
  whole page's text when nothing is selected.
- **Draw** opens the drawing tools as a second line (closed again by Draw or by
  picking the pointer): highlight (drag over text), pen, line, arrow, box,
  circle, text (click, type, Enter), eraser (click a drawing). Colours, three
  sizes (S, M, L), Undo (Ctrl+Z, shared with the page edits), Clear page.
- In a narrow window the top line shrinks: icons without words first, then the
  rotate and fit-width buttons, then the match arrows (Enter still works).
- Drawings are saved into the PDF when you save (laid over the page with qpdf
  --overlay; text as real, searchable text). Turning a page turns its drawings.
  Highlights are mixed like highlighter ink (multiply), in the viewer and the PDF.
- The grid's thumbnails show the drawings too.

## What it converts

| Kind | From | To | Uses |
|---|---|---|---|
| Audio | mp3, wav, flac, m4a, aac, ogg, opus, aiff, wma, ac3, amr, mka, mp2, caf | mp3, wav, flac, m4a, aac, ogg, opus, aiff, wma | ffmpeg |
| Video | mp4, m4v, mkv, mov, avi, webm, wmv, flv, mpg, ts, mts, m2ts, 3gp, ogv, vob | mp4, mkv, mov, webm, avi, wmv, gif, and any audio format (the sound only) | ffmpeg |
| Picture | jpg, png, webp, bmp, tiff, gif, ico, tga, ppm/pgm/pbm | jpg, png, webp, bmp, tiff, gif, ico, tga (animated gif also to mp4/webm) | ffmpeg |
| Document | docx, odt, rtf, html, md, txt, epub, tex, rst, org, textile | docx, odt, rtf, html, md, txt, epub, tex, rst | pandoc |
| Data table | csv, tsv, json | csv, tsv, json | Python itself |
| Document → PDF | docx, odt, rtf, html, md, txt, epub, tex, rst, org, textile | pdf (A4) | pandoc makes a web page, Microsoft Edge prints it (offline, no window) |
| Picture → PDF | any picture above | pdf (one A4 page) | Python (jpg), ffmpeg (others) |
| PDF | pdf | txt, docx, odt, html, md (the text and paragraphs, not the layout); png, jpg (one picture per page, 150 dpi: "name p1.png", …) | Poppler; scanned pages are read with OCR (Tesseract) |

The PDF tab uses qpdf (pages), Poppler (page pictures, text check) and
Tesseract (OCR). Tesseract's Norwegian language file is kept in
`%LOCALAPPDATA%\FileConverter\tessdata` (with English copied next to it).

All helper programs are free. If one is missing, the window shows an
**Install…** button that opens a console running `winget install` for it (for
Tesseract it also downloads the Norwegian language); press **Check again** (shown
only while something is missing) when it has finished. They are found even before Windows updates the PATH.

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
- PDFs are printed on A4 with Edge, which comes with Windows; web pictures in a
  document are not fetched (nothing goes to the internet).
- A PDF becomes a Word or text file with its words and paragraphs only:
  columns, tables and pictures are not kept (no free tool does that well).

The window opens where you left it: same size, position and maximised
state (on the main screen if its monitor is gone).

Settings (last format and folder, window size and position, dark mode) are kept in
`%LOCALAPPDATA%\FileConverter\settings.json`.

## Files

- `file_converter/formats.py`: known file types and what each can become
- `file_converter/convert.py`: ffmpeg/pandoc commands and the csv/tsv/json code
- `file_converter/tools.py`: finding and installing ffmpeg and pandoc
- `file_converter/app.py`: the window (Tkinter) and the Convert tab
- `file_converter/pdf.py`: PDF pages: open, move, rotate, delete, save (qpdf), page
  pictures (pdftoppm), pictures to A4 PDF, OCR (Tesseract). No window code.
- `file_converter/pdf_tab.py`: the PDF pages tab (page grid, drag and drop)
- `file_converter/viewer.py`: the page viewer (zoom, find, drawing tools)
- `file_converter/marks.py`: drawings and highlights: model, drawing on screen,
  PDF drawing commands
- `file_converter/theme.py`: dark and light mode (adapted from NetFinder)
- `file_converter/widgets.py`: the flat toolbar with icon buttons (Windows'
  Segoe Fluent Icons font) and tooltips
- `file_converter/window_state.py`: remembers window size, position, maximised
  (ported from NetFinder)
- `tools/make_icon.ps1`: builds `icon.ico` (violet tile, two arrows)

## Tests

```
python -m unittest discover -s tests -t .
```

or double-click **Run Tests.bat**.
