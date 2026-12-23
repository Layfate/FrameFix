"""Validated values shared by the UI and the Qt-independent image engine."""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

Pixels = NDArray[np.uint8]
Point = tuple[float, float]
Quad = tuple[Point, Point, Point, Point]
Crop = tuple[float, float, float, float]
Region = tuple[int, int, int, int]  # left, top, right, bottom in pixels

# A page corner can lie slightly outside the photo. This is a fraction of its side.
CORNER_MARGIN = 0.25
MAX_PAGE_RATIO = 10.0


class FrameFixError(Exception):
    """An actionable failure safe to display to the user."""


class ValidationError(FrameFixError, ValueError):
    pass


class ImageError(FrameFixError):
    pass


class Cancelled(FrameFixError):
    pass


class CancellationToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self.cancelled:
            raise Cancelled("Operation cancelled.")


@dataclass(frozen=True)
class Limits:
    max_source_pixels: int = 40_000_000
    max_file_bytes: int = 256 * 1024 * 1024
    max_render_bytes: int = 768 * 1024 * 1024
    max_dimension: int = 20_000

    def check_output(
        self,
        width: int,
        height: int,
        source_pixels: int = 0,
        *,
        warp: bool = False,
        held_pixels: int = 0,
    ) -> None:
        if width < 1 or height < 1 or max(width, height) > self.max_dimension:
            raise ImageError(
                "Output dimensions exceed the supported limit (20000 pixels per side)."
            )
        # Peak owned buffers: source RGBA + float premultiplication, float warp,
        # and output/alpha scratch. Cleanup has a different output-sized peak.
        required = width * height * 32 + source_pixels * 4
        if warp:
            required = max(required, source_pixels * 20 + width * height * 24)
        required += held_pixels * 4  # the rest of the open photo, loaded but not processed
        if required > self.max_render_bytes:
            raise ImageError(
                "This edit exceeds the 768 MiB render budget. Crop or use a smaller image."
            )


DEFAULT_LIMITS = Limits()


def validate_quad(corners: Quad) -> None:
    if len(corners) != 4 or any(len(p) != 2 for p in corners):
        raise ValidationError("Select exactly four corners in clockwise order.")
    low, high = -CORNER_MARGIN, 1 + CORNER_MARGIN
    if any(not math.isfinite(v) or not low <= v <= high for p in corners for v in p):
        raise ValidationError("Perspective corners must be inside or just outside the image.")
    crosses = []
    for i in range(4):
        a, b, c = corners[i], corners[(i + 1) % 4], corners[(i + 2) % 4]
        crosses.append((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]))
    if min(crosses) <= 0.0001:
        raise ValidationError("Corners must form a convex TL, TR, BR, BL quadrilateral.")


def turn_crop(crop: Crop, degrees: float) -> Crop | None:
    """The same content after an extra counterclockwise turn; None unless it is exact."""
    quarters = degrees / 90
    if abs(quarters - round(quarters)) > 1e-9:
        return None
    x, y, w, h = crop
    for _ in range(round(quarters) % 4):
        x, y, w, h = y, max(0.0, 1 - x - w), h, w
    return x, y, w, h


@dataclass(frozen=True)
class EditRecipe:
    rotation_degrees: float = 0.0
    corners: Quad | None = None
    page_ratio: float | None = None  # long side / short side; None works it out
    crop: Crop | None = None
    denoise_strength: float = 0.0
    sharpen_strength: float = 0.0
    pixel_art: bool = False
    upscale: bool = False

    def __post_init__(self) -> None:
        if not math.isfinite(self.rotation_degrees) or abs(self.rotation_degrees) > 180:
            raise ValidationError("Rotation must be between -180 and 180 degrees.")
        for value in (self.denoise_strength, self.sharpen_strength):
            if not math.isfinite(value) or not 0 <= value <= 1:
                raise ValidationError("Cleanup strengths must be between 0 and 1.")
        if self.corners is not None:
            validate_quad(self.corners)
        if self.page_ratio is not None and not 1 <= self.page_ratio <= MAX_PAGE_RATIO:
            raise ValidationError("Page shape must be between 1 and 10 (long side / short side).")
        if self.crop is not None:
            if len(self.crop) != 4 or any(not math.isfinite(v) for v in self.crop):
                raise ValidationError("Crop must contain four finite values.")
            x, y, w, h = self.crop
            if min(x, y) < 0 or min(w, h) <= 0 or x + w > 1.0000001 or y + h > 1.0000001:
                raise ValidationError(
                    "Crop must be a nonempty rectangle inside the transformed image."
                )
        if self.pixel_art and (self.denoise_strength or self.sharpen_strength or self.upscale):
            raise ValidationError("Pixel-art mode requires cleanup and AI upscaling to be off.")


@dataclass(frozen=True)
class ImageDocument:
    path: Path
    rgba: Pixels = field(repr=False, compare=False)
    source_hash: str
    icc_profile: bytes = field(default=b"", repr=False)
    warnings: tuple[str, ...] = ()
    source_format: str = ""
    lens_mm: float | None = None  # 35 mm equivalent focal length from the photo

    @property
    def width(self) -> int:
        return int(self.rgba.shape[1])

    @property
    def height(self) -> int:
        return int(self.rgba.shape[0])


@dataclass(frozen=True)
class GeometrySuggestion:
    angle_degrees: float = 0.0
    rotation_confidence: float = 0.0
    corners: Quad | None = None
    perspective_confidence: float = 0.0
    diagnostics: str = "No reliable geometry found. Adjust manually."

    def apply(self, recipe: EditRecipe, threshold: float = 0.8) -> EditRecipe:
        from dataclasses import replace

        # Perspective already straightens page edges; rotating it again would double-correct.
        if self.corners is not None and self.perspective_confidence >= threshold:
            return replace(recipe, corners=self.corners, rotation_degrees=0, crop=None)
        if self.rotation_confidence >= threshold:
            return replace(recipe, rotation_degrees=self.angle_degrees, crop=None)
        return recipe


class Upscaler(Protocol):
    def validate_size(self, width: int, height: int) -> None: ...

    def upscale(
        self,
        image: Pixels,
        token: CancellationToken,
        progress: Callable[[int, str], None] | None = None,
    ) -> Pixels: ...


class History:
    def __init__(self, limit: int = 100) -> None:
        self._limit = max(2, limit)
        self._items = [EditRecipe()]
        self._index = 0

    @property
    def current(self) -> EditRecipe:
        return self._items[self._index]

    @property
    def can_undo(self) -> bool:
        return self._index > 0

    @property
    def can_redo(self) -> bool:
        return self._index + 1 < len(self._items)

    def commit(self, recipe: EditRecipe) -> EditRecipe:
        if recipe != self.current:
            self._items = self._items[: self._index + 1] + [recipe]
            self._items = self._items[-self._limit :]
            self._index = len(self._items) - 1
        return self.current

    def undo(self) -> EditRecipe:
        self._index = max(0, self._index - 1)
        return self.current

    def redo(self) -> EditRecipe:
        self._index = min(len(self._items) - 1, self._index + 1)
        return self.current

    def reset(self) -> EditRecipe:
        return self.commit(EditRecipe())
