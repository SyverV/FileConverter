import json
import os
import shutil
import tempfile
import unittest

from file_converter import convert, formats, settings, tools


class TempDir(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def write(self, name, data, encoding="utf-8"):
        path = os.path.join(self.dir, name)
        mode = "wb" if isinstance(data, bytes) else "w"
        with open(path, mode, **({} if mode == "wb" else {"encoding": encoding})) as f:
            f.write(data)
        return path


class FormatTests(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(formats.kind_of("a.MP3"), "audio")
        self.assertEqual(formats.kind_of("a.mkv"), "video")
        self.assertEqual(formats.kind_of("a.jpeg"), "image")
        self.assertEqual(formats.kind_of("a.docx"), "document")
        self.assertEqual(formats.kind_of("a.csv"), "data")
        self.assertIsNone(formats.kind_of("a.exe"))
        self.assertIsNone(formats.kind_of("noext"))

    def test_never_own_format(self):
        self.assertNotIn("jpg", formats.targets_for("photo.jpeg"))
        self.assertNotIn("tiff", formats.targets_for("scan.tif"))
        self.assertNotIn("mp3", formats.targets_for("song.mp3"))

    def test_video_can_become_audio(self):
        self.assertIn("mp3", formats.targets_for("clip.mp4"))
        self.assertIn("wav", formats.targets_for("clip.mov"))

    def test_gif_can_become_video(self):
        self.assertIn("mp4", formats.targets_for("anim.gif"))
        self.assertNotIn("mp4", formats.targets_for("photo.png"))

    def test_unknown_file_has_no_targets(self):
        self.assertEqual(formats.targets_for("setup.exe"), [])

    def test_every_target_is_in_the_list(self):
        for kind, exts in formats.KINDS:
            for ext in exts:
                for t in formats.targets_for("x." + ext):
                    self.assertIn(t, formats.ALL_TARGETS)

    def test_every_target_has_a_recipe(self):
        """Each source/target pair maps to ffmpeg options, pandoc formats or Python."""
        for kind, exts in formats.KINDS:
            for ext in exts:
                for t in formats.targets_for("x." + ext):
                    if t == "pdf" or kind == "pdf":
                        self.assertTrue(t == "pdf" or t in convert.PDF_PICTURES
                                        or t in ("txt", "html") or t in convert.PANDOC_OUT)
                    elif kind in ("audio", "video", "image"):
                        self.assertTrue(convert.ffmpeg_args(t, kind, ext), (ext, t))
                    elif kind == "document":
                        convert.pandoc_args("in", "out", t, ext)  # KeyError if missing


class FfmpegArgTests(unittest.TestCase):
    def test_audio_drops_video_and_keeps_tags(self):
        args = convert.ffmpeg_args("mp3", "video", "mp4")
        self.assertIn("-vn", args)
        self.assertIn("libmp3lame", args)
        self.assertIn("-map_metadata", args)

    def test_wav_keeps_24_bit(self):
        self.assertIn("pcm_s24le", convert.ffmpeg_args("wav", "audio", "flac", deep_audio=True))
        self.assertIn("pcm_s16le", convert.ffmpeg_args("wav", "audio", "mp3"))
        self.assertIn("pcm_s24be", convert.ffmpeg_args("aiff", "audio", "wav", deep_audio=True))

    def test_still_picture_is_one_frame(self):
        args = convert.ffmpeg_args("png", "image", "jpg")
        self.assertIn("-frames:v", args)

    def test_jpg_puts_transparency_on_white(self):
        args = convert.ffmpeg_args("jpg", "image", "png")
        self.assertIn(convert.ON_WHITE, args)
        self.assertNotIn(convert.ON_WHITE, convert.ffmpeg_args("png", "image", "webp"))

    def test_animated_gif_to_video_is_not_one_frame(self):
        args = convert.ffmpeg_args("mp4", "image", "gif")
        self.assertNotIn("-frames:v", args)
        self.assertIn("libx264", args)

    def test_mp4_even_size(self):
        args = convert.ffmpeg_args("mp4", "video", "mov")
        self.assertIn(convert.EVEN_SIZE, args)
        self.assertIn("yuv420p", args)

    def test_webm_from_gif_palette(self):
        """VP9 refused GIF's palette colours (found with real ffmpeg 9.1)."""
        self.assertIn("yuv420p", convert.ffmpeg_args("webm", "image", "gif"))

    def test_ico_from_grey_picture(self):
        """The ico writer refused grey / black-and-white pictures (pgm, pbm)."""
        args = convert.ffmpeg_args("ico", "image", "pgm")
        self.assertTrue(args[args.index("-vf") + 1].endswith("format=bgra"))

    def test_unknown_target(self):
        with self.assertRaises(convert.ConvertError):
            convert.ffmpeg_args("xyz", "video", "mp4")


class PandocArgTests(unittest.TestCase):
    def test_txt_in_and_out(self):
        args = convert.pandoc_args("a.txt", "b.docx", "docx", "txt")
        self.assertEqual(args[args.index("-f") + 1], "markdown")
        args = convert.pandoc_args("a.docx", "b.txt", "txt", "docx")
        self.assertEqual(args[args.index("-t") + 1], "plain")

    def test_pictures_extracted_from_docx_to_html(self):
        args = convert.pandoc_args("a.docx", "b.html", "html", "docx", "pics")
        self.assertIn("--extract-media", args)
        args = convert.pandoc_args("a.docx", "b.odt", "odt", "docx", "pics")
        self.assertNotIn("--extract-media", args)


class OutputNameTests(TempDir):
    def test_never_overwrites(self):
        src = self.write("song.wav", b"x")
        self.assertEqual(convert.output_path(src, "mp3"), os.path.join(self.dir, "song.mp3"))
        self.write("song.mp3", b"x")
        self.write("song (1).mp3", b"x")
        self.assertEqual(convert.output_path(src, "mp3"), os.path.join(self.dir, "song (2).mp3"))

    def test_other_folder(self):
        src = self.write("a.png", b"x")
        other = os.path.join(self.dir, "out")
        os.mkdir(other)
        self.assertEqual(convert.output_path(src, "jpg", other), os.path.join(other, "a.jpg"))


class DataTests(TempDir):
    def convert(self, src, target):
        out = convert.Converter(find=lambda name: None).convert(src, target)
        with open(out, encoding="utf-8-sig") as f:
            return out, f.read()

    def test_csv_semicolon_to_json(self):
        src = self.write("parts.csv", "Part;Count\nKlemme;4\nSkrue;10\n")
        out, text = self.convert(src, "json")
        self.assertEqual(json.loads(text), [{"Part": "Klemme", "Count": "4"},
                                            {"Part": "Skrue", "Count": "10"}])
        self.assertTrue(out.endswith("parts.json"))

    def test_csv_comma_to_tsv(self):
        src = self.write("a.csv", 'name,note\nA,"x, y"\n')
        _, text = self.convert(src, "tsv")
        self.assertEqual(text.splitlines(), ["name\tnote", "A\tx, y"])

    def test_old_windows_encoding(self):
        src = self.write("nordic.csv", "Navn;By\nBjørn;Ålesund\n", encoding="cp1252")
        _, text = self.convert(src, "json")
        self.assertEqual(json.loads(text), [{"Navn": "Bjørn", "By": "Ålesund"}])

    def test_json_to_csv_for_excel(self):
        src = self.write("list.json", json.dumps(
            [{"a": 1, "b": {"x": True}}, {"a": 2, "c": None}]))
        out, text = self.convert(src, "csv")
        with open(out, "rb") as f:
            self.assertTrue(f.read().startswith(b"\xef\xbb\xbf"))  # BOM so Excel reads UTF-8
        self.assertEqual(text.splitlines(), ["a;b;c", '1;"{""x"": true}";', "2;;"])

    def test_json_wrapped_list(self):
        src = self.write("w.json", json.dumps({"items": [{"k": "v"}]}))
        _, text = self.convert(src, "tsv")
        self.assertEqual(text.splitlines(), ["k", "v"])

    def test_bad_json(self):
        src = self.write("bad.json", "{nope")
        with self.assertRaises(convert.ConvertError):
            self.convert(src, "csv")
        self.assertEqual(sorted(os.listdir(self.dir)), ["bad.json"])  # no leftovers


class ConverterTests(TempDir):
    def test_missing_tool(self):
        src = self.write("a.wav", b"RIFF")
        with self.assertRaisesRegex(convert.ConvertError, "ffmpeg is not installed"):
            convert.Converter(find=lambda name: None).convert(src, "mp3")
        self.assertEqual(os.listdir(self.dir), ["a.wav"])

    def test_wrong_target(self):
        src = self.write("a.wav", b"RIFF")
        with self.assertRaises(convert.ConvertError):
            convert.Converter(find=lambda name: None).convert(src, "docx")

    def test_failed_tool_leaves_nothing(self):
        """A tool that fails: its error is shown and no half file is left."""
        src = self.write("a.wav", b"RIFF")
        failing = convert.Converter(find=lambda name: None)
        failing._ffmpeg = lambda *a: (_ for _ in ()).throw(convert.ConvertError("broken"))
        failing.find = lambda name: "ffmpeg.exe" if name == "ffmpeg" else None
        with self.assertRaisesRegex(convert.ConvertError, "broken"):
            failing.convert(src, "mp3")
        self.assertEqual(os.listdir(self.dir), ["a.wav"])


class ToolTests(TempDir):
    def test_finds_winget_package_not_on_path(self):
        exe = os.path.join(self.dir, "Microsoft", "WinGet", "Packages",
                           "Gyan.FFmpeg_abc", "ffmpeg-8.0-full_build", "bin", "ffmpeg.exe")
        os.makedirs(os.path.dirname(exe))
        self.write(exe, b"")
        self.write(os.path.join(os.path.dirname(exe), "ffprobe.exe"), b"")
        env = {"PATH": "", "LOCALAPPDATA": self.dir, "ProgramFiles": self.dir}
        self.assertEqual(tools.find("ffmpeg", env), exe)
        self.assertEqual(tools.find("ffprobe", env),
                         os.path.join(os.path.dirname(exe), "ffprobe.exe"))
        self.assertIsNone(tools.find("pandoc", env))

    def test_install_command(self):
        self.assertEqual(tools.install_command("pandoc"),
                         "winget install --id JohnMacFarlane.Pandoc --exact")


class SettingsTests(TempDir):
    def test_round_trip_and_bad_file(self):
        path = os.path.join(self.dir, "sub", "settings.json")
        self.assertEqual(settings.load(path), {})
        settings.save({"target": "mp3"}, path)
        self.assertEqual(settings.load(path), {"target": "mp3"})
        self.write(path, "{broken")
        self.assertEqual(settings.load(path), {})


if __name__ == "__main__":
    unittest.main()
