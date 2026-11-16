# FrameFix — Implementation Plan

> **Project:** FrameFix  
> **Tagline:** Intelligent Image Alignment & Enhancement  
> **Type:** Free, open-source, offline-first desktop application  
> **Initial platform:** Windows 10/11 (Linux and macOS later)  
> **Proposed version:** v0.1.0 (MVP)  
> **Repository:** `framefix` (verify availability)  
> **Status:** Planning — no implementation has been performed

## 1. Product vision

FrameFix turns an imperfect image into a cleaner, straighter, more usable result without requiring advanced photo-editing skills. The first release will prioritize **geometric correctness** (rotation, skew, perspective) and **non-destructive enhancement** (denoising and optional upscaling).

### Primary user stories

1. As a user, I can drag in a tilted photo of a document and receive a straightened, perspective-corrected preview.
2. As a user, I can correct a rotated photograph without having FrameFix mistakenly turn it into a rectangle or crop important content.
3. As a user, I can fine-tune rotation, perspective corners, crop, and enhancement settings when automatic detection is uncertain.
4. As a user, I can remove some noise and upscale an image locally, compare it with the original, and export it in common formats.
5. As a user, I can cancel a long-running job without freezing the app or losing my source image.

### Non-goals for v0.1.0

- No generative inpainting, content-aware object removal, or background removal.
- No cloud processing, user accounts, or telemetry.
- No automatic correction of arbitrary perspective in all photographs; perspective correction is applied only with a reliable quadrilateral or manually selected corners.
- No claim that AI can restore details that were never captured.
- No complex Photoshop-style layer editor, RAW developer, mobile app, or plugin API.

## 2. Technology decisions

| Layer | Preferred choice | Notes |
|---|---|---|
| Language | Python 3.11+ | Pin an exact supported version during CI setup. |
| Desktop UI | PySide6 / Qt Widgets | Stable native desktop experience; dark theme. |
| Image I/O | Pillow + OpenCV | EXIF/ICC handling via Pillow, geometry via OpenCV. |
| Numerical processing | NumPy | Use typed float and uint8/uint16 paths intentionally. |
| Automatic straightening | OpenCV | Line detection/Hough, contour cues, confidence scoring. |
| Perspective correction | OpenCV | `getPerspectiveTransform`, `warpPerspective`. |
| Conventional enhancement | OpenCV | Denoise, contrast, white balance, controlled sharpening. |
| AI upscaling | Real-ESRGAN-compatible model via ONNX Runtime | Validate each model's license and export compatibility; do not assume all variants are drop-in. |
| AI inference | ONNX Runtime (CPU first) | Optional CUDA/DirectML execution provider; detect actual availability at runtime. |
| Packaging | PyInstaller | Windows builds; bundle redistributables lawfully. |
| Tests | pytest + pytest-qt | Unit, integration, UI smoke, and image regression tests. |
| Lint/types | Ruff + mypy | Enforce through CI. |
| CI/release | GitHub Actions | Automated verification and tagged releases. |

**Architecture principle:** Keep core algorithms independent from PySide6; UI should call use-case services rather than OpenCV or ONNX directly. Geometry must remain functional even when no AI model is installed.

## 3. Scope and priority

### P0 — Required for v0.1.0

- [ ] Open PNG, JPG/JPEG, WebP, BMP, TIFF (supported Pillow variants only).
- [ ] Drag-and-drop, file picker, image metadata, zoom/pan.
- [ ] Honor EXIF orientation; avoid repeated orientation correction.
- [ ] Detect/skew-correct line-based rotation with confidence estimate and safe fallback.
- [ ] Auto-detect document quadrilateral and apply perspective correction only when confident.
- [ ] Manual rotation angle, four-corner adjustment, and crop controls.
- [ ] Automatic crop proposal with visible preview; no silent removal of important content.
- [ ] Adjustable conventional denoising and mild sharpening.
- [ ] Optional **2× upscale** using a verified ONNX model, with CPU fallback.
- [ ] Before/after comparison, undo/reset, presets.
- [ ] Export PNG/JPEG/WebP with quality settings, metadata policy, and unique output naming.
- [ ] Off-UI-thread processing, progress reporting, cancellation, error messaging.
- [ ] Unit/integration tests, Windows package, setup docs, model license documentation.

