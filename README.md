# Filee for Serpantinum

A small offline file converter in the style of [Serpantinum](https://serpantinum.dev). Pick files in a
popup, drop them on a format, and get the result next to the original.

It follows the main idea of [Filee](https://github.com/KnifeLemon/Filee): your files are converted on
your own computer, without uploading them anywhere. Instead of bundling a full converter, this plugin
uses the conversion tools already installed on the system.

## Requirements

- Serpantinum 2.8.1 or newer.
- `python3` (standard library only).
- Optional conversion tools, installed only when needed:
  - `magick` (ImageMagick) — images
  - `ffmpeg` — audio and video
  - `libreoffice` (or `soffice`) — documents, spreadsheets and presentations
  - `pdftocairo` / `pdftotext` (poppler) — PDF images and text
  - `gs` (Ghostscript) — EPS/PS ↔ PDF and EPS/PS → PNG
  - `woff2_compress` / `woff2_decompress` — WOFF2 font support
  - `pandoc` — DOCX/ODT/RTF → Markdown (when installed)
  - `ebook-convert` (Calibre) — E-book → MOBI/AZW3 (when installed)
- Built into `convert.py` (ported from Filee's C# engines):
  - Office Open XML variants (DOCM/DOTX/DOTM ↔ DOCX, XLSM/XLTX ↔ XLSX,
    PPTM/POTX/POTM/PPSX/PPSM ↔ PPTX) and colour palettes (PAL/GPL/ACT → GPL, ACT, TXT, JSON, SVG);
  - archives (ZIP/TAR/TAR.GZ/TAR.BZ2/TAR.XZ → ZIP, TAR, TGZ, TBZ2, TXZ) and single-stream
    GZ/BZ2/XZ → GZ/BZ2/XZ;
  - Markdown → HTML/TXT; subtitles (SRT, VTT, ASS/SSA, LRC, SMI, TTML, MicroDVD, KRC → SRT, VTT,
    ASS, SSA, LRC, SMI, TTML, SUB, TXT);
  - e-books (EPUB/FB2/HTML/TXT/MD → EPUB, FB2, TXT, HTML);
  - e-mail (EML/MHTML → HTML, TXT, ZIP of attachments);
  - geospatial data (GeoJSON/KML/GPX/CSV/TSV ↔ each other);
  - fonts (TTF/OTF/WOFF ↔ TTF, WOFF, WOFF2);
  - structured data (JSON/JSONL → JSON, JSONL, CSV, TSV, TXT);
  - PDF picture slides (PDF → PPTX, one image slide per page; uses `pdftocairo` and ImageMagick);
  - 3D models (GLB, glTF, STL, OBJ, 3MF, PLY, SMD ↔ each other, preview PNG/JPG; FBX/3DS/MDL sources
    are recognised but their readers are not ported yet);
  - CAD (DXF → SVG, PDF, PNG, JPG with lines, circles, arcs, polylines and text; DWG needs LibreDWG).

Formats whose tool is missing are hidden. If no target remains, the popup says which tool to install.

## Install

From the marketplace, or from the terminal:

```sh
serpantinum plugin install Bjork133/filee
```

For development, link the checkout instead:

```sh
serpantinum plugin link .
```

Then add **Filee** to the bar in **Settings → Bar → General**, or use it from the bar's menu module.

## Use

- Click the bar icon to open the popup, or run:

  ```sh
  serpantinum plugin popup bjork133.filee filee toggle
  ```

- Drop files onto the popup, or press **Choose files** / **Add files** to pick them with the shell's file
  picker. Files of the same type can be converted together.
- To open the format ring from a file manager, select one or more files and either double-tap **Ctrl**
  quickly or press **Super+Alt+C**. Both shortcuts are settings (double-tap is on by default,
  Super+Alt+C is off by default) and only act while a file manager is focused. The ring opens in the
  centre of the screen; pick a format and click it to convert. This asks the focused file manager to
  copy its selection with Ctrl+C and reads the copied `text/uri-list`, so the selection ends up in your
  clipboard.
- When a file has more than 7 targets, the ring first shows **groups** as round slices; click a group
  and its formats grow out as a second layer around it. Click another group to switch, click the
  selected group again or right-click to go back to the groups, and use the mouse wheel while
  expanded to cycle groups.
- Pick a format in the donut around the centre to convert every selected file. Each file is converted
  next to its source; an existing file is never overwritten (a `-2`, `-3`, … suffix is added to the
  name instead).
- The UI uses Serpantinum SDK cards, buttons and rounded corners (`ThemeBackend.borderRadius`), and all
  colours come from the Serpantinum theme, so Matugen palettes, glass and custom accents apply
  automatically.
- The **Results** list shows each job. **Open** opens the converted file; for multi-file results (such as
  a PDF with several pages) **Folder** opens the source folder.

If the popup is closed when a batch finishes, a notification reports the saved path.

## Supported conversions

| Source kind | Extensions | Targets |
| --- | --- | --- |
| Image | PNG, JPG/JPEG, WEBP, TIFF/TIF, BMP, GIF, ICO, AVIF, HEIC/HEIF, SVG/SVGZ, TGA, PPM/PGM/PBM, PSD | JPG, PNG, WEBP, GIF, BMP, TIFF, ICO, PDF |
| Audio | MP3, M4A, AAC, WAV, FLAC, OGG, OPUS, WMA, AIFF/AIF, AMR, APE, WV | MP3, M4A, AAC, WAV, FLAC, OGG, OPUS |
| Video | MP4, M4V, MKV, WEBM, MOV, AVI, WMV, FLV, MPEG/MPG, TS/M2TS, 3GP, OGV, VOB, DAT | MP4, M4V, MOV, MKV, WEBM, AVI, WMV, FLV, MPG, TS, M2TS, 3GP, 3G2, OGV, VOB, Y4M, IVF, NUT |
| Document | DOCX, DOC, ODT, RTF, WPS, OFD, XPS, WPD, ABW, PAGES | PDF, DOCX, ODT, RTF, TXT, HTML |
| Text | TXT, LOG, MD, HTML/HTM, XHTML (and unrecognised extensions) | TXT, HTML, XHTML, EPUB, FB2 |
| Spreadsheet | XLSX, XLSM, XLS, XLT, ODS, CSV, TSV | PDF, XLSX, ODS, CSV, HTML |
| Presentation | PPTX, PPTM, POTX, PPSX, PPT, ODP | PDF, PPTX, ODP |
| PDF | PDF | PNG, JPG, TIFF, SVG, EPS, PS, TXT, PPTX (picture slides), ODG |
| Palette | PAL, GPL, ACT | GPL, ACT, TXT, JSON, SVG |
| Archive | ZIP, JAR, NUPKG, 7Z, RAR, TAR, TGZ, TBZ2, TXZ, CAB, ISO, DEB, RPM (and other archive extensions) | ZIP, TAR, TGZ, TBZ2, TXZ |
| Compressed | GZ, BZ2, XZ, LZMA, Z, LZ, ZST | GZ, BZ2, XZ |
| E-book | EPUB, FB2, MOBI, AZW/AZW3, LIT, LRF, CHM, CBZ, CBR | EPUB, FB2, TXT, HTML (MOBI/AZW3 with Calibre) |
| E-mail | EML, MHT/MHTML, MSG, PST | HTML, TXT, ZIP |
| Subtitles | SRT, VTT, ASS, SSA, LRC, SMI, TTML, SUB, KRC | SRT, VTT, ASS, SSA, LRC, SMI, TTML, SUB, TXT |
| Fonts | TTF, OTF, WOFF, WOFF2, EOT, TTC | TTF, WOFF, WOFF2 |
| Geospatial | GeoJSON, KML, GPX, CSV, TSV | GeoJSON, KML, GPX (CSV/TSV for point data only) |
| Data | JSON, JSONL, NDJSON | JSON, JSONL, CSV, TSV, TXT |
| 3D models | GLB, glTF, STL, OBJ, 3MF, PLY, SMD (FBX, 3DS, MDL readable in Filee, not yet here) | GLB, glTF, STL, OBJ, 3MF, PLY, SMD, PNG, JPG |
| CAD | DXF (DWG needs LibreDWG) | SVG, PDF, PNG, JPG |

- A PDF converted to images writes one file per page (`name-1.png`, `name-2.png`, …) or `name.png`
  for a one-page PDF.
- Target lists are thematic: text files offer text formats, video offers video formats, and PDF
  offers TXT but not HTML.
- `.tar.gz`, `.tar.bz2` and `.tar.xz` are recognised as archives. 7Z/RAR/CAB/ISO and other formats
  without a built-in reader need a `7z`/`7zz`/`7za` binary on `PATH` for archive → archive conversion.
- The ring shows at most 7 formats per group. Longer target lists are split into layered groups;
  right-click or click the active group again to return to the group layer.
- Only the first file of a multi-file document export is written for document to HTML; extra exported
  assets are discarded.

## What it does on your computer

- It asks for the `exec` and `clipboard` permissions: `exec` runs `python3` with `convert.py` and
  `wl-paste`; `clipboard` is requested because the ring reads the file manager selection from the
  clipboard.
- It runs one bundled `python3` process per file; `convert.py` starts the chosen engine directly
  (no shell) and writes its output next to the source.
- It does not use the internet and uploads nothing.
- Temporary LibreOffice profiles and intermediate files live in a temporary folder that is removed after
  each conversion.
- Dropping files onto the popup depends on the compositor passing drag-and-drop to layer surfaces. If
  drops do not arrive, use **Choose files**.
- The double-tap Ctrl and Super+Alt+C triggers are settings, installed into Hyprland's Lua runtime
  while the plugin is loaded. They only fire when the focused window is one of the supported file
  managers (`nautilus`, `dolphin`, `thunar`, `nemo`, `pcmanfm`, `caja`, `krusader`, `doublecmd`,
  `spacefm`, `io.elementary.files`, `ski-file-manager`) that copy the selection with Ctrl+C. The ring reads files from the
  clipboard; clicking a slice starts conversion. The hook is removed when the plugin is unloaded or
  disabled, and nothing is written to Hyprland's configuration files.

## Limitations

Unrecognised extensions are treated as plain text and offered TXT/HTML/XHTML/EPUB/FB2. This is not a
complete port of Filee's C# engine and does not cover all of its 270+ formats. OCR, PDF tables/editable
slides, FBX/3DS/MDL readers, DWG input, camera RAW development and some specialised conversions are not
implemented. Results depend on the installed tool versions and their codecs.

## Tests

```sh
python3 -I test_convert.py
```

## License

MIT. Conversion engines in `convert.py` are ported from [Filee](https://github.com/KnifeLemon/Filee)
by Myeonggu Kim (KnifeLemon) and contributors, also MIT-licensed; see `LICENSE`.
