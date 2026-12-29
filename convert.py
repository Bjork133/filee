#!/usr/bin/env python3
"""Offline file conversion helper for the Filee Serpantinum plugin.

Commands:
    convert.py catalog
        Print the supported source kinds, targets and installed engines as JSON.
    convert.py convert <source> <target>
        Convert one file next to the source. Print {"ok": true, "outputs": [...]}
        or {"ok": false, "error": "..."} as JSON.

Only the Python standard library is used. External engines are called without a
shell: ImageMagick (magick/convert), FFmpeg, LibreOffice, poppler, Ghostscript
and WOFF2; Office Open XML variants and colour palettes are handled in Python.
"""

import base64
import binascii
import bz2
import ctypes
import csv
import email
import email.policy
import gzip
import html
import io
import json
import lzma
import math
import os
import posixpath
import re
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path


ENGINE_LABELS = {
    "magick": "ImageMagick",
    "ffmpeg": "FFmpeg",
    "libreoffice": "LibreOffice",
    "pdftocairo": "poppler",
    "pdftotext": "poppler",
    "pdftohtml": "poppler",
    "ghostscript": "Ghostscript",
    "woff2_compress": "woff2",
    "woff2_decompress": "woff2",
    "ooxml": "Office Open XML",
    "palette": "Color palettes",
    "archive": "Archives",
    "markdown": "Markdown",
    "subtitles": "Subtitles",
    "ebook": "E-books",
    "email": "E-mail",
    "geo": "Geospatial data",
    "font": "Fonts",
    "data": "Data",
    "pandoc": "Pandoc",
    "calibre": "Calibre",
    "pdf-slides": "PDF slides",
    "model3d": "3D models",
    "cad": "CAD",
    "7zip": "7-Zip",
    "libredwg": "LibreDWG",
}

ARCHIVE_ZIP_EXTS = {"zip", "jar", "zxp", "nupkg", "apks", "aab", "msix",
                    "mcpack", "mcaddon", "mcworld", "mctemplate", "mrpack"}
ARCHIVE_TAR_EXTS = {"tar", "tgz", "tbz2", "txz"}
ARCHIVE_WRITE_TARGETS = ["zip", "tar", "tgz", "tbz2", "txz"]
COMPRESSED_FORMATS = ["gz", "bz2", "xz"]
BUILTIN_ENGINES = {"ooxml", "palette", "archive", "markdown", "subtitles",
                   "ebook", "email", "geo", "font", "data", "pdf-slides", "model3d", "cad"}

KINDS = {}


def _kind(kind, extensions):
    for ext in extensions.split():
        KINDS[ext] = kind


# ImageMagick reads/writes these. Based on Filee's format registry, minus internal aliases.
_kind(
    "image",
    "png jpg jpeg jpe jfif jif webp tiff tif bmp dib gif ico avif heic heif hif jxl "
    "jp2 j2k jpf jpx psd psb tga icb vda vst ppm pgm pbm pnm icns apng mng qoi dds "
    "pcx cur ani xpm xbm wbmp pam pfm sgi rgb rgba bw ras sun miff dcm dicom pcd exr "
    "hdr dpx fits fts hgt cal cals xcf kra kra~ ora pdn vtf blp lbm ilbm iff aseprite "
    "livp jxr wdp hdp dng cr2 cr3 crw nef nrw arw srf sr2 orf rw2 raf pef dcr kdc erf "
    "mos mrw x3f 3fr fff iiq mef rwl srw raw insp",
)
_kind(
    "vector",
    "svg svgz eps epsf epsi ps ai ait emf wmf cdr cgm plt hpgl hpg hgl vsd vsdx dst "
    "jef pes odg canvas excalidraw mol xmind drawio dio fodg",
)
_kind(
    "audio",
    "mp3 m4a m4b m4r aac wav wave flac ogg oga opus wma aiff aif aifc ac3 amr au snd "
    "caf weba mka mp2 mpa dss voc wv tta w64 eac3 ec3 ape mpc mpp mp+ tak dsf dff dts "
    "spx qta xm it s3m mid midi musicxml mxl aup4 aup3",
)
_kind(
    "video",
    "mp4 mpg4 m4v mov qt quicktime mkv webm avi divx wmv asf flv f4v mpg mpeg mpe "
    "m1v m2v dat ts trp m2ts mts m2t 3gp 3gpp 3g2 ogv vob ifo mod tod dv dif mxf y4m "
    "ivf nut rm rmvb swf wtv dvr-ms dvr cavs usm m4s m3u8 dav nov bik flc fli h265 "
    "265 hevc h264 264",
)
_kind("pdf", "pdf")
_kind(
    "document",
    "docx docm dotx dotm doc dot wbk odt fodt ott rtf wps ofd xps oxps dwfx wpd lwp "
    "abw zabw pages sdw cwk mcw 602 psw pub p7m bak",
)
_kind("text", "txt log md markdown html htm xhtml")
_kind("email", "eml msg mht mhtml pst")
_kind(
    "ebook",
    "epub kepub fb2 mobi azw azw3 azw4 prc lit lrf chm pdb pml rb snb tcr oeb "
    "htmlz txtz cbz cbr cb7 cbt cbc",
)
_kind("geo", "geojson kml gpx rtz osm")
_kind("data", "json jsonl ndjson")
_kind("model3d", "glb gltf stl obj 3mf ply fbx 3ds mdl smd")
_kind("cad", "dwg dxf")
_kind(
    "spreadsheet",
    "xlsx xlsm xltx xls xlt xlsb ods ots fods csv tsv tab et numbers sdc omv",
)
_kind(
    "presentation",
    "pptx pptm potx potm ppsx ppsm ppt pps pot odp otp fodp key dps sda sdd",
)
_kind(
    "subtitle",
    "srt ass ssa vtt smi sami lrc krc ttml dfxp sub scc sup",
)
_kind("font", "ttf otf woff woff2 eot fon ttc otc")
_kind("palette", "pal gpl act")
_kind(
    "archive",
    "zip jar zxp nupkg apks aab msix 7z rar tar tgz tbz2 txz tar7z tz tzst cab cpio "
    "deb rpm dmg iso img lha arj split alz egg gma vpk bsp msi mcpack mcaddon mcworld "
    "mctemplate mrpack",
)
_kind("compressed", "gz bz2 xz lzma z lz zst")


IMAGE_TARGETS = [
    "jpg", "png", "webp", "avif", "heic", "jxl", "jp2", "psd", "psb", "tga",
    "ppm", "mng", "ico", "cur", "tiff", "bmp", "gif", "qoi",
    "dds", "pcx", "xpm", "xbm", "wbmp", "pam", "pfm", "sgi", "ras", "miff",
    "dpx", "exr", "hdr", "fits", "cal", "aseprite", "svgz", "svg", "pdf", "eps", "ps",
]

AUDIO_TARGETS = [
    "mp3", "m4a", "m4b", "m4r", "aac", "wav", "flac", "ogg", "opus", "wma",
    "aiff", "ac3", "eac3", "au", "caf", "weba", "mka", "mp2", "voc", "wv",
    "tta", "w64", "spx",
]

VIDEO_TARGETS = [
    "mp4", "m4v", "mov", "mkv", "webm", "avi", "wmv", "flv", "mpg", "ts",
    "m2ts", "3gp", "3g2", "ogv", "vob", "y4m", "ivf", "nut",
]

DOCUMENT_TARGETS = [
    "pdf", "docx", "docm", "dotx", "dotm", "doc", "dot", "odt", "fodt", "ott",
    "rtf", "txt", "html", "xhtml", "wps",
]

TEXT_TARGETS = ["txt", "html", "xhtml", "epub", "fb2"]

SPREADSHEET_TARGETS = [
    "pdf", "xlsx", "xlsm", "xltx", "xls", "xlt", "ods", "ots", "fods", "csv",
    "tsv", "html",
]

PRESENTATION_TARGETS = [
    "pdf", "pptx", "pptm", "potx", "potm", "ppsx", "ppsm", "ppt", "odp", "otp", "fodp",
    "html", "png", "jpg",
]

SUBTITLE_TARGETS = ["srt", "vtt", "ass", "ssa", "lrc", "smi", "ttml", "sub", "txt"]
FONT_TARGETS = ["ttf", "woff", "woff2"]
MODEL3D_TARGETS = ["glb", "gltf", "stl", "obj", "3mf", "ply", "smd", "png", "jpg"]
CAD_TARGETS = ["svg", "pdf", "png", "jpg"]

TARGETS = {
    "image": [{"to": t, "engine": "magick"} for t in IMAGE_TARGETS],
    "vector": [{"to": t, "engine": "magick"} for t in IMAGE_TARGETS],
    "audio": [{"to": t, "engine": "ffmpeg"} for t in AUDIO_TARGETS],
    "video": [{"to": t, "engine": "ffmpeg"} for t in VIDEO_TARGETS],
    "document": [{"to": t, "engine": "libreoffice"} for t in DOCUMENT_TARGETS] + [
        {"to": "md", "engine": "pandoc"},
    ],
    "text": [
        {"to": t, "engine": "libreoffice"} for t in TEXT_TARGETS
        if t not in ("epub", "fb2")
    ] + [
        {"to": "epub", "engine": "ebook"},
        {"to": "fb2", "engine": "ebook"},
    ],
    "email": [
        {"to": "html", "engine": "email"},
        {"to": "txt", "engine": "email"},
        {"to": "zip", "engine": "email"},
    ],
    "ebook": [
        {"to": "epub", "engine": "ebook"},
        {"to": "fb2", "engine": "ebook"},
        {"to": "txt", "engine": "ebook"},
        {"to": "html", "engine": "ebook"},
        {"to": "mobi", "engine": "calibre"},
        {"to": "azw3", "engine": "calibre"},
    ],
    "data": [
        {"to": "json", "engine": "data"},
        {"to": "jsonl", "engine": "data"},
        {"to": "csv", "engine": "data"},
        {"to": "tsv", "engine": "data"},
        {"to": "txt", "engine": "data"},
    ],
    "geo": [
        {"to": "geojson", "engine": "geo"},
        {"to": "kml", "engine": "geo"},
        {"to": "gpx", "engine": "geo"},
        {"to": "csv", "engine": "geo"},
        {"to": "tsv", "engine": "geo"},
    ],
    "spreadsheet": [{"to": t, "engine": "libreoffice"} for t in SPREADSHEET_TARGETS],
    "presentation": [{"to": t, "engine": "libreoffice"} for t in PRESENTATION_TARGETS],
    "subtitle": [{"to": t, "engine": "subtitles"} for t in SUBTITLE_TARGETS],
    "font": [{"to": t, "engine": "font"} for t in FONT_TARGETS],
    "palette": [
        {"to": "gpl", "engine": "palette"},
        {"to": "act", "engine": "palette"},
        {"to": "txt", "engine": "palette"},
        {"to": "json", "engine": "palette"},
        {"to": "svg", "engine": "palette"},
    ],
    "archive": [{"to": t, "engine": "archive"} for t in ARCHIVE_WRITE_TARGETS],
    "compressed": [{"to": t, "engine": "archive"} for t in COMPRESSED_FORMATS],
    "model3d": [{"to": t, "engine": "model3d"} for t in MODEL3D_TARGETS],
    "cad": [{"to": t, "engine": "cad"} for t in CAD_TARGETS],
    "pdf": [
        {"to": "png", "engine": "pdftocairo"},
        {"to": "jpg", "engine": "pdftocairo"},
        {"to": "tiff", "engine": "pdftocairo"},
        {"to": "svg", "engine": "pdftocairo"},
        {"to": "eps", "engine": "pdftocairo"},
        {"to": "ps", "engine": "pdftocairo"},
        {"to": "txt", "engine": "pdftotext"},
        {"to": "pptx", "engine": "pdf-slides"},
        {"to": "odg", "engine": "libreoffice"},
    ],
}

AUDIO_ARGS = {
    "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
    "m4a": ["-c:a", "aac", "-b:a", "192k"],
    "m4b": ["-c:a", "aac", "-b:a", "192k"],
    "m4r": ["-c:a", "aac", "-b:a", "192k", "-f", "ipod"],
    "aac": ["-c:a", "aac", "-b:a", "192k"],
    "wav": ["-c:a", "pcm_s16le"],
    "flac": ["-c:a", "flac"],
    "ogg": ["-c:a", "libvorbis", "-q:a", "5"],
    "opus": ["-c:a", "libopus", "-b:a", "128k"],
    "weba": ["-c:a", "libopus", "-b:a", "128k", "-f", "webm"],
    "spx": ["-c:a", "libvorbis", "-q:a", "5", "-f", "ogg"],
}

VIDEO_ARGS = {
    "mp4": ["-c:v", "libx264", "-crf", "23", "-preset", "veryfast", "-c:a", "aac", "-b:a", "128k"],
    "mkv": ["-c:v", "libx264", "-crf", "23", "-preset", "veryfast", "-c:a", "aac", "-b:a", "128k"],
    "mov": ["-c:v", "libx264", "-crf", "23", "-preset", "veryfast", "-c:a", "aac", "-b:a", "128k"],
    "webm": ["-c:v", "libvpx-vp9", "-crf", "36", "-b:v", "0", "-c:a", "libopus", "-b:a", "96k"],
    "avi": ["-c:v", "mpeg4", "-q:v", "5", "-c:a", "libmp3lame", "-q:a", "4"],
    "mpg": ["-c:v", "mpeg2video", "-c:a", "mp2"],
    "3gp": ["-c:v", "libx264", "-c:a", "aac", "-f", "3gp"],
    "3g2": ["-c:v", "libx264", "-c:a", "aac", "-f", "3g2"],
    # Matches Filee's built-in GIF preset: 12 fps, width capped at 480 px.
    "gif": ["-vf", "fps=12,scale='min(480,iw)':-2:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse", "-loop", "0"],
}


class ConversionError(Exception):
    def __init__(self, code, detail="", tool=""):
        super().__init__(detail or code)
        self.code = code
        self.detail = detail
        self.tool = tool


def find_engine(engine):
    if engine == "magick":
        return shutil.which("magick") or shutil.which("convert")
    if engine == "libreoffice":
        return shutil.which("libreoffice") or shutil.which("soffice")
    if engine == "ghostscript":
        return shutil.which("gs") or shutil.which("gswin64c") or shutil.which("gswin32c")
    if engine in BUILTIN_ENGINES:
        return engine
    return shutil.which(engine)


