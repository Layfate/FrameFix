# FrameFix desktop design

## Intent and authority

Build the offline Windows image editor described in the supplied FrameFix plan. The user's request is to improve that plan and implement it. The attachment supplies product requirements and suggestions; its embedded handoff, publishing instructions and GitHub issue suggestions are reference material, not separate authorization to publish or contact others.

The workspace was empty. Python 3.12 and a PySide6 Widgets desktop application are the implementation choices. No website, account, telemetry or automatic network access is needed.

## Approaches considered

1. Implement the document literally in milestone order. Simple to follow, but asynchronous jobs and coordinate contracts arrive too late and cause rework.
2. Build vertical slices around a shared renderer and bounded jobs. Chosen: import, edit, compare and export work together early; algorithms remain independent of Qt.
3. Wrap a web UI around Python. Adds an unnecessary browser/runtime boundary for a native offline desktop tool.

## Goals and limits

Deliver image loading, zoom/pan, rotation, confidence-scored document analysis, manual perspective corners, crop, cleanup, pixel-art preservation, recipe undo/redo, before/after, asynchronous processing, cancellation and source-safe exports. Supply optional checksum-verified 2x ONNX inference and explicit model installation. Geometry works without inference dependencies or weights.

Ship runnable source, tests, Windows build scripts, locked dependencies, CI and documentation. A locally built executable can be smoke-tested on this machine; a clean Windows VM, code signing, external publication and a public release are subsequent release gates, never claimed as completed here.

## Correctness decisions

- Source images are owned read-only RGBA uint8 arrays in sRGB, with retained source fingerprint and immutable file identity. EXIF orientation is applied once. Embedded ICC profiles are converted to sRGB; invalid profiles fail clearly. Other EXIF, including GPS, is stripped on export. Animated and multipage inputs use the first frame with a visible warning. High-bit-depth data is converted explicitly to 8-bit with a warning; full 16-bit editing is later work.
- Recipes are frozen, validated values. Perspective corners use normalized source coordinates in TL/TR/BR/BL order. Rotation is counterclockwise and follows perspective; crop uses normalized coordinates in that resulting canvas. An explicit UI mode shows the source for perspective selection and the uncropped transformed image for crop selection. These conventions remove ambiguity from preview scaling.
- Geometry is evaluated from the source every time. Compose perspective and expanded-canvas rotation into one matrix and resample once. Crop follows geometry, then denoise/sharpen, then optional upscaling. Alpha is premultiplied during resampling and unpremultiplied afterward to prevent colored fringes. Pixel-art mode uses nearest-neighbor and disables smoothing presets.
- Preview and export call the same renderer. Previews cap the source long edge at 1400 pixels. Analysis caps it at 1000. Normalized coordinates preserve geometry across resolutions; output rounding can differ by a pixel at preview scale.
- Loader limit: 40 million pixels and 256 MiB encoded input. Render allocation estimate limit: 768 MiB, with an additional dimension cap of 20000 pixels. Inference has a separate model-specific pixel ceiling and bounded CPU threads. These are conservative guards, not a guarantee against native allocator exhaustion.
- Automation only proposes edits. Natural-photo mode abstains from perspective; document mode permits convex, sufficiently large quadrilaterals. Rotation needs consistent near-axis line evidence. Weak evidence leaves recipes unchanged. Confidence values are heuristic indicators until a real labeled corpus is available.
- Exports never overwrite existing files or source aliases. Encode into a temporary sibling, reopen and validate, then publish exclusively using a same-filesystem hard link; collisions fail safely. Cancellation before publication removes the temporary file. Publication is the commit point; cancellation afterward cannot retract a successful export.

## Work execution and history

Use one CPU worker with one pending latest request. New previews replace pending work and cancel active preview tokens. Every request has a monotonically increasing generation; stale results and errors are discarded. Loading, analysis, preview rendering, model installation and full-resolution export all run outside the UI thread. Export has its own immutable source/recipe snapshot; controls are disabled while export commits. Cancellation is cooperative between native operations. Closing waits asynchronously for the active operation rather than blocking the UI.

Undo/redo retains at most 100 recipes. It never stores rendered images. Slider changes debounce for 180 ms and coalesce into one edit. Reset is undoable. Replacing a source clears its history and invalidates outstanding jobs.

## Desktop layout

```text
FrameFix                       Open   Auto-fix   Undo Redo Reset   Export
-----------------------------------------------------------------------
                              | GEOMETRY: intent, angle, select corners
          Image canvas        | CROP: draw crop, keep all, suggest
      zoom / pan / compare    | CLEAN UP: noise, sharpness, presets
                              | UPSCALE: off / verified AI 2x
-----------------------------------------------------------------------
Source dimensions   Confidence / status   Progress / Cancel   Zoom
```

Use a quiet charcoal theme, clear text labels, keyboard shortcuts, a large empty-state drop zone and a source/result comparison toggle. Perspective handles are mouse-draggable and keyboard-nudgeable; numeric normalized coordinates offer an accessible alternative. No fake settings or nonfunctional controls.

## Optional model

Use a pinned Swin2SR classical 2x ONNX conversion when provenance, Apache-2.0 license and SHA-256 can be verified. It is a documented substitution for the original plan's suggested Real-ESRGAN family, whose ONNX export was not specified. Registry data fixes input/output names, RGB NCHW float32 [0,1], padding and exact 2x output. No arbitrary model path is executed. User imports the exact approved artifact or explicitly downloads it; no weights are committed or included in the application package. Alpha is resized separately. The size ceiling is visible before running inference. Test the real model separately from ordinary offline unit tests.

## Verification

Use synthetic fixtures with known geometry, transparent edges, EXIF orientation and color profiles. Test no-op pixel identity, invalid geometry, confidence abstention, composition, cancellation, generation ordering, bounded jobs, atomic collision safety, source immutability, JPEG alpha flattening, and decoded export dimensions. Qt tests exercise a real window, recipe controls, corner/crop editing and background jobs. CI runs Ruff, mypy and pytest on Python 3.12 Windows. Benchmarks record actual hardware and timings without claiming corpus-level accuracy or clean-machine release readiness.
