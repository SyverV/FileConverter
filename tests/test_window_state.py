import os
import shutil
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

from file_converter import app, settings, window_state
from file_converter.window_state import valid_geometry


class WindowGeometryTests(unittest.TestCase):
    SCREEN = (0, 0, 1920, 1080)

    def test_keeps_sane_geometry(self):
        self.assertEqual(valid_geometry("1200x800+100+50", self.SCREEN), "1200x800+100+50")
        # second monitor on the left
        self.assertEqual(valid_geometry("900x600+-1500+40", (-1920, 0, 3840, 1080)),
                         "900x600+-1500+40")

    def test_rejects_off_screen_tiny_or_garbage(self):
        self.assertIsNone(valid_geometry("1200x800+3000+50", self.SCREEN))   # monitor gone
        self.assertIsNone(valid_geometry("1200x800+100+1070", self.SCREEN))  # below the screen
        self.assertIsNone(valid_geometry("200x100+10+10", self.SCREEN))      # too small
        self.assertIsNone(valid_geometry("big", self.SCREEN))
        self.assertIsNone(valid_geometry(None, self.SCREEN))


class ReopenTests(unittest.TestCase):
    """Open the real window, move/resize/maximise it, close it, open it again."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        patcher = mock.patch.object(settings, "path",
                                    lambda: os.path.join(self.dir, "settings.json"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _open(self):
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("no display")
        window = app.App(root, [])
        self._pump(root, 0.3)
        return root, window

    @staticmethod
    def _pump(root, seconds):
        end = time.time() + seconds
        while time.time() < end:
            root.update()
            time.sleep(0.02)

    def test_size_position_and_maximised_are_remembered(self):
        root, w = self._open()
        root.geometry("1100x720+150+90")
        self._pump(root, 0.3)
        w.close()

        root, w = self._open()
        self.assertEqual(root.wm_geometry(), "1100x720+150+90")
        root.state("zoomed")
        self._pump(root, 0.3)
        w.close()
        saved = settings.load()
        self.assertTrue(saved["window_zoomed"])
        self.assertEqual(saved["window_geometry"], "1100x720+150+90")  # size to go back to

        root, w = self._open()
        self.assertEqual(root.state(), "zoomed")
        root.state("normal")
        self._pump(root, 0.3)
        self.assertEqual(root.wm_geometry(), "1100x720+150+90")
        w.close()
        self.assertFalse(settings.load()["window_zoomed"])

    def test_old_setting_is_used_once(self):
        settings.save({"geometry": "1000x700+60+70"})
        root, w = self._open()
        self.assertEqual(root.wm_geometry(), "1000x700+60+70")
        w.close()
        self.assertNotIn("geometry", settings.load())

    def test_off_screen_falls_back_to_default(self):
        settings.save({"window_geometry": "1000x700+40000+70"})
        root, w = self._open()
        self.assertTrue(root.wm_geometry().startswith(window_state.DEFAULT_SIZE))
        w.close()


if __name__ == "__main__":
    unittest.main()