def magick_writable_formats(binary):
    try:
        result = subprocess.run(
            [binary, "-list", "format"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    formats = set()
    for line in result.stdout.splitlines():
        match = re.match(r"^\s*([A-Za-z0-9]+)\*?\s+\S+\s+([rw-]{2})[+-]?\s", line)
        if match and match.group(2)[1] == "w":
            formats.add(match.group(1).upper())
    return formats


def catalog():
    engines = {name: bool(find_engine(name)) for name in ENGINE_LABELS}
    targets = {kind: list(entries) for kind, entries in TARGETS.items()}
    magic = find_engine("magick")
    if magic:
        writable = magick_writable_formats(magic)
        if writable:
            for kind in ("image", "vector"):
                targets[kind] = [
                    entry for entry in targets[kind]
                    if entry["engine"] != "magick" or entry["to"].upper() in writable
                ]
    # CSV/TSV keep only points; shape-capable geo sources would lose lines and areas.
    targets_by_ext = {
        ext: [entry for entry in targets["geo"] if entry["to"] not in ("csv", "tsv")]
        for ext in ("geojson", "kml", "gpx", "rtz", "osm")
    }
    return {
        "kinds": KINDS,
        "targets": targets,
        "targetsByExt": targets_by_ext,
        "engines": engines,
        "labels": ENGINE_LABELS,
    }


CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
SS_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

OOXML_VARIANTS = {
    "docx": ("word", "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml", False),
    "docm": ("word", "application/vnd.ms-word.document.macroEnabled.main+xml", True),
    "dotx": ("word", "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml", False),
    "dotm": ("word", "application/vnd.ms-word.template.macroEnabledTemplate.main+xml", True),
    "xlsx": ("excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml", False),
    "xlsm": ("excel", "application/vnd.ms-excel.sheet.macroEnabled.main+xml", True),
    "xltx": ("excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.template.main+xml", False),
    "pptx": ("powerpoint", "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml", False),
    "pptm": ("powerpoint", "application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml", True),
    "potx": ("powerpoint", "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml", False),
    "potm": ("powerpoint", "application/vnd.ms-powerpoint.template.macroEnabled.main+xml", True),
    "ppsx": ("powerpoint", "application/vnd.openxmlformats-officedocument.presentationml.slideshow.main+xml", False),
    "ppsm": ("powerpoint", "application/vnd.ms-powerpoint.slideshow.macroEnabled.main+xml", True),
}

OOXML_MACRO_TYPES = {
    "application/vnd.ms-office.vbaProject",
    "application/vnd.ms-office.vbaProjectSignature",
    "application/vnd.ms-office.vbaProjectSignatureAgile",
    "application/vnd.ms-office.vbaProjectSignatureV3",
    "application/vnd.ms-word.vbaData+xml",
    "application/vnd.ms-word.keyMapCustomizations+xml",
    "application/vnd.ms-excel.macrosheet+xml",
    "application/vnd.ms-excel.intlmacrosheet+xml",
}


def target_engine(kind, target, ext=None):
    if ext == "pdf" and target in ("eps", "ps") and find_engine("ghostscript"):
        return "ghostscript"
    if kind == "vector" and ext in ("eps", "epsf", "epsi", "ps") and target in ("pdf", "png"):
        if find_engine("ghostscript"):
            return "ghostscript"
    if ext in OOXML_VARIANTS and target in OOXML_VARIANTS:
        if ext != target and OOXML_VARIANTS[ext][0] == OOXML_VARIANTS[target][0]:
            return "ooxml"
    if ext in ("md", "markdown") and target in ("html", "txt"):
        return "markdown"
    for entry in TARGETS.get(kind, []):
        if entry["to"] == target:
            return entry["engine"]
    return None


def source_ext(path):
    name = Path(path).name.lower()
    for suffix, short in (
        (".tar.gz", "tgz"), (".tar.bz2", "tbz2"), (".tar.xz", "txz"), (".tar.zst", "tzst"),
    ):
        if name.endswith(suffix):
            return short
    return Path(path).suffix.lower().lstrip(".")


def output_stem(src):
    name = src.name
    lower = name.lower()
    for suffix in (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst"):
        if lower.endswith(suffix):
            return name[:-len(suffix)]
    return src.stem


def allocate_outputs(src, ext, count):
    """Pick output paths next to src without touching src or existing files."""
    directory = src.parent
    source = src.resolve()
    attempt = 1
    while True:
        base = output_stem(src) if attempt == 1 else f"{output_stem(src)}-{attempt}"
        if count == 1:
            candidates = [directory / f"{base}.{ext}"]
        else:
            candidates = [directory / f"{base}-{i + 1}.{ext}" for i in range(count)]
        if all(not path.exists() and path.resolve() != source for path in candidates):
            return candidates
        attempt += 1


def _move_no_overwrite(source, destination):
    """Move a finished file into place without ever replacing an existing path."""
    try:
        os.link(source, destination)
    except FileExistsError:
        raise ConversionError("failed", detail="output file already exists")
    except OSError:
        try:
            fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            raise ConversionError("failed", detail="output file already exists")
        os.close(fd)
        try:
            shutil.copy2(source, destination)
        except Exception:
            try:
                os.unlink(destination)
            except OSError:
                pass
            raise
        os.unlink(source)
    else:
        os.unlink(source)


def _preexec_fn(parent_pid):
    """Make a child die with this script so tools like ffmpeg do not linger."""
    def setup():
        if not sys.platform.startswith("linux"):
            return
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            libc.prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG
        except Exception:
            pass
        if os.getppid() != parent_pid:
            os._exit(1)
    return setup


def run_checked(argv, engine, cwd=None):
    try:
        result = subprocess.run(
            argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            check=False, cwd=cwd, preexec_fn=_preexec_fn(os.getpid()),
        )
    except FileNotFoundError:
        raise ConversionError("missing_tool", tool=ENGINE_LABELS.get(engine, engine))
    if result.returncode != 0:
        lines = [
            line.strip()
            for line in (result.stderr or result.stdout).splitlines()
            if line.strip()
        ]
        detail = lines[-1] if lines else f"exit {result.returncode}"
        raise ConversionError("failed", detail=detail)


def _natural_key(name):
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)]


def convert_magick(binary, src, target):
    if target == "svg":
        probe = subprocess.run(
            [binary, "identify", "-format", "%w %h", str(src)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False,
        )
        if probe.returncode != 0 or not probe.stdout.strip():
            raise ConversionError("failed", detail=probe.stderr.strip() or "identify failed")
        size = probe.stdout.strip().split()
        if len(size) < 2:
            raise ConversionError("failed", detail="identify returned no size")
        png = subprocess.run(
            [binary, str(src), "-quality", "90", "png:-"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )
        if png.returncode != 0 or not png.stdout:
            detail = png.stderr.decode("utf-8", "replace").strip()
            raise ConversionError("failed", detail=detail or "magick failed")
        data = base64.b64encode(png.stdout).decode("ascii")
        width, height = size[0], size[1]
        with tempfile.TemporaryDirectory(prefix="filee-magick-") as temp:
            work = Path(temp) / "out.svg"
            work.write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
                f'viewBox="0 0 {width} {height}"><image width="{width}" height="{height}" '
                f'href="data:image/png;base64,{data}"/></svg>\n',
                encoding="utf-8",
            )
            out = allocate_outputs(src, "svg", 1)[0]
            _move_no_overwrite(work, out)
            return [out]
    with tempfile.TemporaryDirectory(prefix="filee-magick-") as temp:
        folder = Path(temp)
        work = folder / f"out.{target}"
        run_checked([binary, str(src), "-quality", "90", str(work)], "magick")
        produced = sorted(
            (path for path in folder.iterdir() if path.is_file()),
            key=lambda path: _natural_key(path.name),
        )
        if not produced:
            raise ConversionError("no_output")
        outputs = allocate_outputs(src, target, len(produced))
        for path, out in zip(produced, outputs):
            _move_no_overwrite(path, out)
        return outputs


def convert_ffmpeg(binary, src, target):
    with tempfile.TemporaryDirectory(prefix="filee-ffmpeg-") as temp:
        work = Path(temp) / f"out.{target}"
        cmd = [binary, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(src)]
        if target in AUDIO_ARGS:
            cmd += ["-vn"] + AUDIO_ARGS[target]
        elif target in VIDEO_ARGS:
            cmd += VIDEO_ARGS[target]
        cmd.append(str(work))
        run_checked(cmd, "ffmpeg")
        if not work.is_file():
            raise ConversionError("no_output")
        out = allocate_outputs(src, target, 1)[0]
        _move_no_overwrite(work, out)
        return [out]


def convert_libreoffice(binary, src, target, kind):
    with tempfile.TemporaryDirectory(prefix="filee-lo-") as temp:
        profile = Path(temp) / "profile"
        outdir = Path(temp) / "out"
        outdir.mkdir()
        convert_to = target
        if target == "tsv":
            # Tab-separated CSV export filter.
            convert_to = "tsv:Text - txt - csv (StarCalc):9,34,76,1,,0,false,true,false"
        infilter = []
        if kind == "pdf" and target == "odg":
            infilter = ["--infilter=draw_pdf_import"]
        cmd = [
            binary,
            "--headless",
            "--norestore",
            "--invisible",
            "--nolockcheck",
            f"-env:UserInstallation={profile.as_uri()}",
            *infilter,
            "--convert-to",
            convert_to,
            "--outdir",
            str(outdir),
            str(src),
        ]
        run_checked(cmd, "libreoffice")
        produced = sorted(path for path in outdir.iterdir() if path.is_file())
        if not produced:
            raise ConversionError("no_output")
        wanted = target.lower()
        main = next(
            (path for path in produced if path.suffix.lower().lstrip(".") == wanted),
            produced[0],
        )
        out = allocate_outputs(src, target, 1)[0]
        shutil.move(str(main), str(out))
        return [out]


def convert_pdftocairo(binary, src, target, kind):
    with tempfile.TemporaryDirectory(prefix="filee-pdf-") as temp:
        folder = Path(temp)
        flag = {
            "png": ["-png"],
            "jpg": ["-jpeg", "-jpegopt", "quality=90"],
            "tiff": ["-tiff"],
            "svg": ["-svg"],
            "eps": ["-eps", "-f", "1", "-l", "1"],
            "ps": ["-ps"],
        }[target]
        output = folder / f"out.{target}"
        cmd = [binary, *flag, str(src), str(output)]
        run_checked(cmd, "pdftocairo")
        produced = sorted(path for path in folder.iterdir() if path.is_file())
        if not produced:
            raise ConversionError("no_output")
        outputs = allocate_outputs(src, target, len(produced))
        for page, out in zip(produced, outputs):
            shutil.move(str(page), str(out))
        return outputs


def convert_pdftotext(binary, src, target, kind):
    with tempfile.TemporaryDirectory(prefix="filee-pdf-") as temp:
        output = Path(temp) / "out.txt"
        run_checked([binary, "-enc", "UTF-8", str(src), str(output)], "pdftotext")
        if not output.is_file():
            raise ConversionError("no_output")
        out = allocate_outputs(src, target, 1)[0]
        shutil.move(str(output), str(out))
        return [out]


def convert_pdftohtml(binary, src, target, kind):
    result = subprocess.run(
        [binary, "-s", "-noframes", "-stdout", str(src)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False,
    )
    if result.returncode != 0:
        lines = [line.strip() for line in result.stderr.splitlines() if line.strip()]
        raise ConversionError("failed", detail=lines[-1] if lines else f"exit {result.returncode}")
    out = allocate_outputs(src, target, 1)[0]
    out.write_text(result.stdout, encoding="utf-8")
    return [out]


def convert_woff2(binary, src, target, kind):
    with tempfile.TemporaryDirectory(prefix="filee-font-") as temp:
        folder = Path(temp)
        work = folder / ("input" + src.suffix)
        shutil.copyfile(src, work)
        run_checked([binary, str(work)], "woff2", cwd=str(folder))
        produced = sorted(path for path in folder.iterdir() if path.is_file() and path != work)
        if not produced:
            raise ConversionError("no_output")
        out = allocate_outputs(src, target, 1)[0]
        shutil.move(str(produced[0]), str(out))
        return [out]


def convert_ghostscript(binary, src, target, kind):
    with tempfile.TemporaryDirectory(prefix="filee-gs-") as temp:
        output = Path(temp) / f"out.{target}"
        ext = src.suffix.lower().lstrip(".")
        args = [binary, "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER"]
        if target == "pdf":
            args += ["-sDEVICE=pdfwrite", f"-sOutputFile={output}"]
            if ext in ("eps", "epsf", "epsi"):
                args.append("-dEPSCrop")
        elif target == "eps":
            args += ["-sDEVICE=eps2write", f"-sOutputFile={output}"]
        elif target == "ps":
            args += ["-sDEVICE=ps2write", f"-sOutputFile={output}"]
        elif target == "png":
            args += ["-sDEVICE=pngalpha", "-r150", f"-sOutputFile={output}"]
            if ext in ("eps", "epsf", "epsi"):
                args.append("-dEPSCrop")
        else:
            raise ConversionError("bad_target")
        args.append(str(src))
        run_checked(args, "ghostscript")
        if not output.is_file():
            raise ConversionError("no_output")
        out = allocate_outputs(src, target, 1)[0]
        shutil.move(str(output), str(out))
        return [out]


def _ooxml_rels_part(part):
    if "/" in part:
        folder, name = part.rsplit("/", 1)
        return f"{folder}/_rels/{name}.rels"
    return f"_rels/{part}.rels"


def _ooxml_owner(rels_path):
    index = rels_path.find("_rels/")
    folder = rels_path[:index] if index >= 0 else ""
    name = rels_path.rsplit("/", 1)[-1]
    return folder + name[:-len(".rels")]


def _ooxml_resolve(owner, target):
    if target.startswith("/"):
        return target.lstrip("/")
    parts = owner.rsplit("/", 1)[0].split("/") if "/" in owner else []
    for segment in urllib.parse.unquote(target).split("/"):
        if segment == "..":
            if parts:
                parts.pop()
        elif segment not in (".", ""):
            parts.append(segment)
    return "/".join(parts)


def _ooxml_content_type(types_root, part):
    name = "/" + part
    for item in types_root.findall(f"{{{CT_NS}}}Override"):
        if (item.get("PartName") or "").lower() == name.lower():
            return item.get("ContentType")
    ext = part.rsplit(".", 1)[1].lower() if "." in part else ""
    for item in types_root.findall(f"{{{CT_NS}}}Default"):
        if (item.get("Extension") or "").lower() == ext:
            return item.get("ContentType")
    return None


def _ooxml_xml(root):
    namespace = root.tag[1:].split("}")[0] if root.tag.startswith("{") else ""
    if namespace:
        ET.register_namespace("", namespace)
    ET.register_namespace("r", OFFICE_REL_NS)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _ooxml_remove_sheets(workbook, ids):
    sheets = workbook.find(f"{{{SS_NS}}}sheets")
    if sheets is not None:
        kept = []
        for index, sheet in enumerate(list(sheets.findall(f"{{{SS_NS}}}sheet"))):
            if (sheet.get(f"{{{OFFICE_REL_NS}}}id") or "") in ids:
                sheets.remove(sheet)
            else:
                kept.append(index)
        names = workbook.find(f"{{{SS_NS}}}definedNames")
        if names is not None:
            for name in list(names.findall(f"{{{SS_NS}}}definedName")):
                try:
                    local = int(name.get("localSheetId"))
                except (TypeError, ValueError):
                    continue
                if local not in kept:
                    names.remove(name)
                else:
                    name.set("localSheetId", str(kept.index(local)))
    for view in workbook.iter(f"{{{SS_NS}}}workbookView"):
        view.attrib.pop("activeTab", None)
        view.attrib.pop("firstSheet", None)


def convert_ooxml(src, target, kind):
    if target not in OOXML_VARIANTS:
        raise ConversionError("bad_target")
    family, content_type, macros = OOXML_VARIANTS[target]
    try:
        with zipfile.ZipFile(src) as source:
            names = source.namelist()
            if "[Content_Types].xml" not in names:
                raise ConversionError("failed", detail="not an Office Open XML package")
            types = ET.fromstring(source.read("[Content_Types].xml"))
            main = None
            if "_rels/.rels" in names:
                rels = ET.fromstring(source.read("_rels/.rels"))
                for rel in rels.findall(f"{{{REL_NS}}}Relationship"):
                    if (rel.get("Type") or "").endswith("/officeDocument"):
                        main = (rel.get("Target") or "").lstrip("/")
                        break
            if not main:
                raise ConversionError("failed", detail="the package has no main document part")
            override = None
            for item in types.findall(f"{{{CT_NS}}}Override"):
                if (item.get("PartName") or "").lstrip("/").lower() == main.lower():
                    override = item
                    break
            if override is None:
                override = ET.SubElement(types, f"{{{CT_NS}}}Override", {"PartName": "/" + main})
            override.set("ContentType", content_type)

            macro_types = {item.lower() for item in OOXML_MACRO_TYPES}
            removed = set()
            if not macros:
                for name in names:
                    if name.endswith("/"):
                        continue
                    value = _ooxml_content_type(types, name)
                    if value and value.lower() in macro_types:
                        removed.add(name)
                for part in list(removed):
                    removed.add(_ooxml_rels_part(part))
                lowered = {item.lower() for item in removed}
                for item in list(types.findall(f"{{{CT_NS}}}Override")):
                    if (item.get("PartName") or "").lstrip("/").lower() in lowered:
                        types.remove(item)
                for item in list(types.findall(f"{{{CT_NS}}}Default")):
                    if (item.get("ContentType") or "").lower() in macro_types:
                        types.remove(item)

            rels_rewrites = {}
            removed_ids = {}
            if removed:
                lowered = {item.lower() for item in removed}
                for name in names:
                    if not name.lower().endswith(".rels") or name in removed:
                        continue
                    try:
                        rels = ET.fromstring(source.read(name))
                    except ET.ParseError:
                        continue
                    owner = _ooxml_owner(name)
                    dropped = []
                    for rel in list(rels.findall(f"{{{REL_NS}}}Relationship")):
                        if rel.get("TargetMode") == "External":
                            continue
                        resolved = _ooxml_resolve(owner, rel.get("Target") or "")
                        if resolved.lower() in lowered:
                            dropped.append(rel.get("Id") or "")
                            rels.remove(rel)
                    if dropped:
                        removed_ids[owner] = dropped
                        rels_rewrites[name] = rels

            workbook_bytes = None
            if family == "excel" and main in names:
                sheet_ids = None
                for owner, ids in removed_ids.items():
                    if owner.lower() == main.lower():
                        sheet_ids = ids
                        break
                if sheet_ids:
                    workbook = ET.fromstring(source.read(main))
                    _ooxml_remove_sheets(workbook, sheet_ids)
                    workbook_bytes = _ooxml_xml(workbook)

            out = allocate_outputs(src, target, 1)[0]
            types_bytes = _ooxml_xml(types)
            with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as target_zip:
                for info in source.infolist():
                    name = info.filename
                    if name in removed or name.endswith("/"):
                        continue
                    if name == "[Content_Types].xml":
                        target_zip.writestr(name, types_bytes)
                    elif name == main and workbook_bytes is not None:
                        target_zip.writestr(name, workbook_bytes)
                    elif name in rels_rewrites:
                        target_zip.writestr(name, _ooxml_xml(rels_rewrites[name]))
                    else:
                        target_zip.writestr(name, source.read(info))
            return [out]
    except zipfile.BadZipFile:
        raise ConversionError("failed", detail="not an Office Open XML package")


def _palette_hex(rgb):
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def _palette_oneline(text):
    return " ".join(str(text).splitlines()) if text else ""


def _palette_parse_rgb(line):
    parts = line.split(None, 3)
    if len(parts) < 3:
        return None
    try:
        rgb = tuple(int(part) for part in parts[:3])
    except ValueError:
        return None
    if any(value < 0 or value > 255 for value in rgb):
        return None
    name = parts[3].strip() if len(parts) == 4 else ""
    return rgb[0], rgb[1], rgb[2], (name or None)


def _palette_lines(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ConversionError("failed", detail="not a text palette")
    return [line.rstrip("\r").strip() for line in text.split("\n")]


def _palette_read(src, ext):
    data = src.read_bytes()
    if len(data) > 1024 * 1024:
        raise ConversionError("failed", detail="palette file is too large")
    if ext == "gpl":
        lines = _palette_lines(data)
        if not lines or not lines[0].startswith("GIMP Palette"):
            raise ConversionError("failed", detail="not a GIMP palette")
        name = None
        colors = []
        for line in lines[1:]:
            if not line or line.startswith("#") or line.startswith("Columns:"):
                continue
            if line.startswith("Name:"):
                name = line[5:].strip() or None
                continue
            color = _palette_parse_rgb(line)
            if color is None:
                raise ConversionError("failed", detail="damaged GIMP palette")
            colors.append(color)
            if len(colors) >= 65536:
                break
        if not colors:
            raise ConversionError("failed", detail="GIMP palette without colours")
        return name, colors
    if ext == "act":
        if len(data) not in (768, 772):
            raise ConversionError("failed", detail="not a 768- or 772-byte color table")
        count = 256
        if len(data) == 772:
            used = int.from_bytes(data[768:770], "big")
            if 0 < used <= 256:
                count = used
        colors = [(data[i * 3], data[i * 3 + 1], data[i * 3 + 2], None) for i in range(count)]
        return None, colors
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"PAL ":
        position = 12
        while position + 8 <= len(data):
            chunk = data[position:position + 4]
            size = int.from_bytes(data[position + 4:position + 8], "little")
            body = position + 8
            if size > len(data) - body:
                break
            if chunk == b"data" and size >= 4:
                count = int.from_bytes(data[body + 2:body + 4], "little")
                if count == 0 or 4 + count * 4 > size:
                    break
                colors = []
                for i in range(count):
                    entry = body + 4 + i * 4
                    colors.append((data[entry], data[entry + 1], data[entry + 2], None))
                return None, colors
            position = body + size + (size & 1)
        raise ConversionError("failed", detail="RIFF palette without colours")
    if data.startswith(b"JASC-PAL") or data.startswith(b"\xef\xbb\xbfJASC-PAL"):
        lines = _palette_lines(data)
        if len(lines) < 3:
            raise ConversionError("failed", detail="damaged JASC palette")
        try:
            count = int(lines[2])
        except ValueError:
            raise ConversionError("failed", detail="damaged JASC palette")
        if count <= 0 or count > 65536 or len(lines) < 3 + count:
            raise ConversionError("failed", detail="damaged JASC palette")
        colors = []
        for line in lines[3:3 + count]:
            color = _palette_parse_rgb(line)
            if color is None:
                raise ConversionError("failed", detail="damaged JASC palette")
            colors.append(color)
        return None, colors
    if len(data) == 768:
        six_bit = all(value <= 63 for value in data)
        scale = (lambda value: (value * 255 + 31) // 63) if six_bit else (lambda value: value)
        colors = [
            (scale(data[i * 3]), scale(data[i * 3 + 1]), scale(data[i * 3 + 2]), None)
            for i in range(256)
        ]
        return None, colors
    raise ConversionError("failed", detail="not a RIFF, JASC or 768-byte palette")


def convert_palette(src, target, kind):
    ext = src.suffix.lower().lstrip(".")
    name, colors = _palette_read(src, ext)
    fallback = src.stem
    out = allocate_outputs(src, target, 1)[0]
    if target == "act":
        buf = bytearray(772)
        count = min(len(colors), 256)
        for i in range(count):
            buf[i * 3:i * 3 + 3] = bytes(colors[i][:3])
        buf[768:770] = count.to_bytes(2, "big")
        buf[770:772] = (0xFFFF).to_bytes(2, "big")
        out.write_bytes(bytes(buf))
    elif target == "gpl":
        lines = ["GIMP Palette", f"Name: {_palette_oneline(name or fallback)}", "Columns: 16", "#"]
        for r, g, b, color_name in colors:
            label = _palette_oneline(color_name) if color_name else _palette_hex((r, g, b))
            lines.append(f"{r:3d} {g:3d} {b:3d}\t{label}")
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    elif target == "json":
        payload = {"name": name or fallback, "colors": []}
        for r, g, b, color_name in colors:
            item = {"hex": _palette_hex((r, g, b)), "r": r, "g": g, "b": b}
            if color_name:
                item["name"] = color_name
            payload["colors"].append(item)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif target == "svg":
        count = len(colors)
        columns = max(1, min(count, 16))
        rows = max(1, (count + columns - 1) // columns)
        size = 32
        lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{columns * size}" height="{rows * size}" '
            f'viewBox="0 0 {columns * size} {rows * size}" shape-rendering="crispEdges">',
            f"<title>{html.escape(name or fallback)}</title>",
        ]
        for i, (r, g, b, _color_name) in enumerate(colors):
            lines.append(
                f'<rect x="{(i % columns) * size}" y="{(i // columns) * size}" '
                f'width="{size}" height="{size}" fill="{_palette_hex((r, g, b))}"/>'
            )
        lines.append("</svg>")
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    else:
        out.write_text("".join(_palette_hex(color[:3]) + "\n" for color in colors), encoding="utf-8")
    return [out]


def _safe_member(base, name):
    name = name.replace("\\", "/")
    if name.startswith("/"):
        return None
    parts = []
    for segment in name.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(segment)
    if not parts:
        return None
    target = base.joinpath(*parts)
    try:
        target.resolve().relative_to(base.resolve())
    except ValueError:
        return None
    return target


def _safe_link_target(base, link_path, link_name):
    if not link_name or link_name.startswith("/"):
        return False
    try:
        link_path.parent.mkdir(parents=True, exist_ok=True)
        candidate = (link_path.parent / link_name).resolve()
        candidate.relative_to(base.resolve())
    except (OSError, ValueError):
        return False
    return True


def _extract_zip(src, folder):
    with zipfile.ZipFile(src) as archive:
        for info in archive.infolist():
            target = _safe_member(folder, info.filename)
            if target is None:
                continue
            mode = (info.external_attr >> 16) & 0xFFFF
            if info.is_dir() or stat.S_ISDIR(mode):
                target.mkdir(parents=True, exist_ok=True)
                if mode & 0o777:
                    os.chmod(target, (mode & 0o777) | 0o700)
                continue
            if stat.S_ISLNK(mode):
                link_name = archive.read(info).decode("utf-8", "surrogateescape")
                if not _safe_link_target(folder, target, link_name):
                    continue
                if target.exists() or target.is_symlink():
                    continue
                os.symlink(link_name, target)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as reader, open(target, "wb") as writer:
                shutil.copyfileobj(reader, writer)
            if mode & 0o777:
                os.chmod(target, mode & 0o777)


def _extract_tar(src, folder):
    hardlinks = []
    with tarfile.open(src, "r:*") as archive:
        for member in archive:
            target = _safe_member(folder, member.name)
            if target is None:
                continue
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                if member.mode & 0o777:
                    os.chmod(target, (member.mode & 0o777) | 0o700)
                continue
            if member.issym():
                if not _safe_link_target(folder, target, member.linkname):
                    continue
                if target.exists() or target.is_symlink():
                    continue
                os.symlink(member.linkname, target)
                continue
            if member.islnk():
                hardlinks.append((target, member.linkname))
                continue
            if not member.isfile():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            reader = archive.extractfile(member)
            if reader is None:
                continue
            with reader, open(target, "wb") as writer:
                shutil.copyfileobj(reader, writer)
            if member.mode & 0o777:
                os.chmod(target, member.mode & 0o777)
    for target, link_name in hardlinks:
        link_target = _safe_member(folder, link_name)
        if link_target is None or not link_target.is_file():
            continue
        if target.exists() or target.is_symlink():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(link_target, target)


def _zip_add(archive, path, arcname):
    mode = path.lstat().st_mode
    if stat.S_ISLNK(mode):
        entry = zipfile.ZipInfo(arcname)
        entry.create_system = 3
        entry.external_attr = (mode & 0xFFFF) << 16
        archive.writestr(entry, os.readlink(path))
        return
    if stat.S_ISDIR(mode):
        entry = zipfile.ZipInfo(arcname.rstrip("/") + "/")
        entry.create_system = 3
        entry.external_attr = (mode & 0xFFFF) << 16
        archive.writestr(entry, b"")
        for child in sorted(path.iterdir(), key=lambda item: item.name):
            _zip_add(archive, child, f"{arcname.rstrip('/')}/{child.name}")
        return
    if stat.S_ISREG(mode):
        archive.write(path, arcname)


def _pack_archive(content, target, output):
    entries = sorted(content.iterdir(), key=lambda item: item.name)
    if target == "zip":
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for entry in entries:
                _zip_add(archive, entry, entry.name)
        return
    modes = {"tar": "w", "tgz": "w:gz", "tbz2": "w:bz2", "txz": "w:xz"}
    with tarfile.open(output, modes[target]) as archive:
        for entry in entries:
            archive.add(entry, arcname=entry.name, recursive=True)


def convert_archive(src, target, kind):
    ext = source_ext(src)
    if kind == "compressed":
        if ext == "gz":
            opener = gzip.open
        elif ext == "bz2":
            opener = bz2.open
        elif ext in ("xz", "lzma"):
            opener = lzma.open
        else:
            raise ConversionError("missing_tool", tool="7-Zip")
        with tempfile.TemporaryDirectory(prefix="filee-comp-") as temp:
            raw = Path(temp) / "data"
            try:
                with opener(src, "rb") as reader, open(raw, "wb") as writer:
                    shutil.copyfileobj(reader, writer)
            except (OSError, EOFError, lzma.LZMAError) as error:
                raise ConversionError("failed", detail=str(error))
            out = allocate_outputs(src, target, 1)[0]
            fd, temp_name = tempfile.mkstemp(dir=out.parent, prefix=f".{out.name}.", suffix=".part")
            os.close(fd)
            temporary = Path(temp_name)
            try:
                if target == "gz":
                    writer = gzip.open(temporary, "wb")
                elif target == "bz2":
                    writer = bz2.open(temporary, "wb")
                else:
                    writer = lzma.open(temporary, "wb", format=lzma.FORMAT_XZ)
                with writer, open(raw, "rb") as reader:
                    shutil.copyfileobj(reader, writer)
                os.chmod(temporary, 0o644)
                _move_no_overwrite(temporary, out)
            except BaseException:
                try:
                    temporary.unlink()
                except OSError:
                    pass
                raise
        return [out]
    if ext not in ARCHIVE_ZIP_EXTS and ext not in ARCHIVE_TAR_EXTS:
        seven = shutil.which("7z") or shutil.which("7zz") or shutil.which("7za")
        if not seven:
            raise ConversionError("missing_tool", tool="7-Zip")
    with tempfile.TemporaryDirectory(prefix="filee-arch-") as temp:
        work = Path(temp)
        content = work / "content"
        content.mkdir()
        try:
            if ext in ARCHIVE_ZIP_EXTS:
                _extract_zip(src, content)
            elif ext in ARCHIVE_TAR_EXTS:
                _extract_tar(src, content)
            else:
                seven = shutil.which("7z") or shutil.which("7zz") or shutil.which("7za")
                run_checked([seven, "x", "-y", f"-o{content}", str(src)], "archive")
        except (zipfile.BadZipFile, tarfile.TarError, RuntimeError) as error:
            raise ConversionError("failed", detail=str(error))
        packed = work / "packed"
        _pack_archive(content, target, packed)
        out = allocate_outputs(src, target, 1)[0]
        shutil.move(str(packed), str(out))
        return [out]


def _md_inline(text):
    tokens = []

    def stash(value):
        tokens.append(value)
        return f"\x00{len(tokens) - 1}\x00"

    text = re.sub(r"`([^`]+)`", lambda m: stash("<code>" + html.escape(m.group(1)) + "</code>"), text)
    text = html.escape(text)
    text = re.sub(
        r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+&quot;([^&]*)&quot;)?\)",
        lambda m: f'<img src="{m.group(2)}" alt="{m.group(1)}">',
        text,
    )
    text = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)(?:\s+&quot;([^&]*)&quot;)?\)",
        lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>',
        text,
    )
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"(?<!_)_([^_]+)_(?!_)", r"<em>\1</em>", text)
    text = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", text)
    for index in range(len(tokens)):
        text = text.replace(f"\x00{index}\x00", tokens[index])
    return text


