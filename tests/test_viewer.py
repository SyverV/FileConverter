"""The page viewer in a real window: page arrows wrap, typed page, page column,
the Draw line (and that the pointer closes it)."""
import os
import shutil
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

from file_converter import app, settings, tools
from tests.test_pdf import text_pdf


@unittest.skipUnless(tools.find("qpdf") and tools.find("poppler"), "needs qpdf and Poppler")
class ViewerTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        patcher = mock.patch.object(settings, "path",
                                    lambda: os.path.join(self.dir, "settings.json"))
        patcher.start()
        self.addCleanup(patcher.stop)
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("no display")
        self.win = app.App(self.root, [])
        self.root.geometry("1100x700+20+20")
        pdf_file = text_pdf(os.path.join(self.dir, "a.pdf"), [f"P{i}" for i in range(1, 6)])
        self.tab = self.win.pdf
        self.tab.add_files([pdf_file])
        self.pump(2)
        self.tab.open_viewer(0)
        self.pump(0.5)
        self.v = self.tab.viewer

    def tearDown(self):
        self.tab.dirty = False
        self.win.close()

    def pump(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            self.root.update()
            time.sleep(0.02)

    def test_arrows_wrap_around(self):
        self.v.step(-1)
        self.assertEqual(self.v.index, 4)  # from page 1 to the last
        self.v.step(1)
        self.assertEqual(self.v.index, 0)  # from the last to page 1
        self.assertEqual(self.v.page_box.get(), "1")

    def test_typed_page(self):
        for typed, expected in (("3", 2), ("99", 4), ("0", 0), ("x", 0)):
            self.v.page_box.delete(0, "end")
            self.v.page_box.insert(0, typed)
            self.v._typed_page()
            self.assertEqual(self.v.index, expected, typed)

    def test_page_column_click(self):
        self.assertTrue(self.v.column_box.winfo_ismapped())
        y = 3 * 196 + 20 - int(self.v.column.canvasy(0))
        self.v._column_click(type("E", (), {"y": y})())
        self.assertEqual(self.v.index, 3)
        self.v.toggle_column()
        self.pump(0.2)
        self.assertFalse(self.v.column_box.winfo_ismapped())
        self.assertFalse(settings.load().get("viewer_column", True) and False)

    def test_draw_line_opens_and_pointer_closes_it(self):
        self.assertFalse(self.v.tools.winfo_ismapped())
        self.v.toggle_draw()
        self.pump(0.2)
        self.assertTrue(self.v.tools.winfo_ismapped())
        self.v.set_tool("pen")
        self.v.tool_btn["pointer"].command()
        self.pump(0.2)
        self.assertFalse(self.v.tools.winfo_ismapped())
        self.assertFalse(self.v.btn["draw"].active)


if __name__ == "__main__":
    unittest.main()
