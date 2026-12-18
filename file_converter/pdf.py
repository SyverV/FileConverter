"""PDF pages: open, reorder, rotate, delete, combine, add pictures, OCR, save.

No window code here. The pages are a list of Page; saving builds one qpdf
command, which copies pages without re-drawing them (no quality loss).

Every opened file is first copied into a private work folder, so saving over
the original while it is open is safe.
"""
import glob
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
from dataclasses import dataclass, replace

from . import convert, formats, marks, tools

CREATE_NO_WINDOW = 0x08000000
WORK_PREFIX = "FileConverter-pdf-"
A4 = (595.28, 841.89)  # points
IMAGE_EXTS = formats.IMAGE_IN - {"ico"}
THUMB_SIZE = 150  # px, longest side
OCR_DPI = 300
TEXT_CHARS = 10  # a page with at least this much text needs no OCR


class PdfError(Exception):
    """Shown to the user."""


@dataclass(frozen=True)
class Page:
    src: str          # single- or multi-page PDF in the work folder
    number: int       # 1-based page in src
    rotate: int = 0   # added by the user: 0, 90, 180, 270 (clockwise)
    name: str = ""    # original file name, for the label
    orig: int = 0     # page number in the original file
    ocr: bool = False
    marks: tuple = () # drawings and highlights (marks.Mark), saved into the PDF

    @property
    def label(self):
        text = f"{self.name} p. {self.orig or self.number}"
        return text + " (OCR)" if self.ocr else text


def _run(cmd, ok_codes=(0,), text=True):
    try:
        r = subprocess.run(cmd, capture_output=True, text=text, stdin=subprocess.DEVNULL,
                           creationflags=CREATE_NO_WINDOW,
                           **({"encoding": "utf-8", "errors": "replace"} if text else {}))
    except OSError as e:
        raise PdfError(f"Could not start {os.path.basename(cmd[0])}: {e}") from None
    if r.returncode not in ok_codes:
        err = r.stderr if text else r.stderr.decode("utf-8", "replace")
        lines = [ln.strip() for ln in (err or "").splitlines() if ln.strip()]
        raise PdfError(" / ".join(lines[-3:]) or f"{os.path.basename(cmd[0])} failed "
                       f"(code {r.returncode}).")
    return r.stdout


def _need(name):
    exe = tools.find(name)
    if not exe:
        tool = tools.SIBLING.get(name, name)
        raise PdfError(f"{tool} is not installed (needed for {tools.PURPOSE[tool]}).")
    return exe


# ---------------------------------------------------------------- page list edits

def move(pages, indices, gap):
    """Move the pages at indices (kept in order) to the gap before pages[gap]."""
    chosen = sorted(set(i for i in indices if 0 <= i < len(pages)))
    if not chosen:
        return list(pages), []
    moving = [pages[i] for i in chosen]
    rest = [p for i, p in enumerate(pages) if i not in set(chosen)]
    gap = max(0, min(gap, len(pages))) - sum(1 for i in chosen if i < gap)
    result = rest[:gap] + moving + rest[gap:]
    return result, list(range(gap, gap + len(moving)))


def rotate(pages, indices, degrees):
    result = list(pages)
    for i in indices:
        p = result[i]
        result[i] = replace(p, rotate=(p.rotate + degrees) % 360,
                            marks=marks.turn(p.marks, degrees % 360))
    return result


def set_marks(pages, index, new_marks):
    result = list(pages)
    result[index] = replace(result[index], marks=tuple(new_marks))
    return result


def delete(pages, indices):
    gone = set(indices)
    return [p for i, p in enumerate(pages) if i not in gone]


# ---------------------------------------------------------------- work folder

def new_work_dir():
    clean_old_work_dirs()
    return tempfile.mkdtemp(prefix=WORK_PREFIX)


def clean_old_work_dirs(max_age=24 * 3600):
    """Remove work folders left by a copy that crashed (older than a day)."""
    for path in glob.glob(os.path.join(tempfile.gettempdir(), WORK_PREFIX + "*")):
        try:
            if time.time() - os.path.getmtime(path) > max_age:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


def _work_file(work, ext):
    fd, path = tempfile.mkstemp(suffix="." + ext, dir=work)
    os.close(fd)
    return path


# ---------------------------------------------------------------- opening

