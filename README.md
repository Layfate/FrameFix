<p align="center">
  <img src="src/framefix/assets/framefix-logo.png" alt="FrameFix logo" width="120">
</p>

<h1 align="center">FrameFix</h1>

<p align="center">
  Offline image alignment and enhancement for Windows.
</p>

<p align="center">
  <a href="https://github.com/Layfate/FrameFix/actions/workflows/ci.yml"><img src="https://github.com/Layfate/FrameFix/actions/workflows/ci.yml/badge.svg?branch=main" alt="Windows checks"></a>
  <a href="https://github.com/Layfate/FrameFix/releases/latest"><img src="https://img.shields.io/github/v/release/Layfate/FrameFix?color=158a71" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Layfate/FrameFix?color=476582" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/platform-Windows%20x64-0078D4" alt="Windows x64">
</p>

<p align="center">
  <a href="https://github.com/Layfate/FrameFix/releases/latest"><strong>Download for Windows</strong></a>
  &nbsp;&middot;&nbsp; <a href="#quick-start">Quick start</a>
  &nbsp;&middot;&nbsp; <a href="#documentation">Documentation</a>
  &nbsp;&middot;&nbsp; <a href="https://github.com/Layfate/FrameFix/issues">Report an issue</a>
</p>

---

FrameFix helps you straighten tilted images, correct document perspective, and
apply controlled cleanup. Review each adjustment, compare it with the original,
and export a new file. Your source stays intact, and processing stays on your device.

![FrameFix desktop interface showing a photographed page corrected to its true A4 shape](docs/screenshots/framefix.png)

## Download

