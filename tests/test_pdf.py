import os
import re
import shutil
import subprocess
import tempfile
import unittest

from file_converter import pdf, tools


def text_pdf(path, labels, rotate=None):
    """A small PDF with one page per label (the label written on the page)."""
    rotate = rotate or {}
    n = len(labels)
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [%s] /Count %d >>" % (
                " ".join(f"{4 + 2 * i} 0 R" for i in range(n)), n),
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, label in enumerate(labels):
        stream = f"BT /F1 36 Tf 72 700 Td ({label}) Tj ET".encode()
        rot = f" /Rotate {rotate[i]}" if i in rotate else ""
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842]{rot} "
                    f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>")
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream.decode()}\nendstream")
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for k, body in enumerate(objs, 1):
        offsets.append(len(data))
        data += f"{k} 0 obj\n{body}\nendobj\n".encode()
    xref = len(data)
    data += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    data += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    data += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    with open(path, "wb") as f:
        f.write(data)
    return path


def page_texts(path):
    out = subprocess.run([tools.find("pdftotext"), "-enc", "UTF-8", path, "-"],
                         capture_output=True, text=True, encoding="utf-8").stdout
    return [t.strip() for t in out.split("\f") if t.strip()]


def rotations(path):
    """Each page's rotation, as Poppler's pdfinfo reports it."""
    pdfinfo = os.path.join(os.path.dirname(tools.find("poppler")), "pdfinfo.exe")
    out = subprocess.run([pdfinfo, "-f", "1", "-l", "999", path],
                         capture_output=True, text=True).stdout
    return [int(m) for m in re.findall(r"^Page\s+\d+ rot:\s+(\d+)", out, re.M)]


def P(n, rot=0):
    return pdf.Page("a.pdf", n, rot, "a.pdf", n)


class EditTests(unittest.TestCase):
    def test_move_forward_and_back(self):
        pages = [P(i) for i in range(1, 6)]
        moved, sel = pdf.move(pages, {0, 1}, 4)  # 1,2 before 5
        self.assertEqual([p.number for p in moved], [3, 4, 1, 2, 5])
        self.assertEqual(sel, [2, 3])
        moved, sel = pdf.move(pages, {4}, 0)
        self.assertEqual([p.number for p in moved], [5, 1, 2, 3, 4])
        self.assertEqual(sel, [0])
        moved, _ = pdf.move(pages, {1, 3}, 5)  # to the end, order kept
        self.assertEqual([p.number for p in moved], [1, 3, 5, 2, 4])

    def test_move_onto_itself_changes_nothing(self):
        pages = [P(i) for i in range(1, 4)]
        self.assertEqual(pdf.move(pages, {1}, 1)[0], pages)
        self.assertEqual(pdf.move(pages, {1}, 2)[0], pages)

    def test_rotate_and_delete(self):
        pages = [P(1), P(2, 270)]
        pages = pdf.rotate(pages, {0, 1}, 90)
        self.assertEqual([p.rotate for p in pages], [90, 0])
        pages = pdf.rotate(pages, {0}, -90)
        self.assertEqual(pages[0].rotate, 0)
        self.assertEqual([p.number for p in pdf.delete(pages, {0})], [2])

    def test_qpdf_args_group_runs_and_rotations(self):
        pages = [pdf.Page("a", 1), pdf.Page("a", 2, 90), pdf.Page("a", 3), pdf.Page("b", 1, 90),
                 pdf.Page("a", 5, 180), pdf.Page("a", 4)]
        args = pdf.qpdf_args(pages, "out.pdf")
        self.assertEqual(args, ["--empty", "--pages", "a", "1-3", "b", "1", "a", "5", "a", "4",
                                "--", "--rotate=+90:2,4", "--rotate=+180:5", "out.pdf"])

    def test_no_pages(self):
        with self.assertRaises(pdf.PdfError):
            pdf.qpdf_args([], "out.pdf")

    def test_rotate_ppm(self):
        # 2x1 picture: red, green
        ppm = b"P6\n2 1\n255\n" + b"\xff\x00\x00" + b"\x00\xff\x00"
        cw = pdf.rotate_ppm(ppm, 90)
        self.assertEqual(cw, b"P6\n1 2\n255\n" + b"\xff\x00\x00" + b"\x00\xff\x00")
        ccw = pdf.rotate_ppm(ppm, 270)
        self.assertEqual(ccw, b"P6\n1 2\n255\n" + b"\x00\xff\x00" + b"\xff\x00\x00")
        self.assertEqual(pdf.rotate_ppm(ppm, 180),
                         b"P6\n2 1\n255\n" + b"\x00\xff\x00" + b"\xff\x00\x00")
        self.assertEqual(pdf.rotate_ppm(ppm, 360), ppm)

    def test_labels(self):
        self.assertEqual(pdf.Page("x", 1, 0, "Report.pdf", 3).label, "Report.pdf p. 3")
        self.assertTrue(pdf.Page("x", 1, 0, "R.pdf", 3, ocr=True).label.endswith("(OCR)"))


class JpegTests(unittest.TestCase):
    def test_jpeg_info_and_pdf(self):
        # smallest valid-looking header: SOI, SOF0 (8 bit, h=20, w=30, 3 comps)
        jpg = (b"\xff\xd8" + b"\xff\xe0\x00\x04ab" +
               b"\xff\xc0\x00\x11\x08\x00\x14\x00\x1e\x03" + b"\x00" * 9 + b"\xff\xd9")
        self.assertEqual(pdf.jpeg_info(jpg), (30, 20, 3))
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        src = os.path.join(d, "a.jpg")
        with open(src, "wb") as f:
            f.write(jpg)
        out = os.path.join(d, "a.pdf")
        pdf.jpeg_pdf(src, out)
        data = open(out, "rb").read()
        self.assertIn(b"/MediaBox [0 0 841.89 595.28]", data)  # wide picture: landscape A4
        self.assertIn(b"/DCTDecode", data)
        xref = int(data.rsplit(b"startxref\n", 1)[1].split(b"\n")[0])
        self.assertTrue(data[xref:].startswith(b"xref"))

    def test_not_jpeg(self):
        with self.assertRaises(pdf.PdfError):
            pdf.jpeg_info(b"\x89PNG....")