def page_count(path):
    out = _run([_need("qpdf"), "--show-npages", path], ok_codes=(0, 3))
    try:
        return int(out.strip())
    except ValueError:
        raise PdfError("Could not read the number of pages.") from None


def open_file(path, work):
    """Pages of a PDF or picture file, copied into the work folder."""
    name = os.path.basename(path)
    ext = formats.ext_of(path)
    if ext == "pdf":
        copy = _work_file(work, "pdf")
        shutil.copyfile(path, copy)
        try:
            count = page_count(copy)
        except PdfError as e:
            if "password" in str(e).lower():
                raise PdfError(f"{name} is password-protected.") from None
            raise PdfError(f"{name}: {e}") from None
        return [Page(copy, n, 0, name, n) for n in range(1, count + 1)]
    if ext in IMAGE_EXTS:
        return [Page(picture_to_pdf(path, work), 1, 0, name, 1)]
    raise PdfError(f"{name}: only PDF files and pictures can be added.")


def jpeg_info(data):
    """(width, height, colour components) of a JPEG, read from its header."""
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h, data[i + 9]
        i += 2 + length
    raise PdfError("Not a readable JPEG picture.")


def jpeg_pdf(jpeg, out):
    """A one-page A4 PDF showing the JPEG as large as fits, centred."""
    with open(jpeg, "rb") as f:
        data = f.read()
    w, h, comps = jpeg_info(data)
    space = {1: "/DeviceGray", 3: "/DeviceRGB", 4: "/DeviceCMYK"}.get(comps)
    if not space:
        raise PdfError("Unsupported JPEG colours.")
    pw, ph = A4 if h >= w else (A4[1], A4[0])
    scale = min(pw / w, ph / h)
    dw, dh = w * scale, h * scale
    x, y = (pw - dw) / 2, (ph - dh) / 2
    content = f"q {dw:.2f} 0 0 {dh:.2f} {x:.2f} {y:.2f} cm /Im0 Do Q".encode()
    decode = b" /Decode [1 0 1 0 1 0 1 0]" if comps == 4 else b""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pw:.2f} {ph:.2f}] "
         f"/Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>").encode(),
        (f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace {space} "
         f"/BitsPerComponent 8 /Filter /DCTDecode /Length {len(data)}").encode()
        + decode + b" >>\nstream\n" + data + b"\nendstream",
        f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream",
    ]
    write_pdf(objects, out)


def write_pdf(objects, out):
    """A PDF file from object bodies (object 1 is the catalog)."""
    out_data = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out_data))
        out_data += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out_data)
    out_data += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out_data += f"{off:010d} 00000 n \n".encode()
    out_data += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
                 f"startxref\n{xref}\n%%EOF\n").encode()
    with open(out, "wb") as f:
        f.write(out_data)


def picture_to_pdf(path, work):
    """A picture as a one-page PDF in the work folder (made a JPEG with ffmpeg)."""
    ffmpeg = tools.find("ffmpeg")
    jpg = _work_file(work, "jpg")
    if ffmpeg:
        _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", path,
              "-filter_complex", convert.ON_WHITE, "-frames:v", "1", "-update", "1",
              "-q:v", "2", jpg])
    elif formats.normal(formats.ext_of(path)) == "jpg":
        shutil.copyfile(path, jpg)
    else:
        raise PdfError("ffmpeg is not installed (needed to add pictures other than jpg).")
    out = _work_file(work, "pdf")
    jpeg_pdf(jpg, out)
    os.remove(jpg)
    return out


# ---------------------------------------------------------------- page pictures

def render(src, work, first=1, last=None, size=THUMB_SIZE):
    """{page number: PPM bytes} of pages first..last, longest side `size` px."""
    exe = _need("poppler")
    prefix = tempfile.mkdtemp(dir=work, prefix="thumbs-")
    cmd = [exe, "-scale-to", str(size), "-f", str(first)]
    if last:
        cmd += ["-l", str(last)]
    _run(cmd + [src, os.path.join(prefix, "p")], text=False)
    result = {}
    for path in glob.glob(os.path.join(prefix, "p-*.ppm")):
        m = re.search(r"-(\d+)\.ppm$", path)
        if m:
            with open(path, "rb") as f:
                result[int(m.group(1))] = f.read()
    shutil.rmtree(prefix, ignore_errors=True)
    return result