### P1 — v0.2.0

- [ ] 4× upscale option and memory-bounded tiled inference.
- [ ] Batch processing with queue, per-file error handling, and output reports.
- [ ] Optional GPU execution-provider selection and acceleration diagnostics.
- [ ] Better detection profiles for screenshots, scanned pages, and natural photos.
- [ ] Optional automatic white balance and local contrast controls.
- [ ] Compare slider + synchronized split-view zoom.
- [ ] Full 16-bit source/export pipeline where supported; clear format conversion warnings.

### P2 — v0.3.0+

- [ ] Optional specialized deblurring/restoration model (license/performance evaluated separately).
- [ ] Preset management, custom profiles, and persisted edit recipes.
- [ ] Multi-page document support if a future user workflow demands it.
- [ ] Linux/macOS distributions and broader GPU backends.
- [ ] Optional CLI for batch/headless processing.
- [ ] Plugin API **only after** core interfaces stabilize.

## 4. Processing pipeline and guardrails

```text
Open image
  → decode + normalize EXIF orientation
  → retain original bytes and color profile; create preview
  → classify intent: document / general photo / screenshot / manual
  → estimate rotation and confidence
  → [if eligible] find quadrilateral and estimate perspective confidence
  → show proposed geometry to user (do not auto-apply weak guesses)
  → rotation → perspective → proposed crop
  → optional denoise / tonal adjustments / sharpening
  → optional AI upscale (2× initially)
  → compare with untouched original
  → export through a temp file then atomic replacement
```

### 4.1 Open and preprocess

- Correct EXIF orientation **once** in a clearly defined image-loading stage.
- Preserve original file immutably; maintain a separate edit recipe and preview buffer.
- Detect alpha, bit depth, ICC profile, source dimensions, megapixels, and estimated RAM cost.
- Load a downscaled analysis image for detection; apply geometry to the full-resolution original on export.
- Use a maximum pixel/byte threshold and warning rather than silently crashing on huge inputs.
- Provide explicit behavior for unsupported animated formats (first frame only, with a warning, or reject).

### 4.2 Rotation / deskew

Implement a confidence-scored estimator with multiple signals:

1. For documents: grayscale, contrast normalization, Canny edges, Hough line candidates, weighted near-horizontal/vertical line-angle aggregation.
2. For scanned text: optional text-line orientation estimator as a later fallback; v0.1.0 must not depend on OCR.
3. For natural photos: detect robust horizon-like lines when available; otherwise **return low confidence** instead of changing the image.
4. Normalize angular estimates; distinguish 90° orientation changes from small skew.
5. Report `{angle_degrees, confidence, detected_mode, diagnostics}`.

**Safety rule:** Apply automatic rotation only when above a configurable validated threshold. Otherwise keep the source orientation and expose manual angle controls. Avoid over-promising universal photo straightening.

### 4.3 Perspective correction

- Detect plausible document boundaries using contour extraction and polygon approximation.
- Score candidate quadrilaterals for edge strength, area coverage, convexity, approximate right angles, and stability.
- Allow manual four-point selection and draggable corner handles.
- Order corners consistently: top-left, top-right, bottom-right, bottom-left.
- Reject self-intersecting/degenerate quadrilaterals and unrealistic output dimensions.
- Compute the homography using OpenCV; use high-quality interpolation and explicit border handling.
- **Never** force-fit ordinary scenes to a document rectangle.

### 4.4 Crop and geometry composition

- Suggest a crop based on known valid transformed pixels, not a heuristic that removes content blindly.
- Expose crop handles and allow keeping transparent/solid-color borders.
- Record transformations in a recipe; consolidate warps where practical to avoid repeated resampling.
- Define whether crop coordinates are before/after rotation and perspective; test corner-case compositions.

### 4.5 Enhance and upscale