def _md_to_html(markdown):
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    para = []
    index = 0

    def flush():
        if para:
            out.append("<p>" + _md_inline(" ".join(line.strip() for line in para)) + "</p>")
            para.clear()

    while index < len(lines):
        line = lines[index]
        if line.startswith("```") or line.startswith("~~~"):
            flush()
            fence = line[:3]
            index += 1
            code = []
            while index < len(lines) and not lines[index].startswith(fence):
                code.append(lines[index])
                index += 1
            index += 1
            out.append("<pre><code>" + html.escape("\n".join(code)) + "</code></pre>")
            continue
        if not line.strip():
            flush()
            index += 1
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            flush()
            level = len(heading.group(1))
            out.append(f"<h{level}>{_md_inline(heading.group(2).strip())}</h{level}>")
            index += 1
            continue
        if re.match(r"^\s*([-*_])(?:\s*\1){2,}\s*$", line):
            flush()
            out.append("<hr>")
            index += 1
            continue
        if line.lstrip().startswith(">"):
            flush()
            quote = []
            while index < len(lines) and lines[index].lstrip().startswith(">"):
                quote.append(re.sub(r"^\s*>\s?", "", lines[index]))
                index += 1
            out.append("<blockquote><p>" + _md_inline(" ".join(q.strip() for q in quote if q.strip())) + "</p></blockquote>")
            continue
        item = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", line)
        if item:
            flush()
            ordered = bool(re.match(r"\d", item.group(2)))
            items = []
            while index < len(lines):
                match = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", lines[index])
                if not match or bool(re.match(r"\d", match.group(2))) != ordered:
                    break
                items.append(match.group(3))
                index += 1
                while (index < len(lines) and lines[index].startswith(("  ", "\t"))
                       and lines[index].strip() and not re.match(r"^\s*([-*+]|\d+[.)])\s+", lines[index])):
                    items[-1] += " " + lines[index].strip()
                    index += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{_md_inline(value)}</li>" for value in items) + f"</{tag}>")
            continue
        para.append(line)
        index += 1
    flush()
    return "\n".join(out) + "\n"