def _ppm_parts(data):
    m = re.match(rb"P6\s+(?:#[^\n]*\n\s*)*(\d+)\s+(\d+)\s+(\d+)\s", data)
    if not m:
        raise PdfError("Unreadable page picture.")
    return int(m.group(1)), int(m.group(2)), data[m.end():]


def rotate_ppm(data, degrees):
    """The PPM picture turned clockwise by 0, 90, 180 or 270 degrees."""
    degrees %= 360
    if not degrees:
        return data
    w, h, pixels = _ppm_parts(data)
    px = [pixels[i:i + 3] for i in range(0, w * h * 3, 3)]
    rows = [px[r * w:(r + 1) * w] for r in range(h)]
    if degrees == 180:
        new = [row[::-1] for row in rows[::-1]]
    elif degrees == 90:
        new = [list(col) for col in zip(*rows[::-1])]
    else:
        new = [list(col) for col in zip(*rows)][::-1]
    nh, nw = len(new), len(new[0]) if new else 0
    return b"P6\n%d %d\n255\n" % (nw, nh) + b"".join(b"".join(r) for r in new)


# ---------------------------------------------------------------- saving

def qpdf_args(pages, out):
    """qpdf arguments that write pages (in order, rotated) to out."""
    if not pages:
        raise PdfError("There are no pages to save.")
    args = ["--empty", "--pages"]
    i = 0
    while i < len(pages):  # runs of following pages from one file: "a.pdf 3-7"
        src, start = pages[i].src, pages[i].number
        j = i
        while (j + 1 < len(pages) and pages[j + 1].src == src
               and pages[j + 1].number == pages[j].number + 1):
            j += 1
        end = pages[j].number
        args += [src, str(start) if start == end else f"{start}-{end}"]
        i = j + 1
    args.append("--")
    by_angle = {}
    for n, p in enumerate(pages, 1):
        if p.rotate:
            by_angle.setdefault(p.rotate, []).append(str(n))
    for angle, nums in sorted(by_angle.items()):
        args.append(f"--rotate=+{angle}:{','.join(nums)}")
    return args + [out]


def save(pages, out, work):
    """Write the pages to out (replaced only when the new file is complete).

    Drawings and highlights are laid over their pages with qpdf --overlay.
    """
    qpdf = _need("qpdf")
    tmp = _work_file(work, "pdf")
    argfile = _work_file(work, "txt")  # no command-line length limit
    extra = []
    with open(argfile, "w", encoding="utf-8") as f:
        f.write("\n".join(qpdf_args(pages, tmp)) + "\n")
    try:
        _run([qpdf, "@" + argfile], ok_codes=(0, 3))  # 3: finished with warnings
        marked = [(n, p.marks) for n, p in enumerate(pages, 1) if p.marks]
        if marked:
            overlay, stamped = _work_file(work, "pdf"), _work_file(work, "pdf")
            extra += [overlay, stamped]
            boxes = page_boxes(tmp)
            write_overlay([(boxes[n], m) for n, m in marked], overlay)
            _run([qpdf, tmp, "--overlay", overlay,
                  "--to=" + ",".join(str(n) for n, _ in marked),
                  f"--from=1-{len(marked)}", "--", stamped], ok_codes=(0, 3))
            tmp, extra[-1] = stamped, tmp
        if not os.path.getsize(tmp):
            raise PdfError("The result was empty.")
        folder = os.path.dirname(os.path.abspath(out))
        final_tmp = os.path.join(folder, f".saving-{os.getpid()}-{os.path.basename(out)}")
        shutil.copyfile(tmp, final_tmp)
        try:
            os.replace(final_tmp, out)
        except OSError:
            os.remove(final_tmp)
            raise PdfError(f"Could not write {os.path.basename(out)}. "
                           "Is it open in another program?") from None
    finally:
        for path in [tmp, argfile] + extra:
            try:
                os.remove(path)
            except OSError:
                pass


