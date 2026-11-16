# FrameFix

<img src="src/framefix/assets/framefix-logo.png" alt="Official FrameFix logo" width="128">

An offline desktop editor for straighter, cleaner images. Open an image, review
alignment, adjust geometry and cleanup, compare with the source and export a new file.

![FrameFix desktop](docs/screenshots/framefix.png)

## Download

[Download the Windows x64 portable ZIP](https://github.com/Layfate/FrameFix/releases/download/v0.1.0-alpha.1/FrameFix-v0.1.0-alpha.1-Windows-x64.zip)
from the [v0.1.0-alpha.1 prerelease](https://github.com/Layfate/FrameFix/releases/tag/v0.1.0-alpha.1).
Extract the whole ZIP, then run `FrameFix/FrameFix.exe`. Keep its files together.
This initial build is unsigned and tested locally on Windows 11; Windows 10,
Linux and macOS have not been validated. See the release notes before use.

## Features

- PNG, JPEG, WebP, BMP and TIFF, EXIF orientation and sRGB color conversion.
- Zoom/pan, conservative alignment suggestions, manual rotation and four corners.
- Crop drawing and a visible, optional border-crop proposal.
- Denoise/sharpen, pixel-art mode, undo/redo and original comparison.
- Background processing, cancellation and source-safe PNG/JPEG/WebP exports.
- Optional verified Swin2SR AI 2×, CPU inference and explicit model installation.

Run from source on Windows with 64-bit Python 3.12:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements/runtime.txt
.venv\Scripts\python -m pip install --no-deps -e .
.venv\Scripts\python -m framefix
```

For AI, install `requirements/ai.txt`, open an image and use Upscale to download
or import the approved model. Nothing downloads automatically. Initial AI input
limit is **65,536 pixels**, max 512 per side; large-photo inference needs future
tiling. Geometry and conventional cleanup work without AI.

1. Open or drop an image. Select Document / page for page-boundary proposals;
   General photo never proposes a perspective warp.
2. Review the suggestion and choose Apply auto-fix, or adjust manually.
3. Drag corners on the original, then choose Done adjusting. Arrow keys nudge a
   focused handle; numeric coordinates are also available.
4. Draw a crop on the uncropped result. Adjust cleanup or choose Pixel art.
5. View original or hold Space over the canvas to compare.
6. Export to a new filename. Existing files and sources are never overwritten.

Shortcuts: Ctrl+O open, Ctrl+L apply suggestion, Ctrl+Z undo, Ctrl+Shift+Z redo,
Ctrl+Shift+S export. Wheel zooms; drag pans outside selection modes. “100% preview”
means a display pixel per reduced preview pixel (longest source edge 1400).

Editing is 8-bit sRGB; multi-frame input uses the first frame with a warning.
Sources are bounded to 40 MP / 256 MiB, with a conservative render-memory guard.
Confidence is heuristic, can abstain and is not calibrated probability. Export
strips EXIF/location metadata and embeds sRGB. Atomic publication requires hard
links, normally NTFS. Native operations finish their current stage before cancel.

Build: `./scripts/build_windows.ps1`. Run `dist/FrameFix/FrameFix.exe` with its
whole directory present. This is a local development candidate; clean-VM testing,
broader license/dependency review and signing remain stable-release gates.

[Improved plan](docs/superpowers/plans/2026-11-16-framefix.md) ·
[Architecture](docs/architecture.md) · [Image contracts](docs/image-pipeline.md) ·
[Development](docs/developer-setup.md) · [Model provenance](docs/model-licenses.md) ·
[Third-party notices](THIRD_PARTY_NOTICES.md) · [MIT license](LICENSE)

No accounts, uploads or telemetry. Models use Qt's per-user FrameFix application
data directory. Images and recipes are not persistently cached; exports are
written only where you choose.