def _md_to_text(markdown):
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    in_code = False
    for line in lines:
        if line.startswith("```") or line.startswith("~~~"):
            in_code = not in_code
            continue
        if in_code:
            out.append(line)
            continue
        if re.match(r"^\s*([-*_])(?:\s*\1){2,}\s*$", line):
            continue
        line = re.sub(r"^\s*#{1,6}\s+", "", line)
        line = re.sub(r"^\s*>\s?", "", line)
        line = re.sub(r"^(\s*)[-*+]\s+", r"\1- ", line)
        line = re.sub(r"`([^`]+)`", r"\1", line)
        line = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)
        line = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
        line = re.sub(r"__([^_]+)__", r"\1", line)
        line = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", line)
        line = re.sub(r"(?<!_)_([^_]+)_(?!_)", r"\1", line)
        line = re.sub(r"~~([^~]+)~~", r"\1", line)
        line = re.sub(r"<[^>]+>", "", line)
        out.append(line)
    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    return text


def convert_markdown(src, target, kind):
    try:
        markdown = src.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        markdown = src.read_bytes().decode("utf-8", errors="replace")
    content = _md_to_html(markdown) if target == "html" else _md_to_text(markdown)
    out = allocate_outputs(src, target, 1)[0]
    out.write_text(content, encoding="utf-8")
    return [out]


def _sub_time(value):
    value = value.strip().replace(",", ".")
    if value.endswith("ms"):
        return float(value[:-2]) / 1000.0
    if value.endswith("s"):
        return float(value[:-1])
    parts = value.split(":")
    if len(parts) == 4:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2]) + int(float(parts[3])) / 25.0
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    return float(value)


def _sub_blocks(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.split(r"\n\s*\n", text)


def _parse_timed_text(text, vtt=False):
    cues = []
    for block in _sub_blocks(text):
        lines = [line for line in block.split("\n") if line.strip() != ""]
        if not lines:
            continue
        if lines[0].strip().startswith("WEBVTT"):
            lines = lines[1:]
            if not lines:
                continue
        if lines[0].strip().startswith("NOTE"):
            continue
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), -1)
        if timing_index < 0:
            continue
        match = re.match(r"^\s*([^\s]+)\s*-->\s*([^\s]+)", lines[timing_index])
        if not match:
            continue
        cues.append({
            "start": _sub_time(match.group(1)),
            "end": _sub_time(match.group(2)),
            "text": "\n".join(lines[timing_index + 1:]).strip(),
        })
    return cues


def _parse_ass(text):
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    fields = []
    events = False
    cues = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("["):
            events = stripped.lower() == "[events]"
            continue
        if not events:
            continue
        if stripped.lower().startswith("format:"):
            fields = [part.strip().lower() for part in stripped[7:].split(",")]
            continue
        if not stripped.lower().startswith("dialogue:"):
            continue
        body = stripped[9:].strip()
        if fields:
            values = body.split(",", len(fields) - 1)
            data = dict(zip(fields, values))
        else:
            values = body.split(",", 9)
            data = dict(zip(
                ["layer", "start", "end", "style", "name", "marginl", "marginr", "marginv", "effect", "text"],
                values,
            ))
        if "start" not in data or "end" not in data:
            continue
        content = data.get("text", "")
        content = re.sub(r"\{[^}]*\}", "", content)
        content = content.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
        cues.append({"start": _sub_time(data["start"]), "end": _sub_time(data["end"]), "text": content.strip()})
    return cues


def _parse_lrc(text):
    offset = 0.0
    entries = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = line.strip()
        offset_match = re.match(r"^\[offset:\s*([+-]?\d+)\s*\]$", line, re.I)
        if offset_match:
            offset = int(offset_match.group(1)) / 1000.0
            continue
        stamps = list(re.finditer(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]", line))
        if not stamps:
            continue
        content = line[stamps[-1].end():].strip()
        for stamp in stamps:
            seconds = int(stamp.group(1)) * 60 + int(stamp.group(2))
            if stamp.group(3):
                seconds += int(stamp.group(3).ljust(3, "0")[:3]) / 1000.0
            entries.append((seconds + offset, content))
    entries.sort(key=lambda item: item[0])
    cues = []
    for i, (start, content) in enumerate(entries):
        if not content:
            continue
        end = entries[i + 1][0] if i + 1 < len(entries) and entries[i + 1][0] > start else start + 5.0
        cues.append({"start": start, "end": end, "text": content})
    return cues


def _parse_smi(text):
    matches = list(re.finditer(r"<SYNC\s+Start\s*=\s*\"?(\d+)\"?\s*>(.*?)(?=<SYNC|\Z)", text, re.I | re.S))
    cues = []
    for i, match in enumerate(matches):
        content = match.group(2)
        content = re.sub(r"<br\s*/?>", "\n", content, flags=re.I)
        content = re.sub(r"<[^>]+>", "", content)
        content = html.unescape(content).replace("\xa0", " ").strip()
        if not content:
            continue
        start = int(match.group(1)) / 1000.0
        end = int(matches[i + 1].group(1)) / 1000.0 if i + 1 < len(matches) else start + 5.0
        cues.append({"start": start, "end": end, "text": content})
    return cues


def _parse_ttml(text):
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise ConversionError("failed", detail="damaged TTML")

    def collect(node):
        parts = []
        if node.text:
            parts.append(node.text)
        for child in node:
            tag = child.tag.rsplit("}", 1)[-1].lower()
            if tag == "br":
                parts.append("\n")
            else:
                parts.append(collect(child))
            if child.tail:
                parts.append(child.tail)
        return "".join(parts)

    cues = []
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1].lower()
        if tag != "p":
            continue
        begin = node.get("begin")
        end = node.get("end")
        if begin is None:
            continue
        start = _sub_time(begin)
        finish = _sub_time(end) if end is not None else start + 5.0
        content = re.sub(r"[ \t]+", " ", collect(node)).strip()
        if content:
            cues.append({"start": start, "end": finish, "text": content})
    return cues


def _parse_microdvd(text):
    cues = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        match = re.match(r"^\{(\d+)\}\{(\d+)\}(.*)$", line.strip())
        if not match:
            continue
        content = match.group(3).replace("|", "\n").strip()
        if content:
            cues.append({
                "start": int(match.group(1)) / 25.0,
                "end": int(match.group(2)) / 25.0,
                "text": content,
            })
    return cues


def _parse_krc(text):
    offset = 0.0
    cues = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        offset_match = re.match(r"^\[offset:\s*([+-]?\d+)\s*\]$", line.strip(), re.I)
        if offset_match:
            offset = int(offset_match.group(1)) / 1000.0
            continue
        match = re.match(r"^\[(\d+),(\d+)\](.*)$", line.strip())
        if not match:
            continue
        content = re.sub(r"<\d+,\d+,\d+>", "", match.group(3))
        content = content.replace("\\N", "\n").strip()
        if content:
            start = (int(match.group(1)) + offset * 1000) / 1000.0
            end = (int(match.group(1)) + int(match.group(2)) + offset * 1000) / 1000.0
            cues.append({"start": start, "end": end, "text": content})
    return cues


def _srt_time(seconds, dot=False):
    milliseconds = max(0, round(seconds * 1000))
    hours, milliseconds = divmod(milliseconds, 3600000)
    minutes, milliseconds = divmod(milliseconds, 60000)
    secs, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{'.' if dot else ','}{milliseconds:03d}"


def _ass_time(seconds):
    centiseconds = max(0, round(seconds * 100))
    hours, centiseconds = divmod(centiseconds, 360000)
    minutes, centiseconds = divmod(centiseconds, 6000)
    secs, centiseconds = divmod(centiseconds, 100)
    return f"{hours:d}:{minutes:02d}:{secs:02d}.{centiseconds:02d}"


def _write_subtitles(cues, target):
    if target == "srt":
        return "".join(
            f"{i + 1}\n{_srt_time(cue['start'])} --> {_srt_time(cue['end'])}\n{cue['text']}\n\n"
            for i, cue in enumerate(cues)
        )
    if target == "vtt":
        body = "".join(
            f"{_srt_time(cue['start'], True)} --> {_srt_time(cue['end'], True)}\n{cue['text']}\n\n"
            for cue in cues
        )
        return "WEBVTT\n\n" + body
    if target in ("ass", "ssa"):
        header = (
            "[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
            "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
            "Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            "Style: Default,Arial,20,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,10,10,10,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        )
        lines = []
        for cue in cues:
            text = cue["text"].replace("\n", "\\N")
            lines.append(
                f"Dialogue: 0,{_ass_time(cue['start'])},{_ass_time(cue['end'])},Default,,0,0,0,,{text}"
            )
        return header + "\n".join(lines) + "\n"
    if target == "lrc":
        lines = []
        for cue in cues:
            minutes = int(cue["start"] // 60)
            seconds = cue["start"] - minutes * 60
            text = cue["text"].replace("\n", " ")
            lines.append(f"[{minutes:02d}:{seconds:05.2f}]{text}")
        return "\n".join(lines) + "\n"
    if target == "smi":
        lines = [
            "<SAMI>", "<HEAD>", "<TITLE>Subtitles</TITLE>", "</HEAD>", "<BODY>",
        ]
        for cue in cues:
            text = html.escape(cue["text"]).replace("\n", "<br>")
            lines.append(f'<SYNC Start="{int(round(cue["start"] * 1000))}"><P Class=ENCC>{text}</P>')
        if cues:
            lines.append(f'<SYNC Start="{int(round(cues[-1]["end"] * 1000))}"><P Class=ENCC>&nbsp;</P>')
        lines += ["</BODY>", "</SAMI>"]
        return "\n".join(lines) + "\n"
    if target == "ttml":
        lines = [
            '<?xml version="1.0" encoding="utf-8"?>',
            '<tt xmlns="http://www.w3.org/ns/ttml"><body><div>',
        ]
        for cue in cues:
            text = html.escape(cue["text"]).replace("\n", "<br/>")
            lines.append(
                f'<p begin="{_srt_time(cue["start"], True)}" end="{_srt_time(cue["end"], True)}">{text}</p>'
            )
        lines += ["</div></body></tt>"]
        return "\n".join(lines) + "\n"
    if target == "sub":
        lines = []
        for cue in cues:
            start = int(round(cue["start"] * 25))
            end = int(round(cue["end"] * 25))
            lines.append(f"{{{start}}}{{{end}}}{cue['text'].replace(chr(10), '|')}")
        return "\n".join(lines) + "\n"
    return "".join(cue["text"].rstrip() + "\n" for cue in cues if cue["text"].strip())


def convert_subtitles(src, target, kind):
    ext = source_ext(src)
    try:
        text = src.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        text = src.read_bytes().decode("utf-8", errors="replace")
    if ext in ("srt", "vtt"):
        cues = _parse_timed_text(text, vtt=ext == "vtt")
    elif ext in ("ass", "ssa"):
        cues = _parse_ass(text)
    elif ext == "lrc":
        cues = _parse_lrc(text)
    elif ext in ("smi", "sami"):
        cues = _parse_smi(text)
    elif ext in ("ttml", "dfxp"):
        cues = _parse_ttml(text)
    elif ext == "sub":
        cues = _parse_microdvd(text)
    elif ext == "krc":
        cues = _parse_krc(text)
    else:
        raise ConversionError("unsupported")
    content = _write_subtitles(cues, target)
    out = allocate_outputs(src, target, 1)[0]
    out.write_text(content, encoding="utf-8")
    return [out]


def _html_to_text(markup):
    markup = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", "", markup)
    markup = re.sub(r"(?i)<br\s*/?>", "\n", markup)
    markup = re.sub(r"(?i)</(p|div|h[1-6]|li|tr|blockquote|pre|section|article)>", "\n", markup)
    markup = re.sub(r"<[^>]+>", "", markup)
    text = html.unescape(markup)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line).strip()


def _html_body(markup):
    match = re.search(r"(?is)<body\b[^>]*>(.*?)</body>", markup)
    return match.group(1) if match else markup


def _html_title(markup, fallback):
    match = re.search(r"(?is)<title\b[^>]*>(.*?)</title>", markup)
    if match:
        title = html.unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip()
        if title:
            return title
    match = re.search(r"(?is)<h1\b[^>]*>(.*?)</h1>", markup)
    if match:
        title = html.unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip()
        if title:
            return title
    return fallback


def _text_to_html(text):
    paragraphs = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n"))
    parts = []
    for paragraph in paragraphs:
        stripped = paragraph.strip()
        if stripped:
            parts.append("<p>" + html.escape(stripped).replace("\n", "<br/>") + "</p>")
    return "\n".join(parts)


def _ebook_read_epub(src):
    with zipfile.ZipFile(src) as archive:
        container = ET.fromstring(archive.read("META-INF/container.xml"))
        opf_path = None
        for node in container.iter():
            if node.tag.rsplit("}", 1)[-1] == "rootfile":
                opf_path = node.get("full-path")
                break
        if not opf_path:
            raise ConversionError("failed", detail="EPUB without package document")
        opf = ET.fromstring(archive.read(opf_path))
        base = posixpath.dirname(opf_path)
        manifest = {}
        title = ""
        for node in opf.iter():
            local = node.tag.rsplit("}", 1)[-1]
            if local == "item" and node.get("id"):
                manifest[node.get("id")] = (node.get("href") or "", node.get("media-type") or "")
            elif local == "title" and node.text and not title:
                title = node.text.strip()
        bodies = []
        spine_ids = [node.get("idref") for node in opf.iter()
                     if node.tag.rsplit("}", 1)[-1] == "itemref" and node.get("idref")]
        for item_id in spine_ids:
            item = manifest.get(item_id)
            if not item or "html" not in item[1].lower():
                continue
            path = posixpath.normpath(posixpath.join(base, urllib.parse.unquote(item[0])))
            try:
                markup = archive.read(path).decode("utf-8-sig")
            except (KeyError, UnicodeDecodeError):
                continue
            bodies.append(_html_body(markup))
        if not bodies:
            for href, media in manifest.values():
                if "html" not in media.lower():
                    continue
                path = posixpath.normpath(posixpath.join(base, urllib.parse.unquote(href)))
                try:
                    bodies.append(_html_body(archive.read(path).decode("utf-8-sig")))
                except (KeyError, UnicodeDecodeError):
                    pass
    body = "\n<hr/>\n".join(bodies)
    return title or src.stem, body, _html_to_text(body)


def _ebook_read_fb2(src):
    try:
        root = ET.fromstring(src.read_bytes())
    except ET.ParseError:
        raise ConversionError("failed", detail="damaged FB2")
    title = ""
    paragraphs = []
    for node in root.iter():
        local = node.tag.rsplit("}", 1)[-1]
        if local == "book-title" and node.text and not title:
            title = node.text.strip()
        elif local in ("p", "v", "subtitle") and node.text is not None:
            value = "".join(node.itertext()).strip()
            if value:
                paragraphs.append(value)
    text = "\n".join(paragraphs)
    body = "".join(f"<p>{html.escape(line)}</p>\n" for line in paragraphs)
    return title or src.stem, body, text


def _ebook_write_epub(out, title, body_html):
    escaped_title = html.escape(title)
    chapter = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">\n'
        f'<head><meta charset="utf-8"/><title>{escaped_title}</title></head>\n'
        f'<body>{body_html}</body>\n</html>\n'
    )
    container = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        '  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>\n'
        '</container>\n'
    )
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">\n'
        '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        '    <dc:identifier id="bookid">urn:uuid:filee</dc:identifier>\n'
        f'    <dc:title>{escaped_title}</dc:title>\n'
        '    <dc:language>en</dc:language>\n'
        '  </metadata>\n'
        '  <manifest><item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/></manifest>\n'
        '  <spine><itemref idref="chapter"/></spine>\n'
        '</package>\n'
    )
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo("mimetype")
        info.compress_type = zipfile.ZIP_STORED
        archive.writestr(info, "application/epub+zip")
        archive.writestr("META-INF/container.xml", container)
        archive.writestr("OEBPS/content.opf", opf)
        archive.writestr("OEBPS/chapter.xhtml", chapter)