def write_overlay(pages, out):
    """A PDF with one page per (box, marks): the marks drawn where they belong.

    Each overlay page is upright and the size of the page as shown: qpdf
    --overlay turns it to match a page's /Rotate and places it on its CropBox
    (checked with pages turned 0/90/180/270, in the file and by the user).
    """
    upright = []
    for (crop, rot), mark_list in pages:
        w, h = crop[2] - crop[0], crop[3] - crop[1]
        if rot % 180:
            w, h = h, w
        upright.append(((0.0, 0.0, w, h), 0, mark_list))
    pages = [((c, r), m) for c, r, m in upright]
    n = len(pages)
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               ("<< /Type /Pages /Kids [%s] /Count %d >>" % (
                   " ".join(f"{6 + 2 * i} 0 R" for i in range(n)), n)).encode(),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
               b"/Encoding /WinAnsiEncoding >>",
               (f"<< /Type /ExtGState /ca {marks.HIGHLIGHT_ALPHA} /CA {marks.HIGHLIGHT_ALPHA} "
                f"/BM /Multiply >>").encode(),
               b"<< /Type /ExtGState /ca 1 /CA 1 /BM /Normal >>"]
    for i, ((crop, rot), mark_list) in enumerate(pages):
        content = marks.pdf_ops(mark_list, crop, rot)
        x0, y0, x1, y1 = crop
        objects.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [{x0:.2f} {y0:.2f} "
                        f"{x1:.2f} {y1:.2f}] /Resources << /Font << /F1 3 0 R >> "
                        f"/ExtGState << /GSh 4 0 R /GSn 5 0 R >> >> "
                        f"/Contents {7 + 2 * i} 0 R >>").encode())
        objects.append(f"<< /Length {len(content)} >>\nstream\n".encode() + content
                       + b"\nendstream")
    write_pdf(objects, out)


# ---------------------------------------------------------------- page facts

def _pdfinfo():
    poppler = _need("poppler")
    return os.path.join(os.path.dirname(poppler), "pdfinfo.exe")


def page_boxes(path, first=1, last=None):
    """{page: ((x0, y0, x1, y1) CropBox, /Rotate)} from pdfinfo."""
    last = last or page_count(path)
    out = _run([_pdfinfo(), "-box", "-f", str(first), "-l", str(last), path])
    crops, rots = {}, {}
    for m in re.finditer(r"^Page\s+(\d+) CropBox:\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+"
                         r"([-\d.]+)", out, re.M):
        crops[int(m.group(1))] = tuple(float(m.group(k)) for k in range(2, 6))
    for m in re.finditer(r"^Page\s+(\d+) rot:\s+(\d+)", out, re.M):
        rots[int(m.group(1))] = int(m.group(2))
    return {n: (crops[n], rots.get(n, 0)) for n in crops}


_display_cache = {}


def display_file(page, work):
    """(PDF, page number) that shows the page as the user sees it (turned)."""
    if not page.rotate:
        return page.src, page.number
    key = (page.src, page.number, page.rotate)
    path = _display_cache.get(key)
    if not path or not os.path.isfile(path):
        path = _work_file(work, "pdf")
        _run([_need("qpdf"), "--empty", "--pages", page.src, str(page.number), "--",
              f"--rotate=+{page.rotate}:1", path], ok_codes=(0, 3))
        _display_cache[key] = path
    return path, (1 if page.rotate else page.number)


_size_cache = {}


def page_size(page, work):
    """(width, height) in points of the page as shown."""
    key = (page.src, page.number, page.rotate)
    if key not in _size_cache:
        path, n = display_file(page, work)
        crop, rot = page_boxes(path, n, n)[n]
        w, h = crop[2] - crop[0], crop[3] - crop[1]
        _size_cache[key] = (h, w) if rot % 180 else (w, h)
    return _size_cache[key]


def render_page(page, work, dpi):
    """PPM picture of the page as shown, at dpi."""
    path, n = display_file(page, work)
    folder = tempfile.mkdtemp(dir=work, prefix="view-")
    try:
        base = os.path.join(folder, "p")
        _run([_need("poppler"), "-r", f"{dpi:.2f}", "-f", str(n), "-l", str(n),
              "-singlefile", path, base], text=False)
        with open(base + ".ppm", "rb") as f:
            return f.read()
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def words(page, work):
    """[(word, (u0, v0, u1, v1), line)] of the page's text in reading order, placed
    0..1 on the page as shown; line counts the text lines (for copying)."""
    path, n = display_file(page, work)
    html = _run([_need("pdftotext"), "-bbox-layout", "-enc", "UTF-8", "-f", str(n),
                 "-l", str(n), path, "-"])
    # Word positions are on the turned page, but <page width/height> is the
    # unturned size, so divide by the size as shown (checked at 0/90/180/270).
    pw, ph = page_size(page, work)
    result = []
    line = -1
    for tag in re.finditer(r'<line |<word xMin="([\d.-]+)" yMin="([\d.-]+)" '
                           r'xMax="([\d.-]+)" yMax="([\d.-]+)">(.*?)</word>', html):
        if tag.group(0) == "<line ":
            line += 1
            continue
        x0, y0, x1, y1 = (float(tag.group(k)) for k in range(1, 5))
        text = (tag.group(5).replace("&lt;", "<").replace("&gt;", ">")
                .replace("&quot;", '"').replace("&#39;", "'").replace("&amp;", "&"))
        result.append((text, (x0 / pw, y0 / ph, x1 / pw, y1 / ph), max(line, 0)))
    return result


