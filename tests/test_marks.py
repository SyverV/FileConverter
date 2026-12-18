import os
import shutil
import tempfile
import unittest

from file_converter import marks, pdf, tools
from tests.test_pdf import page_texts, text_pdf

BOX = marks.Mark("rect", ((0.05, 0.05), (0.30, 0.15)), "#ff0000", width=6)


class MarkModelTests(unittest.TestCase):
    def test_turning_moves_points_and_text_angle(self):
        m = marks.Mark("text", ((0.1, 0.2),), text="x")
        (t,) = marks.turn((m,), 90)
        self.assertEqual(t.pts, ((0.8, 0.1),))
        self.assertEqual(t.angle, 90)
        back = marks.turn(marks.turn(marks.turn((t,), 90), 90), 90)
        self.assertAlmostEqual(back[0].pts[0][0], 0.1)
        self.assertAlmostEqual(back[0].pts[0][1], 0.2)
        self.assertEqual(back[0].angle, 0)

    def test_rotating_a_page_turns_its_marks(self):
        page = pdf.Page("a.pdf", 1, marks=(BOX,))
        (turned,) = pdf.rotate([page], [0], 90)
        self.assertEqual(turned.rotate, 90)
        self.assertEqual(marks.box(turned.marks[0]), (0.85, 0.05, 0.95, 0.30))

    def test_hit(self):
        line = marks.Mark("line", ((0.1, 0.1), (0.9, 0.9)), width=2)
        found = (BOX, line)
        self.assertEqual(marks.hit(found, 0.5, 0.5, 600, 800, 1), 1)      # on the line
        self.assertIsNone(marks.hit(found, 0.5, 0.2, 600, 800, 1))        # in its box only
        self.assertEqual(marks.hit(found, 0.2, 0.1, 600, 800, 1), 0)      # inside the box
        self.assertIsNone(marks.hit(found, 0.95, 0.05, 600, 800, 1))

    def test_blend_highlight_like_ink(self):
        white = b"P6\n4 2\n255\n" + b"\xff" * 24
        hl = marks.Mark("highlight", ((0.0, 0.0), (0.5, 1.0)), "#ffff00")
        out = marks.blend(white, (hl,))
        head = len(b"P6\n4 2\n255\n")
        self.assertEqual(out[:head], white[:head])
        px = [out[head + 3 * i: head + 3 * i + 3] for i in range(8)]
        yellowish = bytes((255, 255, int(255 * (1 - marks.HIGHLIGHT_ALPHA))))
        self.assertEqual(px[0], yellowish)      # left half: highlighted
        self.assertEqual(px[2], b"\xff\xff\xff")  # right half: untouched
        self.assertEqual(marks.blend(white, (BOX,)), white)  # no highlights: same

    def test_pdf_ops_writes_norwegian_text_in_winansi(self):
        t = marks.Mark("text", ((0.1, 0.5),), text="Bjørn (Ålesund)")
        ops = marks.pdf_ops((t,), (0, 0, 595, 842), 0)
        self.assertIn(b"(Bj\xf8rn \\(\xc5lesund\\)) Tj", ops)

    def test_selected_text_and_line_boxes(self):
        words = [("PSU", (0.1, 0.1, 0.2, 0.12), 0), ("replaced", (0.21, 0.1, 0.4, 0.12), 0),
                 ("Fan", (0.1, 0.15, 0.17, 0.17), 1), ("cleaned", (0.18, 0.15, 0.3, 0.17), 1)]
        self.assertEqual(pdf.selected_text(words), "PSU replaced\nFan cleaned")
        self.assertEqual(pdf.line_boxes(words), [(0.1, 0.1, 0.4, 0.12), (0.1, 0.15, 0.3, 0.17)])
        self.assertEqual(pdf.selected_text([]), "")

    def test_find_words(self):
        words = [("Amplifier", (0, 0, 1, 1)), ("repaired,", (1, 0, 2, 1)),
                 ("fan", (2, 0, 3, 1))]
        self.assertEqual(pdf.find(words, "AMPLI"), [[(0, 0, 1, 1)]])
        self.assertEqual(pdf.find(words, "amplifier repaired"),
                         [[(0, 0, 1, 1), (1, 0, 2, 1)]])
        self.assertEqual(pdf.find(words, "nothing"), [])
        self.assertEqual(pdf.find(words, "  "), [])


