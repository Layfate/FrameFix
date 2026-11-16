# Third-party software

FrameFix source is MIT licensed. Dependencies retain their own licenses.
The build copies dependency license files and generates a version/license inventory
under `third_party/` beside the executable. ONNX model weights are not bundled.

| Component | Declared license | Upstream |
|---|---|---|
| PySide6 Essentials / Shiboken6 | LGPL-3.0 / GPL alternatives | https://doc.qt.io/qtforpython-6/licenses.html |
| Qt Core / Gui / Widgets and plugins | LGPL-3.0; additional bundled third-party notices apply | https://doc.qt.io/qt-6/licensing.html |
| Pillow | MIT-CMU | https://github.com/python-pillow/Pillow |
| NumPy | BSD-3-Clause and bundled numerical-library licenses | https://github.com/numpy/numpy |
| OpenCV | Apache-2.0 and bundled codec/library notices | https://opencv.org/license/ |
| ONNX Runtime (optional) | MIT and bundled notices | https://github.com/microsoft/onnxruntime |
| PyInstaller bootloader | GPL-2.0-or-later with distribution exception | https://pyinstaller.org/en/stable/license.html |

The onedir build keeps Qt DLLs as separate replaceable files. Rebuild FrameFix
from this repository and the pinned requirements; no proprietary relinking step
is required. Users may modify/replace the LGPL libraries and debug those changes.
The v0.1.0-alpha.1 release provides matching Qt Base, Qt SVG and PySide/Shiboken
source archives alongside the portable application. See `THIRD_PARTY_SOURCES.json`
inside the release ZIP for origins and checksums. Python and OpenSSL license texts
are also included in `docs/licenses/`.
Corresponding upstream sources: [Qt 6.12.0](https://code.qt.io/cgit/qt/qtbase.git/?h=v6.12.0),
[PySide/Shiboken 6.12.0](https://code.qt.io/cgit/pyside/pyside-setup.git/?h=v6.12.0).
Distributors must provide the matching library source and all applicable license
texts/notices with a release, review bundled plugin/codec notices, and preserve
the ability to replace the libraries. This local development build is not a
declaration that public-distribution obligations have all been completed.

Swin2SR model provenance and terms are documented in [docs/model-licenses.md](docs/model-licenses.md).
