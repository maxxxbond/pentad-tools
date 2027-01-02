import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
import zlib

from pentad_tools.cli import runner_argv
from pentad_tools.catalog import TOOLS


def png_bytes(width=4, height=3):
    def part(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + part(b"IDAT", zlib.compress((b"\0" + b"\x21\x64\x90" * width) * height))
        + part(b"IEND", b"")
    )


def pdf_bytes(word):
    stream = f"BT /F1 14 Tf 50 100 Td ({word}) Tj ET".encode()
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Count 1/Kids[3 0 R]>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 150]/Resources<</Font<</F1 4 0 R>>>>/Contents 5 0 R>>",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
        f"<</Length {len(stream)}>>\nstream\n".encode() + stream + b"\nendstream",
    ]
    data = b"%PDF-1.4\n"
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    pos = len(data)
    data += b"xref\n0 6\n0000000000 65535 f \n"
    for off in offsets[1:]:
        data += f"{off:010d} 00000 n \n".encode()
    return data + f"trailer\n<</Size 6/Root 1 0 R>>\nstartxref\n{pos}\n%%EOF\n".encode()


class Contract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("PENTAD_", "HYPRLAND", "SWAY", "NIRI", "QT_", "QML"))
            and k not in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_CURRENT_DESKTOP")
        }
        for k in (
            "HOME",
            "XDG_CONFIG_HOME",
            "XDG_CACHE_HOME",
            "XDG_DATA_HOME",
            "XDG_RUNTIME_DIR",
        ):
            p = self.root / k
            p.mkdir(mode=0o700)
            self.env[k] = str(p)

    def run_raw(self, raw, ver="1"):
        cmd = runner_argv()
        cmd[-1] = ver
        cp = subprocess.run(
            cmd, input=raw, cwd=self.root, env=self.env, capture_output=True, timeout=60
        )
        self.assertEqual(cp.stderr, b"")
        self.assertEqual(len(cp.stdout.splitlines()), 1)
        result = json.loads(cp.stdout)
        self.assertEqual(cp.returncode, 0 if result["ok"] else 1)
        return result

    def job(self, op, files, **opts):
        return self.run_raw(
            json.dumps(
                dict(operation=op, inputs=[p.as_uri() for p in files], options=opts)
            ).encode()
        )

    def test_ambiguous_file_uris_cannot_select_another_file(self):
        sample = self.root / "sample"
        sample.write_bytes(b"fixture")
        literal = self.root / "name%xx"
        literal.write_bytes(b"literal")
        uri = sample.as_uri()
        for value in (uri.replace("sample", "sam\tple"), " " + uri, uri + "?", uri + "#",
                      literal.as_uri().replace("%25", "%")):
            with self.subTest(value=value):
                request = {"operation": "checksum", "inputs": [value]}
                self.assertFalse(self.run_raw(json.dumps(request).encode())["ok"])
        escaped = self.root / "tab\t%?#"
        escaped.write_bytes(b"escaped")
        self.assertTrue(self.job("checksum", [escaped])["ok"])

    def test_non_utf8_uri_does_not_select_an_existing_file(self):
        replacement = self.root / "bad\ufffd"
        replacement.write_bytes(b"valid replacement")
        with open(os.fsencode(self.root) + b"/bad\xff", "wb") as stream:
            stream.write(b"non-UTF8 filename")
        for suffix in ("bad%FF", "bad%C0%AF", "bad%ED%A0%80", "bad\udcff", "bad\ud800"):
            with self.subTest(suffix=repr(suffix)):
                result = self.run_raw(json.dumps({"operation":"checksum", "inputs":[self.root.as_uri()+"/"+suffix]}).encode())
                self.assertFalse(result["ok"])
        self.assertTrue(self.job("checksum", [replacement])["ok"])

    def test_bad_request_no_side_effect(self):
        for raw in [
            b"{}",
            b"{not JSON",
            b"[]",
            b"x" * (1024 * 1024 + 1),
            b'{"operation":"image.convert","inputs":["https://example.invalid/a.png"]}',
            b'{"operation":"text.translate","inputs":[]}',
        ]:
            with self.subTest(case=raw[:45]):
                self.assertFalse(self.run_raw(raw)["ok"])
        self.assertFalse(self.run_raw(b"{}", "2")["ok"])
        self.assertListEqual(list(self.root.glob(".pentad-tool-*")), [])

    def test_cli_rejects_ambiguous_jobs_before_execution(self):
        sample = self.root / "sample.txt"
        sample.write_bytes(b"fixture")
        inputs = json.dumps([sample.as_uri()])
        body = '{"operation":"checksum","inputs":' + inputs
        for fields in (
            ',"operation":"checksum"',
            ',"inputs":' + inputs,
            ',"options":{"algorithm":"sha512","algorithm":"sha256"}',
        ):
            with self.subTest(fields=fields):
                proc = subprocess.run(
                    [sys.executable, "-m", "pentad_tools", "run", "--protocol", "1"],
                    input=(body + fields + "}").encode(),
                    env=self.env, capture_output=True, timeout=10,
                )
                self.assertEqual(proc.returncode, 1)
                result = json.loads(proc.stdout)
                self.assertIs(result["ok"], False)
                self.assertNotIn("text", result)
        self.assertTrue(self.job("checksum", [sample])["ok"])
        self.assertEqual(sample.read_bytes(), b"fixture")

    def test_discovery_no_gui_or_desktop(self):
        cmd = [sys.executable, "-m", "pentad_tools", "list"]
        cp = subprocess.run(cmd, capture_output=True, check=True, env=self.env)
        data = json.loads(cp.stdout)
        self.assertEqual(data["protocol"], 1)
        self.assertSetEqual(set(TOOLS), {s["id"] for s in data["operations"]})

    def test_exact_unicode_paths_and_checksum(self):
        src = self.root / "зразок #1%.bin"
        src.write_bytes(b"abc")
        r = self.job("checksum", [src])
        self.assertTrue(r["ok"], r)
        self.assertIn(hashlib.sha256(b"abc").hexdigest(), r["text"])
        self.assertFalse(self.job("checksum", [src], algorithm="bad")["ok"])
        self.assertEqual(src.read_bytes(), b"abc")
        self.assertFalse(any(self.root.glob(".pentad-tool-*")))

    @unittest.skipUnless(shutil.which("magick"), "Requires ImageMagick 7")
    def test_image_convert_resize_rotate_and_collision(self):
        src = self.root / "photo.png"
        initial = png_bytes(10, 4)
        src.write_bytes(initial)
        occupied = self.root / "photo.jpg"
        occupied.write_bytes(b"keep")
        r = self.job("image.convert", [src], format="jpg")
        self.assertTrue(r["ok"], r)
        jpeg = self.root / r["outputs"][0]["name"]
        self.assertNotEqual(jpeg, occupied)
        self.assertTrue(jpeg.read_bytes().startswith(b"\xff\xd8"))
        self.assertEqual(occupied.read_bytes(), b"keep")
        for op, opts, size in [
            ("image.resize", {"size": "50%"}, (5, 2)),
            ("image.rotate", {"transform": "90"}, (4, 10)),
        ]:
            r = self.job(op, [src], **opts)
            self.assertTrue(r["ok"], r)
            out = self.root / r["outputs"][0]["name"]
            self.assertEqual(struct.unpack(">II", out.read_bytes()[16:24]), size)
        self.assertEqual(src.read_bytes(), initial)
        self.assertFalse(any(self.root.glob(".pentad-tool-*")))

    @unittest.skipUnless(
        shutil.which("tesseract") and shutil.which("magick"),
        "Requires installed OCR and image fixture producer",
    )
    def test_reads_real_text_for_capture_without_creating_export(self):
        src = self.root / "words.png"
        subprocess.run(
            [
                "magick",
                "-size",
                "700x160",
                "xc:white",
                "-font",
                "DejaVu-Sans",
                "-pointsize",
                "56",
                "-fill",
                "black",
                "-gravity",
                "center",
                "-annotate",
                "0",
                "DESKTOP TOOLS",
                str(src),
            ],
            check=True,
        )
        r = self.job("image.ocr", [src])
        self.assertTrue(r["ok"], r)
        self.assertIn("DESKTOP TOOLS", r["text"].upper())
        self.assertEqual(r.get("outputs"), [])

    @unittest.skipUnless(
        shutil.which("ffmpeg") and shutil.which("ffprobe"),
        "Requires ffmpeg and ffprobe",
    )
    def test_media_exports(self):
        src = self.root / "test.mkv"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=red:s=64x64:r=5:d=0.4",
                "-c:v",
                "ffv1",
                str(src),
            ],
            check=True,
        )
        r = self.job("media.gif", [src])
        self.assertTrue(r["ok"], r)
        self.assertTrue(
            (self.root / r["outputs"][0]["name"]).read_bytes().startswith(b"GIF8")
        )
        snd = self.root / "silence.wav"
        with wave.open(str(snd), "wb") as f:
            f.setparams((1, 2, 8000, 0, "NONE", ""))
            f.writeframes(bytes(3200))
        r = self.job("media.audio", [snd], format="flac")
        self.assertTrue(r["ok"], r)
        self.assertTrue(
            (self.root / r["outputs"][0]["name"]).read_bytes().startswith(b"fLaC")
        )

    @unittest.skipUnless(
        shutil.which("qpdf") and shutil.which("pdftotext"), "Requires qpdf and Poppler"
    )
    def test_pdf_order_and_text(self):
        first = self.root / "A.pdf"
        first.write_bytes(pdf_bytes("ONE"))
        second = self.root / "B.pdf"
        second.write_bytes(pdf_bytes("TWO"))
        r = self.job("pdf.merge", [second, first])
        self.assertTrue(r["ok"], r)
        merged = self.root / r["outputs"][0]["name"]
        count = subprocess.check_output(["qpdf", "--show-npages", str(merged)]).strip()
        self.assertEqual(count, b"2")
        r = self.job("pdf.text", [merged])
        self.assertTrue(r["ok"], r)
        self.assertLess(r["text"].index("TWO"), r["text"].index("ONE"))


if __name__ == "__main__":
    unittest.main()