@unittest.skipUnless(tools.find("qpdf") and tools.find("poppler"), "needs qpdf and Poppler")
class RealPdfTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.work = pdf.new_work_dir()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)

    def test_reorder_rotate_delete_combine_save(self):
        a = text_pdf(os.path.join(self.dir, "a.pdf"), ["A1", "A2", "A3", "A4"], rotate={1: 90})
        b = text_pdf(os.path.join(self.dir, "b.pdf"), ["B1", "B2"])
        pages = pdf.open_file(a, self.work) + pdf.open_file(b, self.work)
        self.assertEqual([p.label for p in pages][:2], ["a.pdf p. 1", "a.pdf p. 2"])
        pages, _ = pdf.move(pages, {4}, 0)            # B1 first
        pages = pdf.delete(pages, {2})                 # drop A2 (rotated 90 in the file)
        pages = pdf.rotate(pages, {1}, 90)             # turn A1
        pages = pdf.rotate(pages, {4}, -90)            # turn B2 left
        out = os.path.join(self.dir, "out.pdf")
        pdf.save(pages, out, self.work)
        self.assertEqual(page_texts(out), ["B1", "A1", "A3", "A4", "B2"])
        self.assertEqual(rotations(out), [0, 90, 0, 0, 270])

    def test_rotation_adds_to_existing(self):
        a = text_pdf(os.path.join(self.dir, "a.pdf"), ["A1", "A2"], rotate={1: 90})
        pages = pdf.rotate(pdf.open_file(a, self.work), {1}, 90)
        out = os.path.join(self.dir, "out.pdf")
        pdf.save(pages, out, self.work)
        self.assertEqual(rotations(out), [0, 180])

    def test_save_over_the_open_file(self):
        a = text_pdf(os.path.join(self.dir, "a.pdf"), ["A1", "A2", "A3"])
        pages = pdf.open_file(a, self.work)
        pdf.save(pdf.delete(pages, {0}), a, self.work)
        self.assertEqual(page_texts(a), ["A2", "A3"])
        pdf.save(pages, a, self.work)  # the work copies still hold all three pages
        self.assertEqual(page_texts(a), ["A1", "A2", "A3"])
        self.assertEqual(sorted(os.listdir(self.dir)), ["a.pdf"])  # no leftovers

    def test_thumbnails(self):
        a = text_pdf(os.path.join(self.dir, "a.pdf"), ["A1", "A2", "A3"])
        page = pdf.open_file(a, self.work)[0]
        images = pdf.render(page.src, self.work, 1, 3)
        self.assertEqual(sorted(images), [1, 2, 3])
        w, h, _ = pdf._ppm_parts(images[1])
        self.assertEqual(max(w, h), pdf.THUMB_SIZE)
        self.assertGreater(h, w)  # A4 portrait

    def test_bad_file(self):
        bad = os.path.join(self.dir, "bad.pdf")
        with open(bad, "wb") as f:
            f.write(b"not a pdf")
        with self.assertRaises(pdf.PdfError):
            pdf.open_file(bad, self.work)
        with self.assertRaises(pdf.PdfError):
            pdf.open_file(os.path.join(self.dir, "notes.txt"), self.work)

    @unittest.skipUnless(tools.find("ffmpeg"), "needs ffmpeg")
    def test_picture_becomes_a4_page(self):
        png = os.path.join(self.dir, "photo.png")
        subprocess.run([tools.find("ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=400x300", "-frames:v", "1", png], check=True)
        pages = pdf.open_file(png, self.work)
        self.assertEqual(len(pages), 1)
        out = os.path.join(self.dir, "out.pdf")
        pdf.save(pages, out, self.work)
        self.assertEqual(pdf.page_count(out), 1)
        self.assertIn(b"/MediaBox [0 0 841.89 595.28]", open(pages[0].src, "rb").read())

    def test_has_text(self):
        a = text_pdf(os.path.join(self.dir, "a.pdf"), ["Service report page"])
        self.assertTrue(pdf.has_text(pdf.open_file(a, self.work)[0]))

    @unittest.skipUnless(tools.find("tesseract") and tools.find("ffmpeg"),
                         "needs Tesseract and ffmpeg")
    def test_ocr_scanned_page(self):
        # a "scan": a picture of text, with no text in the PDF
        png = os.path.join(self.dir, "scan.png")
        font = "C\\:/Windows/Fonts/arial.ttf"
        subprocess.run([tools.find("ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
                        "color=white:size=1240x1754", "-vf",
                        f"drawtext=fontfile='{font}':text='Forsterker reparert':"
                        "fontsize=90:x=100:y=200", "-frames:v", "1", png], check=True)
        page = pdf.open_file(png, self.work)[0]
        self.assertFalse(pdf.has_text(page))
        new = pdf.ocr_page(page, self.work)
        self.assertTrue(new.ocr)
        self.assertTrue(pdf.has_text(new))
        out = os.path.join(self.dir, "out.pdf")
        pdf.save([new], out, self.work)
        self.assertIn("Forsterker", page_texts(out)[0])
        self.assertIsNone(pdf.ocr_page(new, self.work))  # has text now: left alone


if __name__ == "__main__":
    unittest.main()
