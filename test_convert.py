#!/usr/bin/env python3
"""Self-check for convert.py: python3 -I test_convert.py"""

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import convert


TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class CatalogTest(unittest.TestCase):
    def test_catalog_shape(self):
        data = convert.catalog()
        self.assertEqual(data["kinds"]["png"], "image")
        self.assertEqual(data["kinds"]["docx"], "document")
        self.assertEqual(data["kinds"]["txt"], "text")
        self.assertEqual(data["kinds"]["md"], "text")
        self.assertEqual(data["kinds"]["pdf"], "pdf")
        self.assertEqual(data["kinds"]["gpl"], "palette")
        self.assertEqual(data["kinds"]["epub"], "ebook")
        self.assertEqual(data["kinds"]["eml"], "email")
        self.assertEqual(data["kinds"]["geojson"], "geo")
        self.assertEqual(data["kinds"]["json"], "data")
        self.assertEqual(data["kinds"]["glb"], "model3d")
        self.assertEqual(data["kinds"]["dxf"], "cad")
        self.assertEqual(convert.target_engine("pdf", "pptx", "pdf"), "pdf-slides")
        self.assertEqual(convert.target_engine("document", "docm", "docx"), "ooxml")
        self.assertEqual(convert.target_engine("palette", "txt", "gpl"), "palette")
        self.assertEqual(convert.target_engine("text", "epub", "md"), "ebook")
        self.assertEqual(convert.target_engine("text", "html", "md"), "markdown")
        self.assertIn({"to": "webp", "engine": "magick"}, data["targets"]["image"])
        self.assertIn({"to": "avif", "engine": "magick"}, data["targets"]["image"])
        image_targets = {entry["to"] for entry in data["targets"]["image"]}
        for unsupported in ("icns", "apng", "xcf", "kra", "ora", "pdn", "vtf", "blp", "ilbm"):
            self.assertNotIn(unsupported, image_targets)
        geo_ext_targets = {entry["to"] for entry in data["targetsByExt"]["geojson"]}
        self.assertEqual(geo_ext_targets, {"geojson", "kml", "gpx"})
        self.assertIn({"to": "png", "engine": "pdftocairo"}, data["targets"]["pdf"])
        self.assertIn({"to": "tiff", "engine": "pdftocairo"}, data["targets"]["pdf"])
        pdf_targets = [entry["to"] for entry in data["targets"]["pdf"]]
        self.assertIn("txt", pdf_targets)
        self.assertNotIn("html", pdf_targets)
        self.assertIn({"to": "mp4", "engine": "ffmpeg"}, data["targets"]["video"])
        video_targets = [entry["to"] for entry in data["targets"]["video"]]
        self.assertNotIn("mp3", video_targets)
        self.assertNotIn("gif", video_targets)
        self.assertIn({"to": "mp3", "engine": "ffmpeg"}, data["targets"]["audio"])
        self.assertIn({"to": "pdf", "engine": "libreoffice"}, data["targets"]["document"])
        self.assertEqual(
            [entry["to"] for entry in data["targets"]["text"]],
            ["txt", "html", "xhtml", "epub", "fb2"],
        )
        self.assertEqual(data["labels"]["ffmpeg"], "FFmpeg")
        self.assertEqual(set(data["engines"]), set(convert.ENGINE_LABELS))

    def test_cli_catalog(self):
        result = subprocess.run(
            [sys.executable, "-I", os.path.join(HERE, "convert.py"), "catalog"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), convert.catalog())


