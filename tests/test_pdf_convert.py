"""PDF in the Convert tab: documents and pictures to PDF, PDF to text,
documents and pictures (scans read with OCR)."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from unittest import mock

from file_converter import convert, formats, tools
from tests.test_pdf import page_texts, text_pdf


class PdfFormatTests(unittest.TestCase):
    def test_targets(self):
        self.assertEqual(formats.kind_of("a.PDF"), "pdf")
        self.assertIn("pdf", formats.targets_for("a.docx"))
        self.assertIn("pdf", formats.targets_for("a.png"))
        self.assertNotIn("pdf", formats.targets_for("a.pdf"))
        self.assertEqual(set(formats.targets_for("a.pdf")),
                         {"txt", "docx", "odt", "html", "md", "png", "jpg"})

    def test_tools_needed(self):
        self.assertEqual(formats.tools_for("a.docx", "pdf"), ["pandoc", "edge"])
        self.assertEqual(formats.tools_for("a.jpg", "pdf"), [])  # Python alone
        self.assertEqual(formats.tools_for("a.png", "pdf"), ["ffmpeg"])
        self.assertEqual(formats.tools_for("a.pdf", "txt"), ["poppler"])
        self.assertEqual(formats.tools_for("a.pdf", "docx"), ["poppler", "pandoc"])

    def test_paragraphs(self):
        html = convert._paragraphs_html(["Line one\nstill one\n\nTwo <b>", "Page 2"])
        self.assertIn("<p>Line one still one</p>", html)
        self.assertIn("<p>Two &lt;b&gt;</p>", html)
        self.assertIn("page-break-after", html)
        self.assertNotIn("<title>", html)
        self.assertIn("<title>x</title>", convert._paragraphs_html(["a"], "x"))

    def test_missing_edge_is_named(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        src = os.path.join(d, "a.md")
        with open(src, "w") as f:
            f.write("# Hi")
        c = convert.Converter(find=lambda name: None if name == "edge" else "x.exe")
        with self.assertRaisesRegex(convert.ConvertError, "Microsoft Edge is not installed"):
            c.convert(src, "pdf")


@unittest.skipUnless(tools.find("poppler"), "needs Poppler")
class RealPdfConvertTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.c = convert.Converter()

    def pages(self, n):
        return text_pdf(os.path.join(self.dir, "Manual.pdf"), [f"Chapter {i}" for i in
                                                               range(1, n + 1)])

    def test_pdf_to_text(self):
        out = self.c.convert(self.pages(2), "txt")
        with open(out, encoding="utf-8") as f:
            self.assertEqual(f.read().split(), ["Chapter", "1", "Chapter", "2"])

    def test_pdf_to_pictures_one_per_page(self):
        out = self.c.convert(self.pages(3), "png")
        self.assertEqual([os.path.basename(p) for p in out],
                         ["Manual p1.png", "Manual p2.png", "Manual p3.png"])
        with open(out[0], "rb") as f:
            self.assertEqual(f.read(4), b"\x89PNG")
        again = self.c.convert(os.path.join(self.dir, "Manual.pdf"), "png")
        self.assertEqual(os.path.basename(again[0]), "Manual p1 (1).png")  # no overwrite
        single = text_pdf(os.path.join(self.dir, "One.pdf"), ["x"])
        self.assertEqual(os.path.basename(self.c.convert(single, "jpg")), "One.jpg")

    @unittest.skipUnless(tools.find("pandoc"), "needs pandoc")
    def test_pdf_to_docx_has_text_no_title(self):
        out = self.c.convert(self.pages(2), "docx")
        xml = zipfile.ZipFile(out).read("word/document.xml").decode()
        text = " ".join(re.sub(r"<[^>]+>", " ", xml).split())
        self.assertTrue(text.startswith("Chapter 1"), text[:40])  # not "Manual" first
        self.assertIn("Chapter 2", text)

    def test_bad_pdf(self):
        bad = os.path.join(self.dir, "bad.pdf")
        with open(bad, "wb") as f:
            f.write(b"not a pdf")
        with self.assertRaisesRegex(convert.ConvertError, "Could not read it"):
            self.c.convert(bad, "txt")
        self.assertEqual(os.listdir(self.dir), ["bad.pdf"])

    @unittest.skipUnless(tools.find("pandoc") and tools.find("edge"), "needs pandoc and Edge")
    def test_document_to_a4_pdf(self):
        src = os.path.join(self.dir, "Report.md")
        with open(src, "w", encoding="utf-8") as f:
            f.write("# Service report\n\nBjørn på Ålesund fixed the amp.\n")
        out = self.c.convert(src, "pdf")
        info = subprocess.run([os.path.join(os.path.dirname(tools.find("poppler")),
                                            "pdfinfo.exe"), out],
                              capture_output=True, text=True).stdout
        self.assertIn("(A4)", info)
        self.assertIn("Bjørn på Ålesund", page_texts(out)[0])

    def test_jpg_picture_to_pdf_without_ffmpeg(self):
        """A jpg goes into the PDF as it is: no ffmpeg needed."""
        src = os.path.join(self.dir, "photo.jpg")
        with open(src, "wb") as f:  # a JPEG header is enough for the PDF writer
            f.write(b"\xff\xd8\xff\xc0\x00\x11\x08\x00\x14\x00\x1e\x03" + b"\x00" * 9
                    + b"\xff\xd9")
        with mock.patch.object(tools, "find",
                               lambda n, env=None: None if n == "ffmpeg" else "x.exe"):
            result = convert.Converter().convert(src, "pdf")
        with open(result, "rb") as f:
            self.assertTrue(f.read().startswith(b"%PDF"))

    @unittest.skipUnless(tools.find("tesseract") and tools.find("ffmpeg"),
                         "needs Tesseract and ffmpeg")
    def test_scanned_pdf_is_read_with_ocr(self):
        png = os.path.join(self.dir, "scan.png")
        subprocess.run([tools.find("ffmpeg"), "-v", "error", "-f", "lavfi", "-i",
                        "color=white:size=1240x1754", "-vf",
                        "drawtext=fontfile='C\\:/Windows/Fonts/arial.ttf':"
                        "text='Forsterker reparert':fontsize=90:x=100:y=200",
                        "-frames:v", "1", png], check=True)
        scan = self.c.convert(png, "pdf")
        out = self.c.convert(scan, "txt")
        with open(out, encoding="utf-8") as f:
            self.assertIn("Forsterker", f.read())


if __name__ == "__main__":
    unittest.main()
