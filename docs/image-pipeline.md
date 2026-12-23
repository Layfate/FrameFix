# Image contracts

Supported decoders: Pillow PNG, JPEG, WebP, BMP and TIFF variants. Animated
PNG/WebP and multipage TIFF load the first frame/page with a visible warning.
GIF, RAW and arbitrary Pillow plugins are unsupported.

Loading bounds encoded data to 256 MiB and checks a 40 MP ceiling before decoding.
EXIF orientation is applied once. Embedded ICC color is converted to sRGB; invalid
profiles fail clearly. Unprofiled CMYK conversion warns. Integer high-bit-depth
grayscale maps 0..65535 to 0..255; floating grayscale clips 0..1. Some multichannel
16-bit Pillow decoders expose already-converted RGB: full-fidelity 16-bit editing
is unsupported. The editor operates on uint8 RGBA. Source files are never written.

Order: perspective → expanded rotation → crop → denoise → sharpen → optional AI.
Perspective/rotation share one cubic, premultiplied-alpha resampling. Pixel-art
mode uses nearest neighbor with cleanup/AI off. Zero settings preserve pixels.

Corners divide oriented-source coordinates by width-1 / height-1, in TL/TR/BR/BL
order. They must be finite, clockwise, convex and at most 25% of a side outside the
source, because a page corner can be just out of frame. Crop is
normalized x/y/width/height in the resulting canvas, rounded to pixel edges.
Analysis finds a page at 1000 pixels on the long edge and refines its corners at 2000.
Previews are capped at 1400. Scale rounding can produce one-pixel differences.

A corrected page gets its real proportions from its four corners (Zhang and He, 2007).
When it is tilted about one axis only, the corners do not reveal the lens, so EXIF
focal length is used, or else a typical 27 mm phone lens, and the result is labeled an
estimate. The foreshortened side is enlarged; the other side is never shrunk.

Denoising averages similar patches for brightness (non-local means) and smooths color
along brightness edges. It works in strips, so it can be cancelled, without seams.
Cleanup is weakened and shrunk to match the preview's scale; this approximates the
export. A region render (`render(..., region=...)`) is not an approximation: it runs
the export's own steps on part of the image and supplies the 100% view.

AI 2x runs on 128-pixel tiles that share at least 16 pixels with each neighbor, and
each seam is cut in the middle of that overlap. On two sample photos, tiled output
differed from one pass by at most 4 of 255 levels.

A 768 MiB allocation estimate and 20,000-pixel side ceiling guard rendering. This
conservative estimate can reject inputs below 40 MP; it is not a measured hard
bound on native-library memory. Cancellation takes effect between native calls.
The warp estimate accounts separately for source premultiplication and output
buffers. Cleanup excludes hidden RGB from its blur neighborhoods and preserves alpha.

PNG retains alpha losslessly. WebP retains alpha at the chosen quality. JPEG
flattens onto the selected white/black/gray background. All exports embed sRGB and
strip EXIF, GPS, XMP and other source metadata.

Existing names, source paths and destination symlinks are refused. A temporary
sibling is encoded, flushed and decoded, then published by exclusive hard link.
This needs a filesystem supporting hard links, normally NTFS on Windows. There is
no unsafe replacement fallback on FAT/exFAT/network destinations; save to NTFS
and copy the finished image instead. A crash before publication can leave a hidden
`.framefix-*` sibling but never a partial final file. Normal cancellation cleans it.