**[Download FrameFix v0.1.0 for Windows x64](https://github.com/Layfate/FrameFix/releases/download/v0.1.0/FrameFix-v0.1.0-Windows-x64.zip)**

1. Download and extract the complete ZIP.
2. Open the extracted `FrameFix` folder.
3. Run `FrameFix.exe`.

No Python installation is required. Keep the application folder and its files
together. The portable executable is unsigned.

| Platform | Availability |
|---|---|
| Windows 11 x64 | Packaged release; locally tested |
| Windows 10 x64 | Not yet validated |
| Linux / macOS | No packaged release or validation yet |

See the [release notes](https://github.com/Layfate/FrameFix/releases/tag/v0.1.0)
for version-specific details and limitations.

## Features

| Task | What FrameFix provides |
|---|---|
| Align | Rotation suggestions with confidence indicators and manual angle controls |
| Correct perspective | Page detection, true page proportions (automatic, A4, Letter, square or custom) and draggable or numeric corners |
| Crop | Manual crop selection and an optional, visible border-crop proposal |
| Clean up | Adjustable denoising and sharpening, plus a pixel-art preservation mode |
| Review | Original/result comparison, a true 100% view of the pixels that will be exported, zoom, pan, and undo/redo |
| Export | PNG, JPEG, and WebP output to a new file with overwrite protection |
| Upscale | Optional, verified Swin2SR 2x on CPU, with a quick sample, a time estimate, and cancel |

**Import:** PNG, JPEG, WebP, BMP, and supported TIFF variants. EXIF orientation is
applied on import, and embedded color profiles are normalized to sRGB.

## Quick start

1. **Open an image.** Use the file picker or drop a file onto the canvas.
2. **Choose the image type.** Select **Document / page** for page-boundary suggestions;
   **General photo** does not propose perspective warps.
3. **Review alignment.** Apply a suggestion or set rotation manually. Adjust corners
   on the original image, then choose **Done adjusting** to review the result.
4. **Refine the image.** Draw a crop, adjust cleanup, or select the pixel-art preset.
5. **Compare and export.** Use **View original**, then export with a new filename.

## Optional AI upscaling

Geometry, cleanup, and export work without an AI model. To use AI 2x, open the
**Upscale** section and explicitly download or import the approved model. Files
are checksum-verified before use; model weights are not bundled with the app.

AI runs only when you export, or when you choose **Try AI on the middle of this view**
to check one small square first. The input can be up to **6 megapixels** after geometry
and crop. It runs on the processor and is slow: about 8 minutes per megapixel on a
Ryzen 7 5700X. The app shows an estimate before you export, and you can cancel between
tiles. AI can change fine detail, so review the result.

For a source installation, first install the optional runtime:

```powershell
.venv\Scripts\python -m pip install -r requirements/ai.txt
```

See [model provenance and licensing](docs/model-licenses.md) for the pinned artifact
and inference contract.

## Privacy and image handling

- No account, image uploads, or application telemetry.
- Images and edit recipes are not persistently cached.
- Model downloads are explicit and do not upload your image.
- Original files and existing output files are never overwritten.
- Exports embed sRGB and remove source EXIF/location metadata.

## Current limits

Editing uses **8-bit sRGB**. Multi-frame images load the first frame/page with a
warning. Inputs are limited to 40 MP / 256 MiB; render-memory guards can reject
smaller images when an edit requires too much allocation.

Automatic detection is heuristic and can decline to suggest a correction. It has been
measured on generated scenes, not on a broad set of real photos. Page shape is an
estimate when a page is tilted in one direction only and the photo has no lens data;
the app says so, and you can choose the shape yourself. A fitted preview approximates
cleanup; use **100%** to judge noise and sharpness. Atomic exports
need hard-link support, normally NTFS. Native processing may finish its current
stage before cancellation takes effect.

## Keyboard and canvas controls

| Control | Action |
|---|---|
| `Ctrl+O` | Open an image |
| `Ctrl+L` | Apply the current geometry suggestion |
| `Ctrl+Z` / `Ctrl+Shift+Z` | Undo / redo |
| `Ctrl+Shift+S` | Export |
| Hold `Space` over the canvas | Temporarily view the original |
| Mouse wheel / drag | Zoom / pan outside selection modes |
| Arrow keys on a focused corner | Nudge the corner; hold `Shift` for a larger step |

**100%** means one screen pixel per exported pixel. When you zoom in past the
1400-pixel preview, the visible part is rendered from the full-size image.

## Development

Use **64-bit Python 3.12** on Windows. Development and CI currently use 3.12.10.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements/dev.txt
.venv\Scripts\python -m pip install --no-deps --no-build-isolation -e .
.venv\Scripts\python -m framefix
```

Run the checks:

```powershell
.venv\Scripts\python -m ruff check src tests scripts
.venv\Scripts\python -m ruff format --check src tests scripts
.venv\Scripts\python -m mypy src/framefix
.venv\Scripts\python -m pytest -q
```

Build a Windows application folder:

```powershell
./scripts/build_windows.ps1
```

The result is `dist/FrameFix/FrameFix.exe`. See the
[developer guide](docs/developer-setup.md) for packaging and verification details.

## Documentation

| Guide | Contents |
|---|---|
| [Image pipeline](docs/image-pipeline.md) | Coordinates, color, alpha, memory limits, and export contracts |
| [Architecture](docs/architecture.md) | Modules, background jobs, and non-destructive edit recipes |
| [Benchmarks](docs/benchmarks.md) | Measured performance, hardware, and test scope |
| [Model documentation](docs/model-licenses.md) | Model origin, checksum, license, and CPU inference limits |
| [Release process](docs/releases/README.md) | Build, package, and verify release assets |
| [Third-party notices](THIRD_PARTY_NOTICES.md) | Dependency licenses and corresponding sources |

## Contributing

Bug reports and focused contributions are welcome. Include your Windows version,
FrameFix version, steps to reproduce, and a shareable example when possible.
Avoid posting private images or personal information.

Read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting a change.

## License

FrameFix source is licensed under the [MIT License](LICENSE). Dependencies and
optional model weights retain their own licenses; see the
[third-party notices](THIRD_PARTY_NOTICES.md) and [model documentation](docs/model-licenses.md).