def convert_ebook(src, target, kind):
    ext = source_ext(src)
    if ext == "epub" or ext == "kepub":
        title, body, text = _ebook_read_epub(src)
    elif ext == "fb2":
        title, body, text = _ebook_read_fb2(src)
    elif ext in ("html", "htm", "xhtml"):
        markup = src.read_bytes().decode("utf-8-sig", errors="replace")
        title = _html_title(markup, src.stem)
        body = _html_body(markup)
        text = _html_to_text(markup)
    elif ext in ("txt", "log", "md", "markdown"):
        raw = src.read_bytes().decode("utf-8-sig", errors="replace")
        title = src.stem
        if ext in ("md", "markdown"):
            body = _md_to_html(raw)
            text = _md_to_text(raw)
        else:
            body = _text_to_html(raw)
            text = raw
    else:
        raise ConversionError("missing_tool", tool="Calibre")
    out = allocate_outputs(src, target, 1)[0]
    if target == "epub":
        _ebook_write_epub(out, title, body)
    elif target == "html":
        out.write_text(
            '<!DOCTYPE html>\n<html><head><meta charset="utf-8"/>'
            f'<title>{html.escape(title)}</title></head><body>{body}</body></html>\n',
            encoding="utf-8",
        )
    elif target == "fb2":
        paragraphs = [line for line in text.splitlines() if line.strip()]
        body_fb2 = "".join(f"<p>{html.escape(line)}</p>\n" for line in paragraphs)
        out.write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">\n'
            f'<description><title-info><book-title>{html.escape(title)}</book-title></title-info></description>\n'
            f'<body><section>{body_fb2}</section></body>\n</FictionBook>\n',
            encoding="utf-8",
        )
    else:
        out.write_text(text.rstrip() + "\n", encoding="utf-8")
    return [out]


def _email_body(message, want_html):
    plain = []
    rich = []
    for part in message.walk():
        if part.is_multipart():
            continue
        disposition = (part.get("Content-Disposition") or "").lower()
        if "attachment" in disposition:
            continue
        content_type = part.get_content_type()
        if content_type not in ("text/plain", "text/html"):
            continue
        payload = part.get_payload(decode=True)
        if payload is None:
            continue
        charset = part.get_content_charset() or "utf-8"
        try:
            value = payload.decode(charset, errors="replace")
        except LookupError:
            value = payload.decode("utf-8", errors="replace")
        if content_type == "text/html":
            rich.append(value)
        else:
            plain.append(value)
    if want_html:
        if rich:
            return "\n".join(rich)
        return _text_to_html("\n\n".join(plain))
    if plain:
        return "\n\n".join(plain)
    if rich:
        return _html_to_text("\n".join(rich))
    return ""


def convert_email(src, target, kind):
    ext = source_ext(src)
    if ext in ("msg", "pst"):
        raise ConversionError("unsupported")
    message = email.message_from_bytes(src.read_bytes(), policy=email.policy.default)
    subject = re.sub(r"\s+", " ", str(message.get("Subject", "") or "")).strip()
    sender = str(message.get("From", "") or "").strip()
    recipient = str(message.get("To", "") or "").strip()
    date = str(message.get("Date", "") or "").strip()
    out = allocate_outputs(src, target, 1)[0]
    if target == "zip":
        written = 0
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            for index, part in enumerate(message.walk()):
                if part.is_multipart():
                    continue
                filename = part.get_filename()
                disposition = (part.get("Content-Disposition") or "").lower()
                if not filename and "attachment" not in disposition:
                    continue
                payload = part.get_payload(decode=True) or b""
                archive.writestr(filename or f"attachment-{index}", payload)
                written += 1
        if written == 0:
            out.unlink(missing_ok=True)
            raise ConversionError("no_output")
    elif target == "html":
        body = _email_body(message, True)
        header = "".join(
            f"<p><b>{label}:</b> {html.escape(value)}</p>\n"
            for label, value in (("Subject", subject), ("From", sender), ("To", recipient), ("Date", date))
            if value
        )
        out.write_text(
            '<!DOCTYPE html>\n<html><head><meta charset="utf-8"/>'
            f'<title>{html.escape(subject)}</title></head><body><header>{header}</header><hr/>'
            f"{body}</body></html>\n",
            encoding="utf-8",
        )
    else:
        body = _email_body(message, False)
        lines = [f"{label}: {value}" for label, value in (
            ("Subject", subject), ("From", sender), ("To", recipient), ("Date", date)
        ) if value]
        out.write_text("\n".join(lines) + ("\n\n" if lines else "") + body.rstrip() + "\n", encoding="utf-8")
    return [out]


def _geo_number(value):
    text = repr(float(value))
    if text.endswith(".0"):
        text = text[:-2]
    return text


def _geo_pair(value):
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return None
    try:
        lon = float(value[0])
        lat = float(value[1])
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lon) and math.isfinite(lat)):
        return None
    return [lon, lat]


def _geo_pairs(values):
    pairs = []
    for value in values or []:
        pair = _geo_pair(value)
        if pair is not None:
            pairs.append(pair)
    return pairs


def _geo_positions(value):
    if isinstance(value, (list, tuple)):
        if len(value) >= 2 and all(isinstance(item, (int, float)) for item in value[:2]):
            yield float(value[0]), float(value[1])
        else:
            for item in value:
                yield from _geo_positions(item)


def _geo_geometry(value):
    if not isinstance(value, dict):
        return None
    kind = value.get("type")
    if kind == "Point":
        pair = _geo_pair(value.get("coordinates"))
        return {"type": "Point", "coordinates": pair} if pair else None
    if kind == "LineString":
        pairs = _geo_pairs(value.get("coordinates"))
        return {"type": "LineString", "coordinates": pairs} if len(pairs) >= 2 else None
    if kind == "Polygon":
        rings = []
        for ring in value.get("coordinates") or []:
            pairs = _geo_pairs(ring)
            if len(pairs) >= 3:
                rings.append(pairs)
        return {"type": "Polygon", "coordinates": rings} if rings else None
    if kind == "MultiPoint":
        pairs = _geo_pairs(value.get("coordinates"))
        return {"type": "MultiPoint", "coordinates": pairs} if pairs else None
    if kind == "MultiLineString":
        lines = []
        for line in value.get("coordinates") or []:
            pairs = _geo_pairs(line)
            if len(pairs) >= 2:
                lines.append(pairs)
        return {"type": "MultiLineString", "coordinates": lines} if lines else None
    if kind == "MultiPolygon":
        polygons = []
        for polygon in value.get("coordinates") or []:
            rings = []
            for ring in polygon or []:
                pairs = _geo_pairs(ring)
                if len(pairs) >= 3:
                    rings.append(pairs)
            if rings:
                polygons.append(rings)
        return {"type": "MultiPolygon", "coordinates": polygons} if polygons else None
    if kind == "GeometryCollection":
        geometries = []
        for item in value.get("geometries") or []:
            geometry = _geo_geometry(item)
            if geometry is not None:
                geometries.append(geometry)
        return {"type": "GeometryCollection", "geometries": geometries} if geometries else None
    return None


def _geo_geometry_points(geometry):
    kind = geometry["type"]
    if kind == "Point":
        yield geometry["coordinates"]
    elif kind == "MultiPoint":
        yield from geometry["coordinates"]
    elif kind == "LineString":
        yield from geometry["coordinates"]
    elif kind == "MultiLineString":
        for line in geometry["coordinates"]:
            yield from line
    elif kind == "Polygon":
        for ring in geometry["coordinates"]:
            yield from ring
    elif kind == "MultiPolygon":
        for polygon in geometry["coordinates"]:
            for ring in polygon:
                yield from ring
    elif kind == "GeometryCollection":
        for child in geometry["geometries"]:
            yield from _geo_geometry_points(child)


def _kml_local(tag):
    return tag.rsplit("}", 1)[-1]


def _kml_coords(text):
    points = []
    for token in (text or "").split():
        parts = token.split(",")
        if len(parts) >= 2:
            pair = _geo_pair([parts[0], parts[1]])
            if pair is not None:
                points.append(pair)
    return points


def _kml_coordinates(node):
    for child in node.iter():
        if _kml_local(child.tag) == "coordinates" and child.text:
            return _kml_coords(child.text)
    return []


def _kml_geometry(node):
    local = _kml_local(node.tag)
    if local == "Point":
        coords = _kml_coordinates(node)
        return {"type": "Point", "coordinates": coords[0]} if coords else None
    if local in ("LineString", "LinearRing"):
        coords = _kml_coordinates(node)
        return {"type": "LineString", "coordinates": coords} if len(coords) >= 2 else None
    if local == "Polygon":
        rings = []
        for boundary in node:
            if _kml_local(boundary.tag) not in ("outerBoundaryIs", "innerBoundaryIs"):
                continue
            coords = _kml_coordinates(boundary)
            if len(coords) >= 3:
                rings.append(coords)
        return {"type": "Polygon", "coordinates": rings} if rings else None
    if local == "MultiGeometry":
        geometries = []
        for child in node:
            geometry = _kml_geometry(child)
            if geometry is not None:
                geometries.append(geometry)
        return {"type": "GeometryCollection", "geometries": geometries} if geometries else None
    return None


def _kml_placemark_geometry(placemark):
    for child in placemark:
        if _kml_local(child.tag) in ("Point", "LineString", "LinearRing", "Polygon", "MultiGeometry"):
            return _kml_geometry(child)
    return None


def _geo_features_geojson(data):
    features = []
    if isinstance(data, dict):
        if data.get("type") == "FeatureCollection":
            raw = data.get("features") or []
        elif data.get("type") == "Feature":
            raw = [data]
        elif data.get("type") in ("Point", "LineString", "Polygon", "MultiPoint",
                                  "MultiLineString", "MultiPolygon", "GeometryCollection"):
            raw = [{"type": "Feature", "properties": {}, "geometry": data}]
        else:
            raw = []
    else:
        raw = []
    for feature in raw:
        if not isinstance(feature, dict):
            continue
        geometry = _geo_geometry(feature.get("geometry"))
        if geometry is None:
            continue
        properties = feature.get("properties")
        if not isinstance(properties, dict):
            properties = {}
        name = properties.get("name") or properties.get("title") or properties.get("NAME") or ""
        features.append({"name": str(name), "properties": properties, "geometry": geometry})
    return features


def _geo_features_kml(src):
    root = ET.fromstring(src.read_bytes())
    features = []
    for node in root.iter():
        if _kml_local(node.tag) != "Placemark":
            continue
        name = ""
        for child in node:
            if _kml_local(child.tag) == "name" and child.text:
                name = child.text.strip()
                break
        geometry = _kml_placemark_geometry(node)
        if geometry is not None:
            features.append({
                "name": name,
                "properties": {"name": name} if name else {},
                "geometry": geometry,
            })
            continue
        for child in node.iter():
            if _kml_local(child.tag) == "coordinates" and child.text:
                for point in _kml_coords(child.text):
                    features.append({
                        "name": name,
                        "properties": {"name": name} if name else {},
                        "geometry": {"type": "Point", "coordinates": point},
                    })
    if not features:
        for node in root.iter():
            if _kml_local(node.tag) == "coordinates" and node.text:
                for point in _kml_coords(node.text):
                    features.append({"name": "", "properties": {}, "geometry": {"type": "Point", "coordinates": point}})
    return features


def _gpx_name(node):
    for child in node:
        if _kml_local(child.tag) == "name" and child.text:
            return child.text.strip()
    return ""


def _gpx_coord(node):
    try:
        lat = float(node.get("lat"))
        lon = float(node.get("lon"))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lon) and math.isfinite(lat)):
        return None
    return [lon, lat]


def _geo_features_gpx(src):
    root = ET.fromstring(src.read_bytes())
    features = []
    for node in root.iter():
        local = _kml_local(node.tag)
        if local == "wpt":
            point = _gpx_coord(node)
            if point is not None:
                name = _gpx_name(node)
                features.append({
                    "name": name,
                    "properties": {"name": name} if name else {},
                    "geometry": {"type": "Point", "coordinates": point},
                })
        elif local == "trk":
            segments = []
            for child in node:
                if _kml_local(child.tag) != "trkseg":
                    continue
                points = []
                for point_node in child:
                    if _kml_local(point_node.tag) == "trkpt":
                        point = _gpx_coord(point_node)
                        if point is not None:
                            points.append(point)
                if len(points) >= 2:
                    segments.append(points)
            if not segments:
                continue
            geometry = (
                {"type": "LineString", "coordinates": segments[0]}
                if len(segments) == 1
                else {"type": "MultiLineString", "coordinates": segments}
            )
            name = _gpx_name(node)
            features.append({
                "name": name,
                "properties": {"name": name} if name else {},
                "geometry": geometry,
            })
        elif local == "rte":
            points = []
            for child in node:
                if _kml_local(child.tag) == "rtept":
                    point = _gpx_coord(child)
                    if point is not None:
                        points.append(point)
            if len(points) >= 2:
                name = _gpx_name(node)
                features.append({
                    "name": name,
                    "properties": {"name": name} if name else {},
                    "geometry": {"type": "LineString", "coordinates": points},
                })
    return features


def _geo_features_csv(src, ext):
    delimiter = "\t" if ext == "tsv" else ","
    rows = list(csv.reader(io.StringIO(src.read_bytes().decode("utf-8-sig")), delimiter=delimiter))
    if not rows:
        return []
    header = [column.strip().lower() for column in rows[0]]
    lon_index = next((i for i, column in enumerate(header) if column in ("lon", "lng", "longitude", "x")), -1)
    lat_index = next((i for i, column in enumerate(header) if column in ("lat", "latitude", "y")), -1)
    name_index = next((i for i, column in enumerate(header) if column in ("name", "title")), -1)
    if lon_index < 0 or lat_index < 0:
        raise ConversionError("failed", detail="CSV has no longitude/latitude columns")
    features = []
    for row in rows[1:]:
        try:
            lon = float(row[lon_index])
            lat = float(row[lat_index])
        except (ValueError, IndexError):
            continue
        if not (math.isfinite(lon) and math.isfinite(lat)):
            continue
        name = row[name_index].strip() if name_index >= 0 and name_index < len(row) else ""
        features.append({
            "name": name,
            "properties": {"name": name} if name else {},
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
        })
    return features


def _geo_read_features(src, ext):
    if ext == "geojson":
        return _geo_features_geojson(json.loads(src.read_bytes().decode("utf-8-sig")))
    if ext == "kml":
        return _geo_features_kml(src)
    if ext == "gpx":
        return _geo_features_gpx(src)
    if ext in ("csv", "tsv"):
        return _geo_features_csv(src, ext)
    raise ConversionError("unsupported")


def _geo_read_points(src, ext):
    points = []
    for feature in _geo_read_features(src, ext):
        for lon, lat in _geo_geometry_points(feature["geometry"]):
            points.append({"name": feature["name"], "lon": lon, "lat": lat})
    return points


def _geo_coords_text(points):
    return " ".join(f"{_geo_number(lon)},{_geo_number(lat)},0" for lon, lat in points)


