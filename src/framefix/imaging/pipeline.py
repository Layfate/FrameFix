"""Shared, cancellable preview and full-resolution rendering."""

from __future__ import annotations

from collections.abc import Callable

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
from framefix.imaging.enhancement import cleanup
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
        full_width, full_height = output_dimensions(
            document.width, document.height, recipe, document.lens_mm
        )
        upscaler.validate_size(full_width, full_height)
    image = document.rgba
    if max_edge is not None:
        if max_edge < 1:
            raise ImageError("Preview size must be positive.")
        image = fit_preview(image, max_edge, nearest=recipe.pixel_art)
    stage(20, "Correcting geometry")
    image = geometry(image, recipe, lens_mm=document.lens_mm, limits=limits)
    stage(45, "Cleaning up")
    image = cleanup(image, recipe.denoise_strength, recipe.sharpen_strength, token)
    stage(65, "Upscaling" if recipe.upscale else "Finishing")
    if recipe.upscale:
        assert upscaler is not None
        limits.check_output(image.shape[1] * 2, image.shape[0] * 2, image.shape[0] * image.shape[1])
        image = upscaler.upscale(image, token)
    stage(100, "Ready")
    return image