- Conventional pipeline: color-managed conversion → denoising (optional) → tone/color adjustments (optional) → restrained sharpening (optional).
- Show sharpening strength; prevent obvious halos and overshoot.
- AI upscaling is **opt-in** and never treated as a truth-preserving reconstruction.
- Create a model abstraction exposing model ID, expected channel/range/order, scale factor, required padding, output range, and supported providers.
- Validate ONNX file integrity with pinned SHA-256 checksums. Treat model files as untrusted; avoid loading pickle checkpoints in production.
- Use spatial tiling with overlap and blended stitching for large images in v0.2.0; first release can enforce a documented safe input-size ceiling.
- Alpha-channel handling must be defined: typically upscale RGB and alpha separately, then recombine; test edge fringes.
- Preserve color consistency across previews and exports; do not silently discard ICC data without warning.

### 4.6 Export

- Output formats: PNG, JPEG, WebP.
- JPEG exports convert transparency using a selected background color and never pretend alpha is preserved.
- Offer JPEG/WebP quality controls, output directory, overwrite policy, and filename suffix (e.g. `_framefix`).
- Render at source resolution or 2× if upscale enabled.
- Save to a temporary output in the same filesystem, validate, then atomically rename/move to final destination when possible.
- Source files stay untouched unless the user explicitly selects a destructive overwrite action (out of scope for MVP).
- Metadata policy: preserve safe color-related metadata and allow a default privacy-oriented removal of GPS/location metadata; document what is retained.

## 5. Suggested architecture

```text
framefix/
├── README.md
├── LICENSE
├── pyproject.toml
├── .github/
│   └── workflows/
│       ├── ci.yml
│       └── release.yml
├── docs/
│   ├── architecture.md
│   ├── image-pipeline.md
│   ├── model-licenses.md
│   ├── developer-setup.md
│   └── benchmarks.md
├── assets/
│   ├── icons/
│   └── themes/
├── models/
│   └── README.md              # no model binaries committed by default
├── src/framefix/
│   ├── __init__.py
│   ├── __main__.py
│   ├── app.py
│   ├── domain/
│   │   ├── types.py            # ImageInfo, EditRecipe, ProcessResult
│   │   ├── operations.py       # typed operations + validation
│   │   └── errors.py
│   ├── imaging/
│   │   ├── loader.py
│   │   ├── color.py
│   │   ├── orientation.py
│   │   ├── deskew.py
│   │   ├── quad_detection.py
│   │   ├── perspective.py
│   │   ├── crop.py
│   │   ├── enhancement.py
│   │   ├── pipeline.py
│   │   └── exporter.py
│   ├── inference/
│   │   ├── interface.py
│   │   ├── model_registry.py
│   │   ├── onnx_upscaler.py
│   │   └── providers.py
│   ├── services/
│   │   ├── project_service.py
│   │   ├── preview_service.py
│   │   ├── export_service.py
│   │   └── job_manager.py
│   ├── ui/
│   │   ├── main_window.py
│   │   ├── canvas.py
│   │   ├── corner_handles.py
│   │   ├── compare_view.py
│   │   ├── controls_panel.py
│   │   ├── export_dialog.py
│   │   └── workers.py
│   └── utils/
│       ├── config.py
│       └── logging.py
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── ui/
│   ├── fixtures/               # synthetic + permissively licensed samples
│   └── golden/                 # images + tolerances, not just hashes
└── scripts/
    ├── benchmark.py
    └── build_windows.ps1
```

### Important interfaces

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

@dataclass(frozen=True)
class GeometrySuggestion:
    angle_degrees: float | None
    rotation_confidence: float
    corners_xy: tuple[tuple[float, float], ...] | None
    perspective_confidence: float

@dataclass(frozen=True)
class EditRecipe:
    rotation_degrees: float = 0.0
    corners_xy: tuple[tuple[float, float], ...] | None = None
    crop_xywh: tuple[int, int, int, int] | None = None
    denoise_strength: float = 0.0
    sharpen_strength: float = 0.0
    upscale_model_id: str | None = None

class Upscaler(Protocol):
    def upscale(self, image, *, cancel_check=None): ...

class GeometryDetector(Protocol):
    def analyze(self, image) -> GeometrySuggestion: ...