def _kml_geometry_text(geometry):
    kind = geometry["type"]
    if kind == "Point":
        return f"<Point><coordinates>{_geo_coords_text([geometry['coordinates']])}</coordinates></Point>"
    if kind == "LineString":
        return f"<LineString><coordinates>{_geo_coords_text(geometry['coordinates'])}</coordinates></LineString>"
    if kind == "Polygon":
        rings = []
        for index, ring in enumerate(geometry["coordinates"]):
            tag = "outerBoundaryIs" if index == 0 else "innerBoundaryIs"
            rings.append(
                f"<{tag}><LinearRing><coordinates>{_geo_coords_text(ring)}</coordinates></LinearRing></{tag}>"
            )
        return f"<Polygon>{''.join(rings)}</Polygon>"
    if kind == "MultiPoint":
        return "<MultiGeometry>" + "".join(
            f"<Point><coordinates>{_geo_coords_text([point])}</coordinates></Point>"
            for point in geometry["coordinates"]
        ) + "</MultiGeometry>"
    if kind == "MultiLineString":
        return "<MultiGeometry>" + "".join(
            f"<LineString><coordinates>{_geo_coords_text(line)}</coordinates></LineString>"
            for line in geometry["coordinates"]
        ) + "</MultiGeometry>"
    if kind == "MultiPolygon":
        return "<MultiGeometry>" + "".join(
            _kml_geometry_text({"type": "Polygon", "coordinates": polygon})
            for polygon in geometry["coordinates"]
        ) + "</MultiGeometry>"
    if kind == "GeometryCollection":
        return "<MultiGeometry>" + "".join(
            _kml_geometry_text(child) for child in geometry["geometries"]
        ) + "</MultiGeometry>"
    raise ConversionError("bad_target")


def _xml_name(name):
    return f"<name>{html.escape(name)}</name>" if name else ""


def _gpx_parts(feature, name):
    geometry = feature["geometry"]
    kind = geometry["type"]
    text = _xml_name(name)
    if kind == "Point":
        lon, lat = geometry["coordinates"]
        return [f'<wpt lat="{_geo_number(lat)}" lon="{_geo_number(lon)}">{text}</wpt>']
    if kind == "MultiPoint":
        return [
            f'<wpt lat="{_geo_number(lat)}" lon="{_geo_number(lon)}">{text}</wpt>'
            for lon, lat in geometry["coordinates"]
        ]
    if kind in ("LineString", "MultiLineString", "Polygon", "MultiPolygon"):
        if kind == "LineString":
            lines = [geometry["coordinates"]]
        elif kind == "MultiLineString":
            lines = geometry["coordinates"]
        elif kind == "Polygon":
            lines = [geometry["coordinates"][0]]
        else:
            lines = [polygon[0] for polygon in geometry["coordinates"] if polygon]
        segments = []
        for line in lines:
            if len(line) < 2:
                continue
            points = "".join(
                f'<trkpt lat="{_geo_number(lat)}" lon="{_geo_number(lon)}"/>'
                for lon, lat in line
            )
            segments.append(f"<trkseg>{points}</trkseg>")
        if not segments:
            return []
        return [f"<trk>{text}{''.join(segments)}</trk>"]
    if kind == "GeometryCollection":
        parts = []
        for child in geometry["geometries"]:
            parts.extend(_gpx_parts({"geometry": child}, name))
        return parts
    raise ConversionError("bad_target")


def _geo_points_only(feature):
    geometry = feature["geometry"]
    kind = geometry["type"]
    if kind == "Point":
        return [geometry["coordinates"]]
    if kind == "MultiPoint":
        return geometry["coordinates"]
    if kind == "GeometryCollection":
        points = []
        for child in geometry["geometries"]:
            points.extend(_geo_points_only({"geometry": child}))
        return points
    raise ConversionError("bad_target")


def convert_geo(src, target, kind):
    ext = source_ext(src)
    try:
        features = _geo_read_features(src, ext)
    except (ET.ParseError, json.JSONDecodeError) as error:
        raise ConversionError("failed", detail=str(error))
    out = allocate_outputs(src, target, 1)[0]
    if target == "geojson":
        payload_features = []
        for feature in features:
            properties = dict(feature.get("properties") or {})
            if feature.get("name") and "name" not in properties:
                properties["name"] = feature["name"]
            payload_features.append({
                "type": "Feature",
                "properties": properties,
                "geometry": feature["geometry"],
            })
        payload = {"type": "FeatureCollection", "features": payload_features}
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif target == "kml":
        placemarks = []
        for feature in features:
            placemarks.append(
                f"<Placemark>{_xml_name(feature.get('name') or '')}"
                f"{_kml_geometry_text(feature['geometry'])}</Placemark>"
            )
        out.write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
            + "".join(placemarks) + "</Document></kml>\n",
            encoding="utf-8",
        )
    elif target == "gpx":
        waypoints = []
        for feature in features:
            waypoints.extend(_gpx_parts(feature, feature.get("name") or ""))
        out.write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">'
            + "".join(waypoints) + "</gpx>\n",
            encoding="utf-8",
        )
    else:
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter="\t" if target == "tsv" else ",", lineterminator="\n")
        writer.writerow(["name", "longitude", "latitude"])
        for feature in features:
            for lon, lat in _geo_points_only(feature):
                writer.writerow([feature.get("name") or "", _geo_number(lon), _geo_number(lat)])
        out.write_text(buffer.getvalue(), encoding="utf-8")
    return [out]


def _sfnt_to_woff(data):
    if len(data) < 12:
        raise ConversionError("failed", detail="not an SFNT font")
    flavor = data[:4]
    count = int.from_bytes(data[4:6], "big")
    if count == 0 or count > 4096:
        raise ConversionError("failed", detail="not an SFNT font")
    tables = []
    total_sfnt = 12 + 16 * count
    for index in range(count):
        pos = 12 + index * 16
        if pos + 16 > len(data):
            raise ConversionError("failed", detail="damaged SFNT font")
        tag = data[pos:pos + 4]
        checksum = int.from_bytes(data[pos + 4:pos + 8], "big")
        offset = int.from_bytes(data[pos + 8:pos + 12], "big")
        length = int.from_bytes(data[pos + 12:pos + 16], "big")
        if offset + length > len(data):
            raise ConversionError("failed", detail="damaged SFNT font")
        raw = data[offset:offset + length]
        compressed = zlib.compress(raw, 9)
        payload = compressed if len(compressed) < len(raw) else raw
        total_sfnt += (length + 3) & ~3
        tables.append((tag, checksum, length, payload))
    tables.sort(key=lambda item: item[0])
    directory_size = 44 + 20 * count
    offset = directory_size
    records = []
    chunks = []
    for tag, checksum, length, payload in tables:
        records.append(tag + offset.to_bytes(4, "big") + len(payload).to_bytes(4, "big")
                       + length.to_bytes(4, "big") + checksum.to_bytes(4, "big"))
        chunks.append(payload)
        padding = (-len(payload)) & 3
        if padding:
            chunks.append(b"\x00" * padding)
        offset += len(payload) + padding
    header = (
        b"wOFF" + flavor + (0).to_bytes(4, "big")
        + count.to_bytes(2, "big") + (0).to_bytes(2, "big")
        + total_sfnt.to_bytes(4, "big") + (1).to_bytes(2, "big") + (0).to_bytes(2, "big")
        + b"\x00" * 20
    )
    body = b"".join(records) + b"".join(chunks)
    return header[:8] + (len(header) + len(body)).to_bytes(4, "big") + header[12:] + body


def _woff_to_sfnt(data):
    if len(data) < 44 or data[:4] != b"wOFF":
        raise ConversionError("failed", detail="not a WOFF font")
    flavor = data[4:8]
    count = int.from_bytes(data[12:14], "big")
    if count == 0 or count > 4096:
        raise ConversionError("failed", detail="damaged WOFF font")
    tables = []
    for index in range(count):
        pos = 44 + index * 20
        if pos + 20 > len(data):
            raise ConversionError("failed", detail="damaged WOFF font")
        tag = data[pos:pos + 4]
        offset = int.from_bytes(data[pos + 4:pos + 8], "big")
        compressed_length = int.from_bytes(data[pos + 8:pos + 12], "big")
        original_length = int.from_bytes(data[pos + 12:pos + 16], "big")
        checksum = int.from_bytes(data[pos + 16:pos + 20], "big")
        if offset + compressed_length > len(data):
            raise ConversionError("failed", detail="damaged WOFF font")
        payload = data[offset:offset + compressed_length]
        if compressed_length < original_length:
            try:
                raw = zlib.decompress(payload)
            except zlib.error:
                raise ConversionError("failed", detail="damaged WOFF font")
        else:
            raw = payload
        if len(raw) != original_length:
            raise ConversionError("failed", detail="damaged WOFF font")
        tables.append((tag, checksum, raw))
    tables.sort(key=lambda item: item[0])
    entry_selector = count.bit_length() - 1
    search_range = (1 << entry_selector) * 16
    range_shift = count * 16 - search_range
    header = (
        flavor + count.to_bytes(2, "big") + search_range.to_bytes(2, "big")
        + entry_selector.to_bytes(2, "big") + range_shift.to_bytes(2, "big")
    )
    directory_size = 12 + 16 * count
    offset = directory_size
    records = []
    chunks = []
    for tag, checksum, raw in tables:
        records.append(tag + checksum.to_bytes(4, "big") + offset.to_bytes(4, "big")
                       + len(raw).to_bytes(4, "big"))
        chunks.append(raw)
        padding = (-len(raw)) & 3
        if padding:
            chunks.append(b"\x00" * padding)
        offset += len(raw) + padding
    return header + b"".join(records) + b"".join(chunks)


def _woff2_run(binary, src, target):
    with tempfile.TemporaryDirectory(prefix="filee-font-") as temp:
        folder = Path(temp)
        suffix = ".woff2" if target == "woff2" else ".ttf"
        work = folder / ("input" + (src.suffix if src.suffix else ".ttf"))
        shutil.copyfile(src, work)
        run_checked([binary, str(work)], "woff2", cwd=str(folder))
        produced = sorted(
            path for path in folder.iterdir()
            if path.is_file() and path != work and path.suffix.lower() in (".ttf", ".otf", ".woff2")
        )
        if not produced:
            raise ConversionError("no_output")
        return produced[0].read_bytes()


def convert_font(src, target, kind):
    ext = source_ext(src)
    if ext == "woff2":
        binary = find_engine("woff2_decompress")
        if not binary:
            raise ConversionError("missing_tool", tool="woff2")
        sfnt = _woff2_run(binary, src, "ttf")
        content = _sfnt_to_woff(sfnt) if target == "woff" else sfnt
    elif ext == "woff":
        sfnt = _woff_to_sfnt(src.read_bytes())
        if target == "woff2":
            binary = find_engine("woff2_compress")
            if not binary:
                raise ConversionError("missing_tool", tool="woff2")
            with tempfile.TemporaryDirectory(prefix="filee-font-") as temp:
                work = Path(temp) / "input.ttf"
                work.write_bytes(sfnt)
                run_checked([binary, str(work)], "woff2", cwd=temp)
                produced = [path for path in Path(temp).iterdir()
                            if path.is_file() and path != work and path.suffix.lower() == ".woff2"]
                if not produced:
                    raise ConversionError("no_output")
                content = produced[0].read_bytes()
        else:
            content = sfnt
    elif ext in ("ttf", "otf"):
        if target == "woff":
            content = _sfnt_to_woff(src.read_bytes())
        elif target == "woff2":
            binary = find_engine("woff2_compress")
            if not binary:
                raise ConversionError("missing_tool", tool="woff2")
            content = _woff2_run(binary, src, "woff2")
        else:
            raise ConversionError("unsupported")
    else:
        raise ConversionError("unsupported")
    out = allocate_outputs(src, target, 1)[0]
    out.write_bytes(content)
    return [out]


def _data_load(src, ext):
    text = src.read_bytes().decode("utf-8-sig", errors="replace")
    try:
        if ext in ("jsonl", "ndjson"):
            return [json.loads(line) for line in text.splitlines() if line.strip()]
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ConversionError("failed", detail=str(error))


def _data_cell(value):
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _data_table(value):
    records = value if isinstance(value, list) else [value]
    if records and all(isinstance(record, dict) for record in records):
        columns = []
        for record in records:
            for key in record:
                if key not in columns:
                    columns.append(key)
        rows = [[_data_cell(record.get(column, "")) for column in columns] for record in records]
        return columns, rows
    if records and all(isinstance(record, list) for record in records):
        return None, [[_data_cell(item) for item in record] for record in records]
    return ["value"], [[_data_cell(record)] for record in records]


def convert_data(src, target, kind):
    ext = source_ext(src)
    value = _data_load(src, ext)
    out = allocate_outputs(src, target, 1)[0]
    if target == "json":
        out.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif target == "jsonl":
        records = value if isinstance(value, list) else [value]
        out.write_text(
            "".join(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n" for record in records),
            encoding="utf-8",
        )
    elif target in ("csv", "tsv"):
        columns, rows = _data_table(value)
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter="\t" if target == "tsv" else ",", lineterminator="\n")
        if columns is not None:
            writer.writerow(columns)
        writer.writerows(rows)
        out.write_text(buffer.getvalue(), encoding="utf-8")
    else:
        out.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return [out]


PANDOC_INPUT_FORMATS = {
    "md": "markdown", "markdown": "markdown", "html": "html", "htm": "html",
    "xhtml": "html", "docx": "docx", "docm": "docx", "odt": "odt", "rtf": "rtf",
    "txt": "plain", "log": "plain", "epub": "epub", "fb2": "fb2",
}
PANDOC_OUTPUT_FORMATS = {
    "md": "gfm", "markdown": "gfm", "html": "html", "htm": "html", "txt": "plain",
    "docx": "docx", "odt": "odt", "rtf": "rtf", "epub": "epub",
}


def convert_pandoc(binary, src, target, kind):
    if target not in PANDOC_OUTPUT_FORMATS:
        raise ConversionError("bad_target")
    source_format = PANDOC_INPUT_FORMATS.get(source_ext(src))
    if not source_format:
        raise ConversionError("unsupported")
    out = allocate_outputs(src, target, 1)[0]
    temp_out = out.with_name("." + out.name + ".tmp")
    try:
        run_checked([
            binary, str(src), "-f", source_format,
            "-t", PANDOC_OUTPUT_FORMATS[target], "-o", str(temp_out),
        ], "pandoc")
        shutil.move(str(temp_out), str(out))
    finally:
        temp_out.unlink(missing_ok=True)
    return [out]


def convert_calibre(binary, src, target, kind):
    out = allocate_outputs(src, target, 1)[0]
    temp_out = out.with_name(out.stem + ".tmp." + target)
    try:
        run_checked([binary, str(src), str(temp_out)], "calibre")
        shutil.move(str(temp_out), str(out))
    finally:
        temp_out.unlink(missing_ok=True)
    return [out]


def _mesh_indexed(vertices, faces):
    lookup = {}
    indexed = []
    remap = []
    for vertex in vertices:
        key = (round(vertex[0], 6), round(vertex[1], 6), round(vertex[2], 6))
        if key not in lookup:
            lookup[key] = len(indexed)
            indexed.append((float(vertex[0]), float(vertex[1]), float(vertex[2])))
        remap.append(lookup[key])
    fixed = []
    for face in faces:
        triangle = [remap[index] for index in face]
        if len(triangle) >= 3:
            fixed.append(triangle)
    return {"vertices": indexed, "faces": fixed}


def _triangles(mesh):
    for face in mesh["faces"]:
        for index in range(1, len(face) - 1):
            yield face[0], face[index], face[index + 1]


def _mesh_read_obj(src):
    vertices = []
    faces = []
    for line in src.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split()
        if not parts:
            continue
        if parts[0] == "v" and len(parts) >= 4:
            try:
                vertices.append((float(parts[1]), float(parts[2]), float(parts[3])))
            except ValueError:
                pass
        elif parts[0] == "f" and len(parts) >= 4:
            face = []
            for token in parts[1:]:
                value = token.split("/")[0]
                try:
                    index = int(value)
                except ValueError:
                    continue
                face.append(index - 1 if index > 0 else len(vertices) + index)
            faces.append(face)
    return {"vertices": vertices, "faces": faces}