class AllocateTest(unittest.TestCase):
    def test_skips_source_and_existing_files(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            src = folder / "photo.jpg"
            src.write_bytes(b"source")
            self.assertEqual(convert.allocate_outputs(src, "jpg", 1), [folder / "photo-2.jpg"])
            (folder / "photo.png").write_bytes(b"taken")
            self.assertEqual(convert.allocate_outputs(src, "png", 1), [folder / "photo-2.png"])
            self.assertEqual(
                convert.allocate_outputs(src, "png", 2),
                [folder / "photo-1.png", folder / "photo-2.png"],
            )


class ErrorTest(unittest.TestCase):
    def test_missing_file(self):
        self.assertEqual(
            convert.convert_file("/no/such/file.png", "jpg"),
            {"ok": False, "error": "missing_file"},
        )

    def test_unknown_kind_is_text(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "notes.xyz"
            src.write_text("hello", encoding="utf-8")
            self.assertEqual(
                convert.convert_file(src, "jpg"), {"ok": False, "error": "bad_target"}
            )
            self.assertEqual(convert.KINDS.get("xyz", "text"), "text")

    def test_bad_target(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "photo.png"
            src.write_bytes(TINY_PNG)
            self.assertEqual(
                convert.convert_file(src, "mp3"), {"ok": False, "error": "bad_target"}
            )


class PaletteTest(unittest.TestCase):
    def test_gpl_to_act_and_json(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "colors.gpl"
            src.write_text(
                "GIMP Palette\nName: Test\nColumns: 2\n#\n255 0 0\tRed\n0 255 0\n",
                encoding="utf-8",
            )
            act = convert.convert_file(src, "act")
            self.assertTrue(act["ok"], act)
            self.assertEqual(Path(act["outputs"][0]).stat().st_size, 772)
            data = convert.convert_file(src, "json")
            self.assertTrue(data["ok"], data)
            payload = json.loads(Path(data["outputs"][0]).read_text(encoding="utf-8"))
            self.assertEqual(payload["colors"][0], {"hex": "#FF0000", "r": 255, "g": 0, "b": 0, "name": "Red"})


class OoxmlTest(unittest.TestCase):
    def test_docx_to_docm_rewrites_content_type(self):
        import zipfile

        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "doc.docx"
            with zipfile.ZipFile(src, "w") as z:
                z.writestr(
                    "[Content_Types].xml",
                    '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
                )
                z.writestr(
                    "_rels/.rels",
                    '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
                )
                z.writestr("word/document.xml", "<w:document xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\"/>")
            result = convert.convert_file(src, "docm")
            self.assertTrue(result["ok"], result)
            with zipfile.ZipFile(result["outputs"][0]) as z:
                types = z.read("[Content_Types].xml").decode("utf-8")
            self.assertIn("application/vnd.ms-word.document.macroEnabled.main+xml", types)


class ArchiveTest(unittest.TestCase):
    def test_zip_to_tar_and_gz_to_bz2(self):
        import gzip
        import tarfile
        import zipfile

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            src = folder / "pack.zip"
            with zipfile.ZipFile(src, "w") as archive:
                archive.writestr("a.txt", "hello")
                archive.writestr("sub/b.txt", "world")
            result = convert.convert_file(src, "tgz")
            self.assertTrue(result["ok"], result)
            with tarfile.open(result["outputs"][0], "r:gz") as archive:
                self.assertEqual(sorted(archive.getnames()), ["a.txt", "sub", "sub/b.txt"])
            packed = folder / "note.txt.gz"
            with gzip.open(packed, "wb") as stream:
                stream.write(b"compress me\n")
            result = convert.convert_file(packed, "bz2")
            self.assertTrue(result["ok"], result)
            self.assertTrue(Path(result["outputs"][0]).read_bytes().startswith(b"BZh9"))
            import bz2
            self.assertEqual(bz2.open(result["outputs"][0], "rb").read(), b"compress me\n")


    def test_archive_read_only_directory(self):
        import io
        import stat
        import tarfile
        import zipfile

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            zip_src = folder / "fromzip.zip"
            with zipfile.ZipFile(zip_src, "w") as archive:
                info = zipfile.ZipInfo("locked/")
                info.external_attr = (stat.S_IFDIR | 0o555) << 16
                archive.writestr(info, b"")
                archive.writestr("locked/file.txt", "hello")
            result = convert.convert_file(zip_src, "tar")
            self.assertTrue(result["ok"], result)
            with tarfile.open(result["outputs"][0], "r:") as archive:
                self.assertEqual(archive.extractfile("locked/file.txt").read(), b"hello")

            tar_src = folder / "fromtar.tar"
            with tarfile.open(tar_src, "w") as archive:
                directory = tarfile.TarInfo("locked")
                directory.type = tarfile.DIRTYPE
                directory.mode = 0o555
                archive.addfile(directory)
                payload = b"hello"
                entry = tarfile.TarInfo("locked/file.txt")
                entry.size = len(payload)
                archive.addfile(entry, io.BytesIO(payload))
            result = convert.convert_file(tar_src, "zip")
            self.assertTrue(result["ok"], result)
            with zipfile.ZipFile(result["outputs"][0]) as archive:
                self.assertEqual(archive.read("locked/file.txt"), b"hello")

    def test_failed_compressed_write_leaves_no_partial_output(self):
        import gzip
        from unittest import mock

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            src = folder / "note.txt.gz"
            with gzip.open(src, "wb") as stream:
                stream.write(b"compress me\n")
            real_copy = shutil.copyfileobj
            calls = 0

            def failing_copy(source, destination, *args, **kwargs):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("simulated stop")
                return real_copy(source, destination, *args, **kwargs)

            with mock.patch.object(convert.shutil, "copyfileobj", side_effect=failing_copy):
                result = convert.convert_file(src, "bz2")
            self.assertFalse(result["ok"])
            self.assertEqual(sorted(path.name for path in folder.iterdir()), ["note.txt.gz"])

    def test_archive_keeps_links_and_executable_mode(self):
        import tarfile

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            src = folder / "pack.tar.gz"
            with tempfile.TemporaryDirectory() as content_temp:
                content = Path(content_temp)
                script = content / "run.sh"
                script.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
                script.chmod(0o755)
                os.symlink("run.sh", content / "link")
                os.link(script, content / "hard")
                with tarfile.open(src, "w:gz") as archive:
                    for entry in sorted(content.iterdir()):
                        archive.add(entry, arcname=entry.name)
            result = convert.convert_file(src, "txz")
            self.assertTrue(result["ok"], result)
            with tarfile.open(result["outputs"][0], "r:xz") as archive:
                members = {member.name: member for member in archive.getmembers()}
                self.assertEqual(members["run.sh"].mode & 0o777, 0o755)
                self.assertTrue(members["link"].issym())
                self.assertEqual(members["link"].linkname, "run.sh")
                self.assertTrue(any(member.islnk() for member in members.values()))


class MarkdownTest(unittest.TestCase):
    def test_markdown_to_html_and_text(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "readme.md"
            src.write_text("# Title\n\nHello **bold** and `code`.\n\n- one\n- two\n", encoding="utf-8")
            html_result = convert.convert_file(src, "html")
            self.assertTrue(html_result["ok"], html_result)
            body = Path(html_result["outputs"][0]).read_text(encoding="utf-8")
            self.assertIn("<h1>Title</h1>", body)
            self.assertIn("<strong>bold</strong>", body)
            self.assertIn("<li>one</li>", body)
            text_result = convert.convert_file(src, "txt")
            self.assertTrue(text_result["ok"], text_result)
            self.assertIn("Hello bold and code.", Path(text_result["outputs"][0]).read_text(encoding="utf-8"))


class SubtitleTest(unittest.TestCase):
    def test_srt_to_vtt_and_ass(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "movie.srt"
            src.write_text("1\n00:00:01,000 --> 00:00:03,500\nHello\n\n2\n00:00:04,000 --> 00:00:06,000\nWorld\n", encoding="utf-8")
            vtt = convert.convert_file(src, "vtt")
            self.assertTrue(vtt["ok"], vtt)
            self.assertIn("WEBVTT", Path(vtt["outputs"][0]).read_text(encoding="utf-8"))
            ass = convert.convert_file(src, "ass")
            self.assertTrue(ass["ok"], ass)
            body = Path(ass["outputs"][0]).read_text(encoding="utf-8")
            self.assertIn("Dialogue: 0,0:00:01.00,0:00:03.50", body)


class EbookTest(unittest.TestCase):
    def test_markdown_epub_roundtrip(self):
        import zipfile

        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "book.md"
            src.write_text("# Book\n\nFirst **chapter** text.\n", encoding="utf-8")
            epub = convert.convert_file(src, "epub")
            self.assertTrue(epub["ok"], epub)
            with zipfile.ZipFile(epub["outputs"][0]) as archive:
                self.assertEqual(archive.namelist()[0], "mimetype")
                self.assertEqual(archive.read("mimetype"), b"application/epub+zip")
            text = convert.convert_file(Path(epub["outputs"][0]), "txt")
            self.assertTrue(text["ok"], text)
            self.assertIn("First chapter text.", Path(text["outputs"][0]).read_text(encoding="utf-8"))


class EmailTest(unittest.TestCase):
    def test_eml_to_html_and_zip(self):
        import zipfile

        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "mail.eml"
            src.write_text(
                "From: Alice <a@example.com>\nTo: Bob <b@example.com>\nSubject: Test letter\n"
                "MIME-Version: 1.0\nContent-Type: multipart/mixed; boundary=BOUND\n\n"
                "--BOUND\nContent-Type: text/plain; charset=utf-8\n\nHello Bob!\n\n"
                "--BOUND\nContent-Type: text/plain; name=note.txt\n"
                "Content-Disposition: attachment; filename=note.txt\n\nattached\n--BOUND--\n",
                encoding="utf-8",
            )
            html_result = convert.convert_file(src, "html")
            self.assertTrue(html_result["ok"], html_result)
            self.assertIn("Test letter", Path(html_result["outputs"][0]).read_text(encoding="utf-8"))
            zip_result = convert.convert_file(src, "zip")
            self.assertTrue(zip_result["ok"], zip_result)
            with zipfile.ZipFile(zip_result["outputs"][0]) as archive:
                self.assertEqual(archive.namelist(), ["note.txt"])


class GeoTest(unittest.TestCase):
    def test_geojson_to_kml_and_csv(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "points.geojson"
            src.write_text(
                json.dumps({"type": "FeatureCollection", "features": [
                    {"type": "Feature", "properties": {"name": "A"},
                     "geometry": {"type": "Point", "coordinates": [10, 20]}},
                ]}),
                encoding="utf-8",
            )
            kml = convert.convert_file(src, "kml")
            self.assertTrue(kml["ok"], kml)
            self.assertIn("<coordinates>10,20,0</coordinates>", Path(kml["outputs"][0]).read_text(encoding="utf-8"))
            table = convert.convert_file(src, "csv")
            self.assertTrue(table["ok"], table)
            self.assertIn("A,10,20", Path(table["outputs"][0]).read_text(encoding="utf-8"))


class GeoShapesTest(unittest.TestCase):
    def test_full_precision_and_shapes(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "shapes.geojson"
            src.write_text(
                json.dumps({"type": "FeatureCollection", "features": [
                    {"type": "Feature", "properties": {"name": "A"},
                     "geometry": {"type": "Point", "coordinates": [113.404954, 47.123456]}},
                    {"type": "Feature", "properties": {"name": "L"},
                     "geometry": {"type": "LineString",
                                  "coordinates": [[10.1234567, 20.7654321], [10.2, 20.3]]}},
                    {"type": "Feature", "properties": {"name": "P"},
                     "geometry": {"type": "Polygon",
                                  "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]}},
                ]}),
                encoding="utf-8",
            )
            kml = convert.convert_file(src, "kml")
            self.assertTrue(kml["ok"], kml)
            body = Path(kml["outputs"][0]).read_text(encoding="utf-8")
            self.assertIn("113.404954,47.123456,0", body)
            self.assertIn("<LineString><coordinates>", body)
            self.assertIn("<Polygon>", body)
            back = convert.convert_file(Path(kml["outputs"][0]), "geojson")
            self.assertTrue(back["ok"], back)
            payload = json.loads(Path(back["outputs"][0]).read_text(encoding="utf-8"))
            kinds = [feature["geometry"]["type"] for feature in payload["features"]]
            self.assertEqual(kinds, ["Point", "LineString", "Polygon"])
            lost = convert.convert_file(src, "csv")
            self.assertFalse(lost["ok"])


class DataTest(unittest.TestCase):
    def test_json_to_csv_jsonl(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "table.json"
            src.write_text('[{"name":"A","x":1},{"name":"B","x":2}]', encoding="utf-8")
            table = convert.convert_file(src, "csv")
            self.assertTrue(table["ok"], table)
            self.assertEqual(Path(table["outputs"][0]).read_text(encoding="utf-8"), "name,x\nA,1\nB,2\n")
            lines = convert.convert_file(src, "jsonl")
            self.assertTrue(lines["ok"], lines)
            self.assertEqual(len(Path(lines["outputs"][0]).read_text(encoding="utf-8").splitlines()), 2)


FONT_SAMPLE = Path("/usr/share/fonts/liberation/LiberationSans-Regular.ttf")


@unittest.skipUnless(FONT_SAMPLE.exists(), "system TTF font not available")
class FontTest(unittest.TestCase):
    def test_ttf_woff_roundtrip(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "font.ttf"
            shutil.copyfile(FONT_SAMPLE, src)
            woff = convert.convert_file(src, "woff")
            self.assertTrue(woff["ok"], woff)
            self.assertEqual(Path(woff["outputs"][0]).read_bytes()[:4], b"wOFF")
            back = convert.convert_file(Path(woff["outputs"][0]), "ttf")
            self.assertTrue(back["ok"], back)
            self.assertTrue(Path(back["outputs"][0]).read_bytes().startswith(b"\x00\x01\x00\x00"))


class Model3DTest(unittest.TestCase):
    def test_obj_glb_roundtrip_and_preview(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "cube.obj"
            src.write_text(
                "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nv 0 0 1\nv 1 0 1\nv 1 1 1\nv 0 1 1\n"
                "f 1 2 3 4\nf 5 6 7 8\nf 1 2 6 5\nf 2 3 7 6\nf 3 4 8 7\nf 4 1 5 8\n",
                encoding="utf-8",
            )
            glb = convert.convert_file(src, "glb")
            self.assertTrue(glb["ok"], glb)
            self.assertEqual(Path(glb["outputs"][0]).read_bytes()[:4], b"glTF")
            back = convert.convert_file(Path(glb["outputs"][0]), "obj")
            self.assertTrue(back["ok"], back)
            lines = Path(back["outputs"][0]).read_text(encoding="utf-8").splitlines()
            self.assertEqual(sum(1 for line in lines if line.startswith("v ")), 8)
            self.assertGreaterEqual(sum(1 for line in lines if line.startswith("f ")), 6)
            if convert.find_engine("magick"):
                preview = convert.convert_file(src, "png")
                self.assertTrue(preview["ok"], preview)
                self.assertTrue(Path(preview["outputs"][0]).read_bytes().startswith(b"\x89PNG"))


class CadTest(unittest.TestCase):
    def test_dxf_to_svg(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "draw.dxf"
            src.write_text(
                "0\nSECTION\n2\nENTITIES\n0\nLINE\n10\n0\n20\n0\n11\n100\n21\n50\n"
                "0\nCIRCLE\n10\n50\n20\n25\n40\n20\n0\nENDSEC\n0\n",
                encoding="utf-8",
            )
            result = convert.convert_file(src, "svg")
            self.assertTrue(result["ok"], result)
            body = Path(result["outputs"][0]).read_text(encoding="utf-8")
            self.assertIn("<line", body)
            self.assertIn("<circle", body)


@unittest.skipUnless(
    convert.find_engine("pdftocairo") and convert.find_engine("magick"),
    "poppler or ImageMagick not installed",
)
class PdfSlidesTest(unittest.TestCase):
    def test_pdf_to_pptx_picture_slides(self):
        import zipfile

        with tempfile.TemporaryDirectory() as temp:
            png = Path(temp) / "tiny.png"
            png.write_bytes(TINY_PNG)
            pdf = convert.convert_file(png, "pdf")
            self.assertTrue(pdf["ok"], pdf)
            slides = convert.convert_file(Path(pdf["outputs"][0]), "pptx")
            self.assertTrue(slides["ok"], slides)
            with zipfile.ZipFile(slides["outputs"][0]) as archive:
                names = archive.namelist()
                self.assertIn("ppt/slides/slide1.xml", names)
                self.assertIn("ppt/media/image1.jpeg", names)


@unittest.skipUnless(convert.find_engine("magick"), "ImageMagick not installed")
class MagickTest(unittest.TestCase):
    def test_image_conversion(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "tiny.png"
            src.write_bytes(TINY_PNG)
            result = convert.convert_file(src, "jpg")
            self.assertTrue(result["ok"], result)
            out = Path(result["outputs"][0])
            self.assertEqual(out.parent, src.parent)
            self.assertTrue(out.read_bytes().startswith(b"\xff\xd8"))

    def test_multiframe_output_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            src = folder / "clip.gif"
            subprocess.run(
                ["magick", "-size", "8x8", "xc:red", "-size", "8x8", "xc:blue", "-delay", "10", str(src)],
                check=True,
            )
            existing = folder / "clip-0.png"
            existing.write_bytes(b"keep")
            result = convert.convert_file(src, "png")
            self.assertTrue(result["ok"], result)
            self.assertEqual(existing.read_bytes(), b"keep")
            self.assertEqual(len(result["outputs"]), 2)
            for output in result["outputs"]:
                self.assertTrue(Path(output).is_file())


@unittest.skipUnless(convert.find_engine("ffmpeg"), "FFmpeg not installed")
class FfmpegTest(unittest.TestCase):
    def test_audio_conversion(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / "tone.wav"
            with wave.open(str(src), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(8000)
                wav.writeframes(b"\x00\x00" * 800)
            result = convert.convert_file(src, "mp3")
            self.assertTrue(result["ok"], result)
            self.assertGreater(Path(result["outputs"][0]).stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