def red_area(ppm):
    """(x0, y0, x1, y1) 0..1 of the red pixels of a PPM picture."""
    w, h, px = pdf._ppm_parts(ppm)
    reds = [(k % w, k // w) for k in range(w * h)
            if px[3 * k] > 200 and px[3 * k + 1] < 80 and px[3 * k + 2] < 80]
    xs, ys = [x for x, _ in reds], [y for _, y in reds]
    return min(xs) / w, min(ys) / h, max(xs) / w, max(ys) / h


@unittest.skipUnless(tools.find("qpdf") and tools.find("poppler"), "needs qpdf and Poppler")
class SavedMarksTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.work = pdf.new_work_dir()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)

    def test_marks_land_where_drawn_at_every_rotation(self):
        """Drawn near the top left as shown: there in the saved PDF too, whether the
        page is turned in the file (/Rotate) or by the user."""
        a = text_pdf(os.path.join(self.dir, "a.pdf"), ["R0", "R90", "R180", "R270"],
                     rotate={1: 90, 2: 180, 3: 270})
        pages = pdf.open_file(a, self.work)
        pages += [pdf.rotate([p], [0], 90)[0] for p in pdf.open_file(a, self.work)[:2]]
        pages = [pdf.set_marks([p], 0, [BOX])[0] for p in pages]
        out = os.path.join(self.dir, "out.pdf")
        pdf.save(pages, out, self.work)
        for p in pdf.open_file(out, self.work):
            x0, y0, x1, y1 = red_area(pdf.render_page(p, self.work, 36))
            self.assertAlmostEqual(x0, 0.05, delta=0.03)
            self.assertAlmostEqual(y0, 0.05, delta=0.03)
            self.assertLess(x1, 0.5)
            self.assertLess(y1, 0.5)

    def test_marks_turn_with_the_page(self):
        a = text_pdf(os.path.join(self.dir, "a.pdf"), ["A"])
        page = pdf.set_marks(pdf.open_file(a, self.work), 0, [BOX])
        page = pdf.rotate(page, [0], 90)  # drawn first, then turned
        out = os.path.join(self.dir, "out.pdf")
        pdf.save(page, out, self.work)
        x0, y0, _, _ = red_area(pdf.render_page(pdf.open_file(out, self.work)[0],
                                                self.work, 36))
        self.assertGreater(x0, 0.8)  # now top right
        self.assertLess(y0, 0.1)

    def test_text_mark_is_real_text(self):
        a = text_pdf(os.path.join(self.dir, "a.pdf"), ["Report"])
        t = marks.Mark("text", ((0.1, 0.5),), "#0000ff", text="Kontrollert av Bjørn")
        out = os.path.join(self.dir, "out.pdf")
        pdf.save(pdf.set_marks(pdf.open_file(a, self.work), 0, [t]), out, self.work)
        self.assertIn("Kontrollert av Bjørn", page_texts(out)[0])

    def test_pages_without_marks_unchanged(self):
        a = text_pdf(os.path.join(self.dir, "a.pdf"), ["A", "B"])
        pages = pdf.open_file(a, self.work)
        pages = pdf.set_marks(pages, 1, [BOX])
        out = os.path.join(self.dir, "out.pdf")
        pdf.save(pages, out, self.work)
        with self.assertRaises(ValueError):  # no red on page 1
            red_area(pdf.render_page(pdf.open_file(out, self.work)[0], self.work, 36))
        self.assertEqual(page_texts(out), ["A", "B"])

    def test_word_positions_at_every_rotation(self):
        """Search boxes sit on the words as shown, also on turned pages."""
        a = text_pdf(os.path.join(self.dir, "a.pdf"), ["W0", "W90", "W180", "W270"],
                     rotate={1: 90, 2: 180, 3: 270})
        pages = pdf.open_file(a, self.work)
        pages.append(pdf.rotate(pdf.open_file(a, self.work)[:1], [0], 90)[0])
        for p in pages:
            w, h, px = pdf._ppm_parts(pdf.render_page(p, self.work, 36))
            dark = [(k % w, k // w) for k in range(w * h) if px[3 * k] < 100]
            xs, ys = [x / w for x, _ in dark], [y / h for _, y in dark]
            (_, (u0, v0, u1, v1), _), = pdf.words(p, self.work)
            self.assertAlmostEqual(u0, min(xs), delta=0.03)
            self.assertAlmostEqual(v0, min(ys), delta=0.03)
            self.assertAlmostEqual(u1, max(xs), delta=0.03)
            self.assertAlmostEqual(v1, max(ys), delta=0.03)


if __name__ == "__main__":
    unittest.main()