def _mesh_write_obj(mesh, out):
    lines = [f"v {x:.6g} {y:.6g} {z:.6g}" for x, y, z in mesh["vertices"]]
    lines += ["f " + " ".join(str(index + 1) for index in face) for face in mesh["faces"] if len(face) >= 3]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _mesh_read_stl(src):
    data = src.read_bytes()
    vertices = []
    faces = []
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if 84 + count * 50 == len(data):
            offset = 84
            for _ in range(count):
                values = struct.unpack_from("<12fH", data, offset)
                offset += 50
                base = len(vertices)
                for index in (3, 6, 9):
                    vertices.append((values[index], values[index + 1], values[index + 2]))
                faces.append([base, base + 1, base + 2])
            return _mesh_indexed(vertices, faces)
    text = data.decode("utf-8", errors="replace")
    facet = []
    for line in text.splitlines():
        parts = line.strip().split()
        if parts and parts[0] == "vertex" and len(parts) >= 4:
            try:
                facet.append((float(parts[1]), float(parts[2]), float(parts[3])))
            except ValueError:
                pass
            if len(facet) == 3:
                base = len(vertices)
                vertices.extend(facet)
                faces.append([base, base + 1, base + 2])
                facet = []
    return _mesh_indexed(vertices, faces)


def _mesh_write_stl(mesh, out):
    triangles = []
    for a, b, c in _triangles(mesh):
        va, vb, vc = mesh["vertices"][a], mesh["vertices"][b], mesh["vertices"][c]
        ux, uy, uz = vb[0] - va[0], vb[1] - va[1], vb[2] - va[2]
        vx, vy, vz = vc[0] - va[0], vc[1] - va[1], vc[2] - va[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        length = (nx * nx + ny * ny + nz * nz) ** 0.5 or 1.0
        triangles.append((nx / length, ny / length, nz / length, va, vb, vc))
    with open(out, "wb") as stream:
        stream.write(b"Filee Python STL".ljust(80, b"\x00"))
        stream.write(struct.pack("<I", len(triangles)))
        for nx, ny, nz, va, vb, vc in triangles:
            stream.write(struct.pack(
                "<12fH", nx, ny, nz, *va, *vb, *vc, 0,
            ))


def _mesh_read_ply(src):
    data = src.read_bytes()
    marker = data.find(b"end_header")
    if marker < 0:
        raise ConversionError("failed", detail="not a PLY file")
    header_end = data.find(b"\n", marker)
    if header_end < 0:
        header_end = len(data)
    header = data[:marker].decode("ascii", errors="replace").splitlines()
    body = data[header_end + 1:]
    binary = False
    elements = []
    for line in header:
        parts = line.strip().split()
        if not parts:
            continue
        if parts[0] == "format" and len(parts) > 1:
            binary = parts[1] != "ascii"
        elif parts[0] == "element" and len(parts) >= 3:
            elements.append({"name": parts[1], "count": int(parts[2]), "props": []})
        elif parts[0] == "property" and elements:
            if len(parts) >= 5 and parts[1] == "list":
                elements[-1]["props"].append(("list", parts[2], parts[3], parts[4]))
            elif len(parts) >= 3:
                elements[-1]["props"].append(("scalar", parts[1], parts[2]))
    vertices = []
    faces = []
    if not binary:
        lines = body.decode("utf-8", errors="replace").splitlines()
        cursor = 0
        for element in elements:
            for _ in range(element["count"]):
                if cursor >= len(lines):
                    break
                parts = lines[cursor].split()
                cursor += 1
                if element["name"] == "vertex":
                    name_map = {}
                    for index, prop in enumerate(element["props"]):
                        if prop[0] == "scalar" and index < len(parts):
                            name_map[prop[2]] = parts[index]
                    if all(axis in name_map for axis in ("x", "y", "z")):
                        vertices.append((float(name_map["x"]), float(name_map["y"]), float(name_map["z"])))
                elif element["name"] == "face" and parts:
                    count = int(float(parts[0]))
                    face = [int(float(value)) for value in parts[1:1 + count]]
                    if len(face) >= 3:
                        faces.append(face)
        return {"vertices": vertices, "faces": faces}
    cursor = 0
    scalar_formats = {
        "char": "b", "int8": "b", "uchar": "B", "uint8": "B",
        "short": "h", "int16": "h", "ushort": "H", "uint16": "H",
        "int": "i", "int32": "i", "uint": "I", "uint32": "I",
        "float": "f", "float32": "f", "double": "d", "float64": "d",
    }
    for element in elements:
        for _ in range(element["count"]):
            values = {}
            for prop in element["props"]:
                if prop[0] == "scalar":
                    fmt = scalar_formats.get(prop[1])
                    if not fmt:
                        raise ConversionError("failed", detail="unsupported PLY property")
                    size = struct.calcsize("<" + fmt)
                    values[prop[2]] = struct.unpack_from("<" + fmt, body, cursor)[0]
                    cursor += size
                else:
                    count_fmt = scalar_formats.get(prop[1])
                    item_fmt = scalar_formats.get(prop[2])
                    if not count_fmt or not item_fmt:
                        raise ConversionError("failed", detail="unsupported PLY list")
                    csize = struct.calcsize("<" + count_fmt)
                    count = struct.unpack_from("<" + count_fmt, body, cursor)[0]
                    cursor += csize
                    isize = struct.calcsize("<" + item_fmt)
                    items = list(struct.unpack_from("<" + item_fmt * count, body, cursor))
                    cursor += isize * count
                    values[prop[3]] = items
            if element["name"] == "vertex" and all(axis in values for axis in ("x", "y", "z")):
                vertices.append((float(values["x"]), float(values["y"]), float(values["z"])))
            elif element["name"] == "face":
                indices = next((value for key, value in values.items()
                                if isinstance(value, list) and len(value) >= 3), None)
                if indices is not None:
                    faces.append([int(index) for index in indices])
    return {"vertices": vertices, "faces": faces}


def _mesh_write_ply(mesh, out):
    lines = [
        "ply", "format ascii 1.0",
        f"element vertex {len(mesh['vertices'])}",
        "property float x", "property float y", "property float z",
        f"element face {len(mesh['faces'])}",
        "property list uchar int vertex_indices",
        "end_header",
    ]
    lines += [f"{x:.6g} {y:.6g} {z:.6g}" for x, y, z in mesh["vertices"]]
    lines += [f"{len(face)} " + " ".join(str(index) for index in face) for face in mesh["faces"] if len(face) >= 3]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _mesh_read_3mf(src):
    with zipfile.ZipFile(src) as archive:
        model_name = next((name for name in archive.namelist() if name.lower().endswith(".model")), None)
        if not model_name:
            raise ConversionError("failed", detail="3MF without a model")
        root = ET.fromstring(archive.read(model_name))
    vertices = []
    faces = []
    for node in root.iter():
        local = node.tag.rsplit("}", 1)[-1]
        if local == "vertex":
            try:
                vertices.append((float(node.get("x", 0)), float(node.get("y", 0)), float(node.get("z", 0))))
            except ValueError:
                pass
        elif local == "triangle":
            try:
                faces.append([int(node.get("v1", 0)), int(node.get("v2", 0)), int(node.get("v3", 0))])
            except ValueError:
                pass
    return {"vertices": vertices, "faces": faces}


def _mesh_write_3mf(mesh, out):
    vertex_xml = "".join(
        f'<vertex x="{x:.6g}" y="{y:.6g}" z="{z:.6g}"/>' for x, y, z in mesh["vertices"]
    )
    triangle_xml = "".join(
        f'<triangle v1="{face[0]}" v2="{face[1]}" v3="{face[2]}"/>'
        for face in mesh["faces"] if len(face) >= 3
    )
    model = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        '<resources><object id="1" type="model"><mesh><vertices>'
        + vertex_xml + "</vertices><triangles>" + triangle_xml + "</triangles></mesh></object></resources>"
        '<build><item objectid="1"/></build></model>\n'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
        "</Types>\n"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
        "</Relationships>\n"
    )
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("3D/3dmodel.model", model)


def _mesh_read_gltf(src, ext):
    data = src.read_bytes()
    document = None
    binary_chunk = b""
    if ext == "glb":
        if data[:4] != b"glTF":
            raise ConversionError("failed", detail="not a GLB file")
        offset = 12
        while offset + 8 <= len(data):
            length, kind = struct.unpack_from("<II", data, offset)
            chunk = data[offset + 8:offset + 8 + length]
            if kind == 0x4E4F534A:
                document = json.loads(chunk.decode("utf-8-sig"))
            elif kind == 0x004E4942 and not binary_chunk:
                binary_chunk = chunk
            offset += 8 + length
        if document is None:
            raise ConversionError("failed", detail="GLB without JSON")
    else:
        document = json.loads(data.decode("utf-8-sig"))
    buffers = []
    for index, entry in enumerate(document.get("buffers", [])):
        uri = entry.get("uri")
        if not uri:
            buffers.append(binary_chunk)
        elif uri.startswith("data:"):
            buffers.append(base64.b64decode(uri.split(",", 1)[1]))
        else:
            try:
                buffers.append((src.parent / urllib.parse.unquote(uri)).read_bytes())
            except OSError:
                buffers.append(b"")
    vertices = []
    faces = []

    def accessor(accessor_index):
        spec = document["accessors"][accessor_index]
        view = document["bufferViews"][spec["bufferView"]]
        buffer = buffers[view.get("buffer", 0)]
        offset = view.get("byteOffset", 0) + spec.get("byteOffset", 0)
        components = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[spec["type"]]
        fmt = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}[spec["componentType"]]
        item_size = struct.calcsize("<" + fmt)
        stride = view.get("byteStride") or item_size * components
        values = []
        for index in range(spec["count"]):
            position = offset + index * stride
            if components == 1:
                values.append(struct.unpack_from("<" + fmt, buffer, position)[0])
            else:
                values.append(struct.unpack_from("<" + fmt * components, buffer, position))
        return values

    for mesh in document.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            attributes = primitive.get("attributes", {})
            if "POSITION" not in attributes:
                continue
            base = len(vertices)
            positions = accessor(attributes["POSITION"])
            vertices.extend((float(value[0]), float(value[1]), float(value[2])) for value in positions)
            if "indices" in primitive:
                indices = accessor(primitive["indices"])
            else:
                indices = list(range(len(positions)))
            mode = primitive.get("mode", 4)
            if mode == 4:
                for index in range(0, len(indices) - 2, 3):
                    faces.append([base + indices[index], base + indices[index + 1], base + indices[index + 2]])
            elif mode in (5, 6):
                for index in range(len(indices) - 2):
                    a, b, c = base + indices[index], base + indices[index + 1], base + indices[index + 2]
                    faces.append([a, c, b] if (mode == 5 and index % 2) else [a, b, c])
    return _mesh_indexed(vertices, faces)


def _mesh_gltf_parts(mesh):
    positions = b"".join(struct.pack("<3f", x, y, z) for x, y, z in mesh["vertices"])
    indices = [index for triangle in _triangles(mesh) for index in triangle]
    index_bytes = b"".join(struct.pack("<I", index) for index in indices)
    while len(positions) % 4:
        positions += b"\x00"
    while len(index_bytes) % 4:
        index_bytes += b"\x00"
    buffer = positions + index_bytes
    document = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "mode": 4}]}],
        "buffers": [{"byteLength": len(buffer)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(positions), "target": 34962},
            {"buffer": 0, "byteOffset": len(positions), "byteLength": len(index_bytes), "target": 34963},
        ],
        "accessors": [
            {
                "bufferView": 0, "componentType": 5126, "count": len(mesh["vertices"]),
                "type": "VEC3",
                "min": [min((v[i] for v in mesh["vertices"]), default=0.0) for i in range(3)],
                "max": [max((v[i] for v in mesh["vertices"]), default=0.0) for i in range(3)],
            },
            {"bufferView": 1, "componentType": 5125, "count": len(indices), "type": "SCALAR"},
        ],
    }
    return document, buffer


