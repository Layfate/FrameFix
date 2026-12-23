"""Bounded first-frame decoding and one-time orientation/color normalization."""

from __future__ import annotations

import hashlib
import io
import warnings
from pathlib import Path

import numpy as np
from PIL import ExifTags, Image, ImageCms, ImageOps, UnidentifiedImageError

from framefix.domain import DEFAULT_LIMITS, CancellationToken, ImageDocument, ImageError, Limits

SUPPORTED = {"PNG", "JPEG", "WEBP", "BMP", "TIFF"}


def srgb_profile() -> bytes:
    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def _profile_input(image: Image.Image, space: str) -> Image.Image | None:
    """The image in the profile's own color type, or None when they do not match."""
    if space == "RGB":
        return None if image.mode in {"CMYK", "LAB"} else image.convert("RGB")
    if space == "GRAY":
        return image.convert("L") if image.mode in {"1", "L", "LA"} else None
    return image if image.mode == {"CMYK": "CMYK", "Lab": "LAB"}.get(space) else None


def _lens_mm(raw: Image.Image) -> float | None:
    """35 mm equivalent focal length, unless the photo was cropped after it was taken."""
    try:
        details = raw.getexif().get_ifd(ExifTags.IFD.Exif)
        lens = float(details.get(ExifTags.Base.FocalLengthIn35mmFilm, 0))
        recorded = [
            float(details.get(tag, 0))
            for tag in (ExifTags.Base.ExifImageWidth, ExifTags.Base.ExifImageHeight)
        ]
    except (TypeError, ValueError, ZeroDivisionError, OSError, SyntaxError):
        return None
    if min(recorded) > 0:
        shape = max(raw.size) / min(raw.size)
        if abs(max(recorded) / min(recorded) / shape - 1) > 0.02:
            return None
    return lens if 8 <= lens <= 400 else None


def load_image(
    path: Path, *, limits: Limits = DEFAULT_LIMITS, token: CancellationToken | None = None
) -> ImageDocument:
    token = token or CancellationToken()
    token.check()
    try:
        path = path.resolve(strict=True)
        if path.stat().st_size > limits.max_file_bytes:
            raise ImageError("Image exceeds the 256 MiB encoded file limit.")
        with path.open("rb") as handle:
            data = handle.read(limits.max_file_bytes + 1)
        if len(data) > limits.max_file_bytes:
            raise ImageError("Image exceeds the encoded file limit.")
        notes: list[str] = []
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as raw:
                if raw.format not in SUPPORTED:
                    raise ImageError("Unsupported image. Open PNG, JPEG, WebP, BMP or TIFF.")
                if raw.width * raw.height > limits.max_source_pixels:
                    raise ImageError("Image exceeds the 40 million pixel source limit.")
                if min(raw.size) < 1:
                    raise ImageError("Image has invalid dimensions.")
                source_format = raw.format
                if getattr(raw, "n_frames", 1) > 1:
                    notes.append("Only the first frame/page is loaded.")
                raw.seek(0)
                profile = raw.info.get("icc_profile")
                lens_mm = _lens_mm(raw)
                image = ImageOps.exif_transpose(raw)
                token.check()
                if image.mode.startswith("I") or image.mode == "F":
                    array = np.asarray(image).astype(np.float64)
                    if not np.isfinite(array).all():
                        raise ImageError("Image contains non-finite pixel data.")
                    divisor = 1 if image.mode == "F" else 65535
                    if image.mode == "I" and array.max() <= 255:
                        divisor = 255
                    array = np.rint(np.clip(array / divisor, 0, 1) * 255).astype(np.uint8)
                    image = Image.fromarray(array)
                    notes.append("High-bit-depth input converted to 8-bit for editing.")
                alpha = image.convert("RGBA").getchannel("A")
                if profile:
                    try:
                        source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
                        base = _profile_input(image, source.profile.xcolor_space.strip())
                        if base is None:
                            notes.append(
                                "The color profile does not fit this image and was ignored."
                            )
                        else:
                            converted = ImageCms.profileToProfile(
                                base, source, ImageCms.createProfile("sRGB"), outputMode="RGB"
                            )
                            if converted is None:
                                raise ImageError("Color profile conversion produced no image.")
                            image = converted
                    except (ImageCms.PyCMSError, OSError, ValueError) as error:
                        raise ImageError(
                            "Cannot read or convert this image's color profile."
                        ) from error
                elif image.mode == "CMYK":
                    notes.append("CMYK image has no profile; converted using Pillow's default.")
                image = image.convert("RGBA")
                image.putalpha(alpha)
                rgba = np.array(image, dtype=np.uint8)
                rgba.setflags(write=False)
        token.check()
        return ImageDocument(
            path,
            rgba,
            hashlib.sha256(data).hexdigest(),
            srgb_profile(),
            tuple(notes),
            source_format,
            lens_mm,
        )
    except ImageError:
        raise
    except (
        OSError,
        ValueError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as error:
        raise ImageError(
            "Could not decode this image. Check the file and supported format."
        ) from error