```

The example defines contracts, not production-ready code. Introduce explicit coordinate-space types, input validation, and per-job cancellation semantics during implementation.

### Threading and state design

- UI thread handles only rendering and input; CPU/GPU work happens in a job executor.
- Use immutable `EditRecipe` snapshots and job-generation IDs to discard stale preview results.
- Debounce slider-driven previews; preview at reduced resolution, export at full resolution.
- Cancellation is cooperative and checked at major pipeline stages/tiles. ONNX calls may not be interruptible mid-inference; UI must remain responsive and state the limitation.
- Undo/redo operates on edit recipes (commands/state), not repeatedly encoded images.
- Add memory-budget checks and bounded job queues; avoid unlimited simultaneous inference.

## 6. Desktop UX specification

**Main window**

- **Top:** open image, auto-fix, undo/redo, reset, export, settings.
- **Left or center:** large canvas with fit/100% zoom, pan, rotate, and perspective handles.
- **Right:** collapsible sections — Geometry, Crop, Clean Up, Enhance, Upscale, Export.
- **Bottom:** analysis confidence, model availability, progress, image dimensions, zoom.
- **Compare:** hold-to-preview original, split slider, or side-by-side (start with one robust mode).

**User flow**

1. Drag image onto FrameFix.
2. FrameFix analyzes the reduced preview and displays a proposed correction.
3. High-confidence geometry can be selected with **Apply Auto-Fix**; low-confidence detection displays **Adjust manually**.
4. User tweaks angle/corners and optional denoise/upscale.
5. FrameFix renders the preview asynchronously.
6. User compares before/after and exports into a new file.

**Accessibility:** keyboard navigation, labeled controls, sensible shortcuts, non-color-only statuses, scalable UI, and high-contrast focus indicators.

## 7. Milestone-by-milestone implementation

### M0 — Repository and quality foundation

**Tasks**

- [ ] Initialize repository, MIT or Apache-2.0 license **after checking third-party compatibility**, contribution guide and code of conduct.
- [ ] Configure `pyproject.toml`, locked dependencies, `src/` packaging, Ruff, mypy, pytest, pre-commit.
- [ ] Add Windows CI for install, lint, types, and unit tests.
- [ ] Establish `docs/architecture.md` and architectural boundaries.
- [ ] Create sample images with known synthetic skew and perspective transforms.

**Exit criteria:** Clean checkout installs and runs tests on a supported Python version; CI passes.

### M1 — Reliable image loading and UI shell

**Tasks**

- [ ] Build Qt main window, canvas, drop zone, file dialog, zoom, and pan.
- [ ] Implement loading, metadata, EXIF orientation, ICC-aware preview handling.
- [ ] Preserve source bytes; introduce immutable edit recipe and reset action.
- [ ] Add friendly handling of corrupt, unsupported, enormous, or zero-size inputs.

**Exit criteria:** Supported images render correctly, sources are untouched, and malformed files fail without crashing.

### M2 — Auto alignment and manual geometry

**Tasks**

- [ ] Implement line-based angle estimator and confidence scoring.
- [ ] Detect document quadrilaterals; validate geometric plausibility.
- [ ] Add manual angle slider/input and draggable four-corner overlay.
- [ ] Implement perspective warp, crop suggestions, preview and undo/reset.
- [ ] Test no-change behavior when confidence is low.

**Exit criteria:** Synthetic deskew and perspective fixtures pass target error metrics; ordinary photos are not arbitrarily warped.

### M3 — Clean-up enhancements

**Tasks**

- [ ] Add strength-controlled denoising and sharpening.
- [ ] Add mild tonal/color adjustments only if needed for quality.
- [ ] Implement operation-order tests and editable presets.
- [ ] Compare outputs against reference images to prevent over-sharpening or clipping.

**Exit criteria:** Enhancements can be turned off; 0-strength settings do not alter pixel content unexpectedly.

### M4 — AI 2× upscaling

**Tasks**

- [ ] Choose one well-documented, commercially compatible ONNX upscaling model; verify weights and license individually.
- [ ] Implement model manifest (name, hash, license, scale, channels, input/output contract).
- [ ] Build model loading, local model directory, CPU ONNX inference.
- [ ] Add opt-in model download/import with checksum verification and offline mode behavior.
- [ ] Support cancellation around inference and actionable errors when memory runs out.
- [ ] Add provider diagnostics; GPU support remains optional in this milestone.

**Exit criteria:** Known inputs upscale to correct dimensions; output remains valid, and the app works without AI installed.

### M5 — Preview, export, and robustness

**Tasks**

- [ ] Implement responsive preview worker, debounce, stale-job result rejection.
- [ ] Implement before/after slider.
- [ ] Create export dialog with format, quality, naming, and destination settings.
- [ ] Add atomic-write strategy, disk-space/error handling, and a metadata policy.
- [ ] Complete progress/cancellation lifecycle and application logging without leaking source paths unnecessarily.

**Exit criteria:** No frozen UI in processing tests; output decodes and source remains intact after failures/cancel.

### M6 — Quality, performance, and release

**Tasks**

- [ ] Run unit, integration, UI smoke, regression, and benchmark suites.
- [ ] Test portrait/landscape documents, odd dimensions, alpha, grayscale, color profiles, and large inputs.
- [ ] Package Windows executable/installer; validate on a clean Windows VM.
- [ ] Add README, screenshots, model credits/license notices, privacy/security notes, release notes.
- [ ] Publish v0.1.0 tag and binaries **only after** passing release checklist.

**Exit criteria:** Reproducible build, passing tests, no known source corruption bugs, and clear installation instructions.

### M7 — v0.2.0 optimization pass

- [ ] Build tiled 2×/4× inference with overlap blending and deterministic stitching.
- [ ] Add batch queue, configurable concurrency, per-file output report.
- [ ] Enable and test optional CUDA/DirectML execution providers; always verify provider activation and fallback.
- [ ] Measure peak memory, time, and output differences across CPU/GPU.
- [ ] Extend feature set only after performance and geometry quality pass benchmarks.

## 8. Test plan and measurable acceptance criteria

| Area | Test method | Proposed initial acceptance target |
|---|---|---|
| Deskew accuracy | Synthetic rotated pages in a documented range, e.g. ±15° | Median absolute angle error ≤ 0.5° on clear, in-distribution pages. |
| Perspective | Synthetic quadrilaterals with known corners | Mean reprojection error ≤ 3 preview pixels for high-confidence fixtures. |
| Abstention | Natural images without reliable horizontal/quad cues | No destructive automatic warp when below confidence threshold. |
| Output size | Known-dimension 2× model input | Exact 2W × 2H pixels (subject to any documented model-specific size rule). |
| Image integrity | Decode all exported formats and compare metadata/color | No corrupt outputs; documented alpha and metadata handling. |
| UI responsiveness | Large supported image + slow inference | Main window remains interactive; stale preview results never replace newer ones. |
| Source safety | Cancel/error/export tests | Original image hash unchanged. |
| Memory | Large-image fixtures | Enforced documented ceiling; graceful failure instead of process crash. |
| Regressions | Golden images with numeric tolerances | No unreviewed change beyond approved per-test threshold. |
| Supply-chain safety | Hash-validated model manifest + locked dependencies | No model execution or installation from unverified sources by default. |

Targets are engineering goals, not achieved benchmark claims. Confirm feasibility with the fixture set, hardware, and selected models; tune confidence thresholds based on a labeled evaluation corpus rather than arbitrary constants.

### Suggested fixture categories

- Flat/scanned text pages, angled mobile photographs, receipts, posters.
- Natural landscape photographs with and without a clear horizon.
- Illustrations, pixel art, screenshots, dark/low-contrast images.
- Grayscale, transparent PNGs, high-bit-depth TIFFs, images with EXIF/ICC.
- Blank/near-blank images, heavily noisy input, degenerate geometries.
- Huge inputs, corrupt/truncated files, and Unicode file paths.

**Pixel art safeguard:** include a pixel-art or hard-edge preset using nearest-neighbor geometry where appropriate, avoiding AI smoothing that destroys intentional pixels. Default photo enhancement should not activate automatically for pixel art.

## 9. Privacy, security, and model licensing

- Default: local processing; no account, tracking, analytics, or upload.
- Any model download is user-visible and opt-in, with origin URL, size, SHA-256, and license information.
- Do not ship weights without verifying model code + weights licenses, redistribution terms, attributions, and potentially applicable usage limits.
- Use dependencies with pinned versions and a vulnerability review during release prep.
- Do not use Python pickle to load unknown model files; prefer validated ONNX weights.
- Treat images as untrusted input: reject invalid dimensions, bound memory allocation, handle decoder failures.
- Protect exports from path traversal, accidental overwrite, and misleading extensions.
- No telemetry or persistent image content caches by default; allow clearing temporary previews.

## 10. Benchmarks and optimization strategy

Measure separately:

1. Image decode and preview generation latency.
2. Rotation and quadrilateral detection (preview-resolution processing).
3. Full-resolution geometry execution.
4. Denoise/sharpen time.
5. AI inference (CPU versus optional providers).
6. Export/encode time and peak resident memory.

Record hardware, OS, input dimensions, megapixels, model ID/hash, provider, warmup state, median of repeated runs, and peak memory. Include visual quality comparisons alongside speed. Do **not** optimize speed by quietly disabling corrective operations or materially reducing output quality.

**Performance practices:** preview downsampling; result caching keyed by source fingerprint and edit recipe; bounded queues; array reuse where safe; avoid needless RGB↔BGR copies; optional tile-based inference; pipeline-level profiling before micro-optimizing.

## 11. GitHub issues / suggested build order

Create issues in this dependency order:

1. `[build] Setup packaging, lint, tests, and CI` — M0
2. `[ui] Build image canvas and import workflow` — M1
3. `[core] Add EXIF, ICC, alpha, and source-safe image loader` — M1
4. `[core] Implement deskew detection with confidence` — M2
5. `[core] Implement quad detection + perspective warp` — M2
6. `[ui] Add rotate/corners/crop and undo/reset` — M2
7. `[core] Add adjustable denoise and sharpening` — M3
8. `[ai] Define model registry and verified ONNX upscaler` — M4
9. `[app] Add background job executor and cancellation` — M4–M5
10. `[ui] Before/after preview and export dialog` — M5
11. `[qa] Build labeled fixtures and regression suite` — throughout
12. `[release] Package v0.1.0 on Windows` — M6
13. `[perf] Tiling and optional GPU providers` — M7
14. `[batch] Batch jobs and reports` — M7

## 12. Definition of done for v0.1.0

A release candidate is ready when:

- [ ] A new user can open, straighten, manually correct, denoise, optionally 2× upscale, compare, and export an image without reading developer docs.
- [ ] Geometry algorithms can refuse low-confidence automatic changes.
- [ ] Saving and cancellations never overwrite or corrupt the original image.
- [ ] The UI remains responsive during long operations.
- [ ] All required CI, regression, smoke, and packaging tests pass on the supported Windows version.
- [ ] The selected model and redistributable binaries have validated provenance, hashes, and license notices.
- [ ] AI is optional; geometry and standard enhancements work completely offline.
- [ ] The release includes installation directions, known limitations, and genuine before/after examples.

## 13. Developer handoff prompt

> Implement **FrameFix v0.1.0** according to `FRAMEFIX_IMPLEMENTATION_PLAN.md`. Use a clean Python `src/` architecture with PySide6 UI, Pillow/OpenCV image processing, and optional ONNX Runtime AI upscaling. Build M0–M6 in order; make geometry confidence-scored and non-destructive, keep the interface responsive, preserve source files, and add tests with every feature. Avoid placeholders and mock controls in the final release. Verify model licensing and checksums before distributing weights. Work in small reviewable commits and report completed milestones, test results, benchmark findings, and remaining risks.

---

**Key engineering decision:** Prioritize robust image alignment with a safe 'do nothing' fallback over aggressive, visually impressive but frequently wrong auto-correction. AI upscale is an enhancement layer, not a substitute for geometric accuracy.
