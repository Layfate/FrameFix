"""Shared, cancellable preview and full-resolution rendering."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

import cv2
import numpy as np

from framefix.domain import (
    DEFAULT_LIMITS,
    CancellationToken,
    EditRecipe,
    ImageDocument,
    ImageError,
    Limits,
    Pixels,
    Upscaler,
)
from framefix.imaging.geometry import fit_preview, geometry, output_dimensions

Progress = Callable[[int, str], None]


def render(
    document: ImageDocument,
    recipe: EditRecipe,
    *,
    max_edge: int | None = None,
    token: CancellationToken | None = None,
    progress: Progress | None = None,
    upscaler: Upscaler | None = None,
    limits: Limits = DEFAULT_LIMITS,
) -> Pixels:
    token = token or CancellationToken()

    def stage(percent: int, label: str) -> None:
        token.check()
        if progress:
            progress(percent, label)

    stage(5, "Preparing image")
    if recipe.upscale:
        if upscaler is None:
            raise ImageError(
                "AI 2× requires the optional runtime and verified model. Install them first."
            )
        full_width, full_height = output_dimensions(document.width, document.height, recipe)
        upscaler.validate_size(full_width, full_height)
    image = document.rgba
    if max_edge is not None:
        if max_edge < 1:
            raise ImageError("Preview size must be positive.")
        image = fit_preview(image, max_edge, nearest=recipe.pixel_art)
    stage(20, "Correcting geometry")
    image = geometry(image, recipe, limits=limits)
    stage(45, "Cleaning up")
    if recipe.denoise_strength or recipe.sharpen_strength:
        image = image.copy()
        rgb = image[:, :, :3].copy()
        if recipe.denoise_strength:
            rgb = cast(Pixels, cv2.bilateralFilter(rgb, 7, 60 * recipe.denoise_strength, 5))
        token.check()
        if recipe.sharpen_strength:
            blur = cv2.GaussianBlur(rgb, (0, 0), 1.0)
            amount = 1.5 * recipe.sharpen_strength
            rgb = np.clip(rgb.astype(np.float32) * (1 + amount) - blur * amount, 0, 255)
        image[:, :, :3] = np.rint(rgb).astype(np.uint8)
    stage(65, "Upscaling" if recipe.upscale else "Finishing")
    if recipe.upscale:
        assert upscaler is not None
        limits.check_output(image.shape[1] * 2, image.shape[0] * 2, image.shape[0] * image.shape[1])
        image = upscaler.upscale(image, token)
    stage(100, "Ready")
    return image