def selected_text(word_list):
    """The words as text: spaces within a line, a new line between lines."""
    out, last = [], None
    for w in word_list:
        line = w[2] if len(w) > 2 else 0
        if last is not None:
            out.append("\n" if line != last else " ")
        out.append(w[0])
        last = line
    return "".join(out)


def line_boxes(word_list):
    """One box per text line covering its words (for highlighting a selection)."""
    lines = {}
    for w in word_list:
        u0, v0, u1, v1 = w[1]
        key = w[2] if len(w) > 2 else 0
        b = lines.get(key)
        lines[key] = (u0, v0, u1, v1) if b is None else (
            min(b[0], u0), min(b[1], v0), max(b[2], u1), max(b[3], v1))
    return list(lines.values())


def page_text(page, work):
    path, n = display_file(page, work)
    return _run([_need("pdftotext"), "-layout", "-enc", "UTF-8", "-f", str(n), "-l", str(n),
                 path, "-"]).strip("\f\n ")


def find(word_list, query):
    """Boxes of each place the query appears: [[box, ...], ...] (one box per word)."""
    q = query.casefold().split()
    if not q:
        return []
    texts = [w[0].casefold() for w in word_list]
    hits = []
    for i in range(len(texts) - len(q) + 1):
        if len(q) == 1:
            ok = q[0] in texts[i]
        else:
            ok = (texts[i].endswith(q[0]) and texts[i + len(q) - 1].startswith(q[-1])
                  and all(texts[i + k] == q[k] for k in range(1, len(q) - 1)))
        if ok:
            hits.append([w[1] for w in word_list[i:i + len(q)]])
    return hits


# ---------------------------------------------------------------- OCR

def has_text(page):
    out = _run([_need("pdftotext"), "-f", str(page.number), "-l", str(page.number),
                "-enc", "UTF-8", page.src, "-"])
    return len("".join(out.split())) >= TEXT_CHARS


def ocr_page(page, work, should_stop=lambda: False):
    """The page with invisible, searchable text added, or None if it has text already.

    The page becomes a 300 dpi picture with Tesseract's text layer on top, so
    only pages without text (scans, photos) are changed.
    """
    tesseract = _need("tesseract")
    if has_text(page):
        return None
    folder, langs = tools.ocr_languages()
    if not langs:
        raise PdfError("Tesseract has no Norwegian or English language installed.")
    img_dir = tempfile.mkdtemp(dir=work, prefix="ocr-")
    try:
        base = os.path.join(img_dir, "page")
        _run([_need("poppler"), "-r", str(OCR_DPI), "-jpeg", "-jpegopt", "quality=85",
              "-f", str(page.number), "-l", str(page.number), "-singlefile",
              page.src, base])
        if should_stop():
            return None
        out_base = os.path.join(img_dir, "ocr")
        # Settings given directly: the "pdf" config file lives in Tesseract's own
        # tessdata folder, not in ours, and a missing one still exits with 0.
        _run([tesseract, base + ".jpg", out_base, "--tessdata-dir", folder, "-l", langs,
              "--dpi", str(OCR_DPI), "-c", "tessedit_create_pdf=1",
              "-c", "tessedit_create_txt=0"])
        made = out_base + ".pdf"
        if not os.path.isfile(made) or not os.path.getsize(made):
            raise PdfError(f"OCR of page {page.orig or page.number} made no PDF.")
        result = _work_file(work, "pdf")
        shutil.move(made, result)
        return replace(page, src=result, number=1, ocr=True)
    finally:
        shutil.rmtree(img_dir, ignore_errors=True)