def _mesh_write_gltf(mesh, out, binary):
    document, buffer = _mesh_gltf_parts(mesh)
    if not binary:
        document["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(buffer).decode("ascii")
        out.write_text(json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        return
    json_bytes = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4:
        json_bytes += b" "
    while len(buffer) % 4:
        buffer += b"\x00"
    total = 12 + 8 + len(json_bytes) + 8 + len(buffer)
    with open(out, "wb") as stream:
        stream.write(struct.pack("<4sII", b"glTF", 2, total))
        stream.write(struct.pack("<I4s", len(json_bytes), b"JSON"))
        stream.write(json_bytes)
        stream.write(struct.pack("<I4s", len(buffer), b"BIN\x00"))
        stream.write(buffer)


def _mesh_read_smd(src):
    vertices = []
    faces = []
    lines = [line.strip() for line in src.read_text(encoding="utf-8", errors="replace").splitlines()]
    in_triangles = False
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.lower() == "triangles":
            in_triangles = True
            index += 1
            continue
        if in_triangles and line.lower() in ("end", ""):
            if line.lower() == "end":
                break
            index += 1
            continue
        if in_triangles:
            if index + 3 >= len(lines):
                break
            base = len(vertices)
            ok = True
            for offset in range(1, 4):
                parts = lines[index + offset].split()
                if len(parts) < 4:
                    ok = False
                    break
                try:
                    vertices.append((float(parts[1]), float(parts[2]), float(parts[3])))
                except ValueError:
                    ok = False
                    break
            if ok:
                faces.append([base, base + 1, base + 2])
            index += 4
            continue
        index += 1
    return _mesh_indexed(vertices, faces)


def _mesh_write_smd(mesh, out):
    lines = ["version 1", "nodes", '0 "mesh" -1', "end", "skeleton", "time 0", "0 0 0 0 0 0", "end", "triangles"]
    for a, b, c in _triangles(mesh):
        lines.append("0 0 0 0 0 0 0 0")
        for index in (a, b, c):
            x, y, z = mesh["vertices"][index]
            lines.append(f"0 {x:.6g} {y:.6g} {z:.6g} 0 0 1 0 0")
    lines.append("end")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _mesh_read(src, ext):
    if ext == "obj":
        return _mesh_read_obj(src)
    if ext == "stl":
        return _mesh_read_stl(src)
    if ext == "ply":
        return _mesh_read_ply(src)
    if ext == "3mf":
        return _mesh_read_3mf(src)
    if ext in ("gltf", "glb"):
        return _mesh_read_gltf(src, ext)
    if ext == "smd":
        return _mesh_read_smd(src)
    raise ConversionError("unsupported")


def _mesh_preview_svg(mesh):
    vertices = mesh["vertices"]
    if not vertices:
        raise ConversionError("failed", detail="the model is empty")
    import math
    cos30, sin30 = math.cos(math.radians(30)), math.sin(math.radians(30))
    projected = []
    depths = []
    for x, y, z in vertices:
        projected.append(((x - y) * cos30, (x + y) * sin30 - z))
        depths.append(x + y + z)
    min_x = min(point[0] for point in projected)
    max_x = max(point[0] for point in projected)
    min_y = min(point[1] for point in projected)
    max_y = max(point[1] for point in projected)
    width, height = 800, 600
    margin = 40
    scale = min((width - 2 * margin) / max(max_x - min_x, 1e-9),
                (height - 2 * margin) / max(max_y - min_y, 1e-9))
    screen = [
        (margin + (px - min_x) * scale + (width - 2 * margin - (max_x - min_x) * scale) / 2,
         margin + (max_y - py) * scale + (height - 2 * margin - (max_y - min_y) * scale) / 2)
        for px, py in projected
    ]
    faces = [face for face in mesh["faces"] if len(face) >= 3]
    faces = faces[:5000]
    faces.sort(key=lambda face: sum(depths[index] for index in face) / len(face))
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
    ]
    for face in faces:
        points = " ".join(f"{screen[index][0]:.1f},{screen[index][1]:.1f}" for index in face)
        parts.append(f'<polygon points="{points}" fill="#c9d2dc" fill-opacity="0.88" stroke="#27313d" stroke-width="0.7"/>')
    parts.append("</svg>\n")
    return "\n".join(parts)


def convert_model3d(src, target, kind):
    ext = source_ext(src)
    mesh = _mesh_read(src, ext)
    if not mesh["faces"]:
        raise ConversionError("failed", detail="the model has no faces")
    out = allocate_outputs(src, target, 1)[0]
    if target == "obj":
        _mesh_write_obj(mesh, out)
    elif target == "stl":
        _mesh_write_stl(mesh, out)
    elif target == "ply":
        _mesh_write_ply(mesh, out)
    elif target == "3mf":
        _mesh_write_3mf(mesh, out)
    elif target in ("gltf", "glb"):
        _mesh_write_gltf(mesh, out, target == "glb")
    elif target == "smd":
        _mesh_write_smd(mesh, out)
    else:
        magick = find_engine("magick")
        if not magick:
            raise ConversionError("missing_tool", tool="ImageMagick")
        with tempfile.TemporaryDirectory(prefix="filee-3d-") as temp:
            preview = Path(temp) / "preview.svg"
            preview.write_text(_mesh_preview_svg(mesh), encoding="utf-8")
            run_checked([magick, str(preview), str(out)], "magick")
    return [out]


def _dxf_pairs(text):
    lines = text.splitlines()
    pairs = []
    index = 0
    while index + 1 < len(lines):
        pairs.append((lines[index].strip(), lines[index + 1].strip()))
        index += 2
    return pairs


def _dxf_entities(src):
    data = src.read_bytes()
    for encoding in ("utf-8-sig", "cp1251", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode("utf-8", errors="replace")
    pairs = _dxf_pairs(text)
    entities = []
    section = None
    index = 0
    while index < len(pairs):
        code, value = pairs[index]
        if code == "0" and value == "SECTION":
            if index + 1 < len(pairs) and pairs[index + 1][0] == "2":
                section = pairs[index + 1][1]
                index += 2
                continue
        if code == "0" and value == "ENDSEC":
            section = None
            index += 1
            continue
        if section == "ENTITIES" and code == "0" and value not in ("SEQEND",):
            entity = {"type": value, "data": []}
            index += 1
            while index < len(pairs) and pairs[index][0] != "0":
                entity["data"].append(pairs[index])
                index += 1
            entities.append(entity)
            continue
        index += 1
    return entities


def _dxf_first(data, code, default=0.0):
    for pair_code, value in data:
        if pair_code == code:
            try:
                return float(value)
            except ValueError:
                return default
    return default


def _dxf_text(data, code):
    return "".join(value for pair_code, value in data if pair_code == code)


def _dxf_shapes(src):
    shapes = []
    for entity in _dxf_entities(src):
        kind = entity["type"].upper()
        data = entity["data"]
        if kind == "LINE":
            shapes.append(("line", (
                _dxf_first(data, "10"), _dxf_first(data, "20"),
                _dxf_first(data, "11"), _dxf_first(data, "21"),
            )))
        elif kind == "CIRCLE":
            shapes.append(("circle", (
                _dxf_first(data, "10"), _dxf_first(data, "20"), _dxf_first(data, "40"),
            )))
        elif kind == "ARC":
            shapes.append(("arc", (
                _dxf_first(data, "10"), _dxf_first(data, "20"), _dxf_first(data, "40"),
                _dxf_first(data, "50"), _dxf_first(data, "51", _dxf_first(data, "50") + 90),
            )))
        elif kind in ("LWPOLYLINE", "POLYLINE"):
            points = []
            pending_x = None
            for pair_code, value in data:
                if pair_code == "10":
                    try:
                        pending_x = float(value)
                    except ValueError:
                        pending_x = None
                elif pair_code == "20" and pending_x is not None:
                    try:
                        points.append((pending_x, float(value)))
                    except ValueError:
                        pass
                    pending_x = None
            if len(points) >= 2:
                shapes.append(("polyline", points))
            elif len(points) == 1:
                shapes.append(("point", points[0]))
        elif kind in ("TEXT", "MTEXT"):
            value = _dxf_text(data, "1") or _dxf_text(data, "3")
            if value:
                shapes.append(("text", (
                    _dxf_first(data, "10"), _dxf_first(data, "20"),
                    _dxf_first(data, "40", 2.5), value,
                )))
    return shapes


def _dxf_svg(shapes):
    xs = []
    ys = []
    for kind, shape in shapes:
        if kind == "line":
            xs += [shape[0], shape[2]]
            ys += [shape[1], shape[3]]
        elif kind == "circle":
            xs += [shape[0] - shape[2], shape[0] + shape[2]]
            ys += [shape[1] - shape[2], shape[1] + shape[2]]
        elif kind == "arc":
            import math
            cx, cy, radius, start, end = shape
            if end <= start:
                end += 360.0
            for step in range(17):
                angle = math.radians(start + (end - start) * step / 16)
                xs.append(cx + radius * math.cos(angle))
                ys.append(cy + radius * math.sin(angle))
        elif kind in ("polyline", "point"):
            points = shape if kind == "polyline" else [shape]
            xs += [p[0] for p in points]
            ys += [p[1] for p in points]
        elif kind == "text":
            xs.append(shape[0])
            ys.append(shape[1])
    if not xs:
        raise ConversionError("failed", detail="the drawing has nothing visible to draw")
    min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
    width = 1200.0
    span_x = max(max_x - min_x, 1e-9)
    span_y = max(max_y - min_y, 1e-9)
    margin = 30.0
    scale = (width - 2 * margin) / span_x
    height = (max_y - min_y) * scale + 2 * margin
    def sx(value):
        return margin + (value - min_x) * scale
    def sy(value):
        return height - margin - (value - min_y) * scale
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}">',
        f'<rect width="{width:.0f}" height="{height:.0f}" fill="#ffffff"/>',
    ]
    for kind, shape in shapes:
        if kind == "line":
            parts.append(
                f'<line x1="{sx(shape[0]):.2f}" y1="{sy(shape[1]):.2f}" x2="{sx(shape[2]):.2f}" y2="{sy(shape[3]):.2f}" '
                f'stroke="#111111" stroke-width="1.2"/>'
            )
        elif kind == "circle":
            parts.append(
                f'<circle cx="{sx(shape[0]):.2f}" cy="{sy(shape[1]):.2f}" r="{shape[2] * scale:.2f}" '
                f'fill="none" stroke="#111111" stroke-width="1.2"/>'
            )
        elif kind == "arc":
            import math
            cx, cy, radius, start, end = shape
            if end <= start:
                end += 360.0
            points = []
            for step in range(25):
                angle = math.radians(start + (end - start) * step / 24)
                points.append((sx(cx + radius * math.cos(angle)), sy(cy + radius * math.sin(angle))))
            path = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
            parts.append(f'<polyline points="{path}" fill="none" stroke="#111111" stroke-width="1.2"/>')
        elif kind == "polyline":
            path = " ".join(f"{sx(x):.2f},{sy(y):.2f}" for x, y in shape)
            parts.append(f'<polyline points="{path}" fill="none" stroke="#111111" stroke-width="1.2"/>')
        elif kind == "point":
            parts.append(f'<circle cx="{sx(shape[0]):.2f}" cy="{sy(shape[1]):.2f}" r="1.5" fill="#111111"/>')
        elif kind == "text":
            x, y, size, value = shape
            pixel = max(8.0, min(64.0, size * scale))
            parts.append(
                f'<text x="{sx(x):.2f}" y="{sy(y):.2f}" font-size="{pixel:.1f}" '
                f'font-family="sans-serif" fill="#111111">{html.escape(value)}</text>'
            )
    parts.append("</svg>\n")
    return "\n".join(parts)


def convert_cad(src, target, kind):
    ext = source_ext(src)
    if ext == "dwg":
        raise ConversionError("missing_tool", tool="LibreDWG")
    try:
        svg = _dxf_svg(_dxf_shapes(src))
    except ET.ParseError as error:
        raise ConversionError("failed", detail=str(error))
    out = allocate_outputs(src, target, 1)[0]
    if target == "svg":
        out.write_text(svg, encoding="utf-8")
        return [out]
    magick = find_engine("magick")
    if not magick:
        raise ConversionError("missing_tool", tool="ImageMagick")
    with tempfile.TemporaryDirectory(prefix="filee-cad-") as temp:
        drawing = Path(temp) / "drawing.svg"
        drawing.write_text(svg, encoding="utf-8")
        run_checked([magick, str(drawing), str(out)], "magick")
    return [out]


SLIDE_THEME = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Office Theme">'
    '<a:themeElements><a:clrScheme name="Office">'
    '<a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
    '<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>'
    '<a:dk2><a:srgbClr val="44546A"/></a:dk2><a:lt2><a:srgbClr val="E7E6E6"/></a:lt2>'
    '<a:accent1><a:srgbClr val="4472C4"/></a:accent1><a:accent2><a:srgbClr val="ED7D31"/></a:accent2>'
    '<a:accent3><a:srgbClr val="A5A5A5"/></a:accent3><a:accent4><a:srgbClr val="FFC000"/></a:accent4>'
    '<a:accent5><a:srgbClr val="5B9BD5"/></a:accent5><a:accent6><a:srgbClr val="70AD47"/></a:accent6>'
    '<a:hlink><a:srgbClr val="0563C1"/></a:hlink><a:folHlink><a:srgbClr val="954F72"/></a:folHlink>'
    '</a:clrScheme>'
    '<a:fontScheme name="Office"><a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
    '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
    '<a:fmtScheme name="Office">'
    '<a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
    '<a:lnStyleLst><a:ln w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:prstDash val="solid"/></a:ln><a:ln w="12700" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:prstDash val="solid"/></a:ln><a:ln w="19050" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:prstDash val="solid"/></a:ln></a:lnStyleLst>'
    '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle>'
    '<a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
    '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>'
    '</a:fmtScheme></a:themeElements></a:theme>'
)


def _slide_pptx_rels(entries):
    body = "".join(
        f'<Relationship Id="rId{index}" Type="{kind}" Target="{target}"/>'
        for index, kind, target in entries
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + body + "</Relationships>"
    )


def _write_picture_pptx(pages, out, width, height):
    n = len(pages)
    slide_entries = "".join(
        f'<Override PartName="/ppt/slides/slide{index + 1}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        for index in range(n)
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="jpeg" ContentType="image/jpeg"/>'
        '<Override PartName="/ppt/presentation.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
        '<Override PartName="/ppt/theme/theme1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
        + slide_entries + "</Types>"
    )
    root_rels = _slide_pptx_rels([
        (1, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument",
         "ppt/presentation.xml"),
    ])
    pres_rels = _slide_pptx_rels(
        [(1, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster",
          "slideMasters/slideMaster1.xml")]
        + [
            (index + 2, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide",
             f"slides/slide{index + 1}.xml")
            for index in range(n)
        ]
    )
    ns = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
          'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
    sld_ids = "".join(
        f'<p:sldId id="{256 + index}" r:id="rId{index + 2}"/>' for index in range(n)
    )
    presentation = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:presentation {ns}>'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        f'<p:sldIdLst>{sld_ids}</p:sldIdLst>'
        f'<p:sldSz cx="{width}" cy="{height}"/>'
        '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
    )
    master_rels = _slide_pptx_rels([
        (1, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout",
         "../slideLayouts/slideLayout1.xml"),
        (2, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme",
         "../theme/theme1.xml"),
    ])
    layout_rels = _slide_pptx_rels([
        (1, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster",
         "../slideMasters/slideMaster1.xml"),
    ])
    master = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sldMaster {ns}><p:cSld><p:spTree>'
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr/></p:spTree></p:cSld>'
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
        'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>'
    )
    layout = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sldLayout {ns} type="blank" preserve="1"><p:cSld><p:spTree>'
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr/></p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
    )

    def slide_xml(index):
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:sld {ns}><p:cSld><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr/>'
            f'<p:pic><p:nvPicPr><p:cNvPr id="2" name="Page {index + 1}"/>'
            '<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
            f'<p:blipFill><a:blip r:embed="rId2"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            f'<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{width}" cy="{height}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
            '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
        )

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("ppt/presentation.xml", presentation)
        archive.writestr("ppt/_rels/presentation.xml.rels", pres_rels)
        archive.writestr("ppt/slideMasters/slideMaster1.xml", master)
        archive.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", master_rels)
        archive.writestr("ppt/slideLayouts/slideLayout1.xml", layout)
        archive.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", layout_rels)
        archive.writestr("ppt/theme/theme1.xml", SLIDE_THEME)
        for index, page in enumerate(pages):
            archive.writestr(f"ppt/slides/slide{index + 1}.xml", slide_xml(index))
            archive.writestr(
                f"ppt/slides/_rels/slide{index + 1}.xml.rels",
                _slide_pptx_rels([
                    (1, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout",
                     "../slideLayouts/slideLayout1.xml"),
                    (2, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image",
                     f"../media/image{index + 1}.jpeg"),
                ]),
            )
            archive.writestr(f"ppt/media/image{index + 1}.jpeg", page.read_bytes())


def convert_pdfslides(src, target, kind):
    cairo = find_engine("pdftocairo")
    if not cairo:
        raise ConversionError("missing_tool", tool="poppler")
    with tempfile.TemporaryDirectory(prefix="filee-slides-") as temp:
        folder = Path(temp)
        prefix = folder / "page"
        run_checked([cairo, "-jpeg", "-r", "150", "-jpegopt", "quality=90", str(src), str(prefix)], "pdftocairo")
        pages = sorted(
            (path for path in folder.iterdir() if path.suffix.lower() == ".jpg"),
            key=lambda path: int(re.sub(r"\D", "", path.stem) or 0),
        )
        if not pages:
            raise ConversionError("no_output")
        magick = find_engine("magick")
        if not magick:
            raise ConversionError("missing_tool", tool="ImageMagick")
        probe = subprocess.run(
            [magick, "identify", "-format", "%w %h", str(pages[0])],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False,
        )
        if probe.returncode != 0:
            raise ConversionError("failed", detail=(probe.stderr or probe.stdout).strip())
        pixel_w, pixel_h = (int(value) for value in probe.stdout.split()[:2])
        slide_width = max(1, round(pixel_w * 6096))
        slide_height = max(1, round(pixel_h * 6096))
        out = allocate_outputs(src, target, 1)[0]
        _write_picture_pptx(pages, out, slide_width, slide_height)
        return [out]


CONVERTERS = {
    "magick": convert_magick,
    "ffmpeg": convert_ffmpeg,
    "libreoffice": convert_libreoffice,
    "pdftocairo": convert_pdftocairo,
    "pdftotext": convert_pdftotext,
    "pdftohtml": convert_pdftohtml,
    "ghostscript": convert_ghostscript,
    "woff2_compress": convert_woff2,
    "woff2_decompress": convert_woff2,
    "ooxml": convert_ooxml,
    "palette": convert_palette,
    "archive": convert_archive,
    "markdown": convert_markdown,
    "subtitles": convert_subtitles,
    "ebook": convert_ebook,
    "email": convert_email,
    "geo": convert_geo,
    "font": convert_font,
    "data": convert_data,
    "pandoc": convert_pandoc,
    "calibre": convert_calibre,
    "pdf-slides": convert_pdfslides,
    "model3d": convert_model3d,
    "cad": convert_cad,
}


def convert_file(source, target):
    src = Path(source)
    ext = source_ext(src)
    kind = KINDS.get(ext, "text")
    if not src.is_file():
        return {"ok": False, "error": "missing_file"}
    engine = target_engine(kind, target, ext)
    if engine is None:
        return {"ok": False, "error": "bad_target"}
    binary = find_engine(engine)
    if not binary:
        return {"ok": False, "error": "missing_tool", "tool": ENGINE_LABELS[engine]}
    try:
        if engine in BUILTIN_ENGINES:
            outputs = CONVERTERS[engine](src, target, kind)
        elif engine in ("libreoffice", "pdftocairo", "pdftotext", "pdftohtml", "ghostscript",
                        "woff2_compress", "woff2_decompress"):
            outputs = CONVERTERS[engine](binary, src, target, kind)
        else:
            outputs = CONVERTERS[engine](binary, src, target)
    except ConversionError as error:
        return {"ok": False, "error": error.code, "detail": error.detail, "tool": error.tool}
    except OSError as error:
        return {"ok": False, "error": "failed", "detail": str(error)}
    return {"ok": True, "outputs": [str(path) for path in outputs]}


def _exit_on_signal(signum, frame):
    raise SystemExit(128 + signum)


def main(argv):
    signal.signal(signal.SIGTERM, _exit_on_signal)
    if len(argv) == 2 and argv[1] == "catalog":
        print(json.dumps(catalog(), ensure_ascii=False))
        return 0
    if len(argv) == 4 and argv[1] == "convert":
        print(json.dumps(convert_file(argv[2], argv[3]), ensure_ascii=False))
        return 0
    print(
        "usage: convert.py catalog | convert.py convert <source> <target>",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
