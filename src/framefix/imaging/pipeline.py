"""Shared, cancellable preview and full-resolution rendering."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from framefix.domain import (
    DEFAULT_LIMITS,
    CancellationToken,
    EditRecipe,
    ImageDocument,
    ImageError,
    Limits,
    Pixels,
    Region,
    Upscaler,
)
from framefix.imaging.enhancement import CLEANUP_REACH, cleanup
from framefix.imaging.geometry import fit_preview, geometry, output_dimensions

Progress = Callable[[int, str], None]


def render(
    document: ImageDocument,
    recipe: EditRecipe,
    *,
    max_edge: int | None = None,
    region: Region | None = None,
    token: CancellationToken | None = None,
    progress: Progress | None = None,
    upscaler: Upscaler | None = None,
    limits: Limits = DEFAULT_LIMITS,
) -> Pixels:
    """Render the whole result, a preview of it (``max_edge``) or one part of it (``region``).

    A region is left, top, right, bottom in full-size result pixels, before AI upscaling.
    It shows the same pixels as the full render at a fraction of the work.
    """
    token = token or CancellationToken()

    def stage(percent: int, label: str) -> None:
        token.check()
        if progress:
            progress(percent, label)

    stage(5, "Preparing image")
    full_width, full_height = output_dimensions(
        document.width, document.height, recipe, document.lens_mm
    )
    margins = (0, 0, 0, 0)
    if region is not None:
        left, top, right, bottom = region
        if max_edge is not None or not (
            0 <= left < right <= full_width and 0 <= top < bottom <= full_height
        ):
            raise ImageError("Choose a region inside the full-size result.")
        reach = CLEANUP_REACH if recipe.denoise_strength or recipe.sharpen_strength else 0
        padded = (
            max(0, left - reach),
            max(0, top - reach),
            min(full_width, right + reach),
            min(full_height, bottom + reach),
        )
        margins = left - padded[0], top - padded[1], right - padded[0], bottom - padded[1]
        full_width, full_height = right - left, bottom - top
        region = padded
    if recipe.upscale:
        if upscaler is None:
            raise ImageError(
                "AI 2× requires the optional runtime and verified model. Install them first."
            )
        upscaler.validate_size(full_width, full_height)
    image = document.rgba
    scale = 1.0
    if max_edge is not None:
        if max_edge < 1:
            raise ImageError("Preview size must be positive.")
        image = fit_preview(image, max_edge, nearest=recipe.pixel_art)
        scale = image.shape[1] / document.width
    stage(20, "Correcting geometry")
    image = geometry(image, recipe, region=region, lens_mm=document.lens_mm, limits=limits)
    stage(45, "Cleaning up")
    image = cleanup(image, recipe.denoise_strength, recipe.sharpen_strength, token, scale)
    if region is not None:
        image = np.ascontiguousarray(image[margins[1] : margins[3], margins[0] : margins[2]])
    stage(65, "Upscaling" if recipe.upscale else "Finishing")
    if recipe.upscale:
        assert upscaler is not None
        limits.check_output(image.shape[1] * 2, image.shape[0] * 2, image.shape[0] * image.shape[1])
        image = upscaler.upscale(
            image, token, lambda percent, label: stage(65 + round(percent * 0.35), label)
        )
    stage(100, "Ready")
    return image
