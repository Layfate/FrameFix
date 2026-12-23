"""Source-normalized perspective, expanded rotation and post-transform crop."""

from __future__ import annotations

from typing import cast

import cv2
import numpy as np
from PIL import Image

from framefix.domain import (
    DEFAULT_LIMITS,
    Crop,
    EditRecipe,
    ImageError,
    Limits,
    Pixels,
    Region,
)
from framefix.imaging.proportions import page_ratio


def resize(image: Pixels, width: int, height: int, *, nearest: bool = False) -> Pixels:
    # Pillow handles premultiplied alpha internally for non-nearest RGBA resizing.
    method = Image.Resampling.NEAREST if nearest else Image.Resampling.LANCZOS
    return np.array(Image.fromarray(image).resize((width, height), method), dtype=np.uint8)


def fit_preview(image: Pixels, max_edge: int, *, nearest: bool = False) -> Pixels:
    height, width = image.shape[:2]
    scale = min(1.0, max_edge / max(width, height))
    if scale == 1:
        return image
    return resize(
        image, max(1, round(width * scale)), max(1, round(height * scale)), nearest=nearest
    )


def resolved_ratio(
    width: int, height: int, recipe: EditRecipe, lens_mm: float | None = None
) -> tuple[float, bool]:
    """Width / height of the corrected page, and whether it assumes a typical lens."""
    corners = np.array(recipe.corners, np.float64) * [width - 1, height - 1]
    ratio, assumed = page_ratio(corners, width, height, lens_mm)
    if recipe.page_ratio is None:
        return ratio, assumed
    return (recipe.page_ratio if ratio >= 1 else 1 / recipe.page_ratio), False


def transform_matrix(
    width: int, height: int, recipe: EditRecipe, lens_mm: float | None = None
) -> tuple[np.ndarray, int, int]:
    matrix = np.eye(3, dtype=np.float64)
    output_width, output_height = width, height
    if recipe.corners is not None:
        if min(width, height) < 2:
            raise ImageError("Perspective requires an image at least 2 pixels wide and high.")
        points = np.array(recipe.corners, np.float32) * [width - 1, height - 1]
        tl, tr, br, bl = points
        across = float(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
        down = float(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
        # Give the page its real shape by enlarging the foreshortened side, never by
        # discarding detail from the other one.
        ratio, _ = resolved_ratio(width, height, recipe, lens_mm)
        across, down = max(across, down * ratio), max(down, across / ratio)
        output_width, output_height = max(2, round(across) + 1), max(2, round(down) + 1)
        target = np.array(
            [
                [0, 0],
                [output_width - 1, 0],
                [output_width - 1, output_height - 1],
                [0, output_height - 1],
            ],
            dtype=np.float32,
        )
        matrix = np.asarray(
            cv2.getPerspectiveTransform(points.astype(np.float32), target), dtype=np.float64
        )
        if not np.isfinite(matrix).all() or abs(np.linalg.det(matrix)) < 1e-12:
            raise ImageError("Perspective corners produce an unstable transform.")
    if recipe.rotation_degrees:
        rotation = np.eye(3)
        rotation[:2] = cv2.getRotationMatrix2D(
            ((output_width - 1) / 2, (output_height - 1) / 2), recipe.rotation_degrees, 1
        )
        bounds = (
            np.array(
                [
                    [0, 0, 1],
                    [output_width - 1, 0, 1],
                    [output_width - 1, output_height - 1, 1],
                    [0, output_height - 1, 1],
                ]
            )
            @ rotation.T
        )
        minimum = bounds[:, :2].min(axis=0)
        maximum = bounds[:, :2].max(axis=0)
        output_width, output_height = np.ceil(maximum - minimum + 1 - 1e-8).astype(int)
        rotation[:2, 2] -= minimum
        matrix = rotation @ matrix
    return matrix, int(output_width), int(output_height)


def crop_bounds(width: int, height: int, crop: Crop) -> tuple[int, int, int, int]:
    x, y, w, h = crop
    left, top = min(round(x * width), width - 1), min(round(y * height), height - 1)
    right, bottom = max(left + 1, round((x + w) * width)), max(top + 1, round((y + h) * height))
    return left, top, right, bottom


def output_dimensions(
    width: int, height: int, recipe: EditRecipe, lens_mm: float | None = None
) -> tuple[int, int]:
    _, width, height = transform_matrix(width, height, recipe, lens_mm)
    if recipe.crop is not None:
        left, top, right, bottom = crop_bounds(width, height, recipe.crop)
        width, height = right - left, bottom - top
    return width, height


def _source_window(matrix: np.ndarray, window: Region, width: int, height: int) -> Region:
    """The part of the source that a window of the result is sampled from."""
    left, top, right, bottom = window
    outline = np.array([[left, top, 1], [right, top, 1], [right, bottom, 1], [left, bottom, 1]])
    points = outline @ np.linalg.inv(matrix).T
    depth = points[:, 2]
    if depth.min() * depth.max() <= 0:  # reaches the horizon; bounds are not meaningful
        return 0, 0, width, height
    points = points[:, :2] / depth[:, None]
    limit = np.array([width, height])
    # Cubic sampling reads two pixels past each position.
    low = np.clip(np.floor(points.min(axis=0)) - 3, 0, limit - 1).astype(int)
    high = np.clip(np.ceil(points.max(axis=0)) + 4, low + 1, limit).astype(int)
    return int(low[0]), int(low[1]), int(high[0]), int(high[1])


def geometry(
    image: Pixels,
    recipe: EditRecipe,
    *,
    region: Region | None = None,
    lens_mm: float | None = None,
    limits: Limits = DEFAULT_LIMITS,
) -> Pixels:
    """Apply the recipe's geometry; ``region`` limits the work to part of the result."""
    height, width = image.shape[:2]
    matrix, canvas_width, canvas_height = transform_matrix(width, height, recipe, lens_mm)
    needs_warp = not np.allclose(matrix, np.eye(3), atol=1e-9)
    window: Region = (0, 0, canvas_width, canvas_height)
    if recipe.crop is not None:
        window = crop_bounds(canvas_width, canvas_height, recipe.crop)
    if region is not None:
        x, y = window[:2]
        window = region[0] + x, region[1] + y, region[2] + x, region[3] + y
    left, top, right, bottom = window
    output_width, output_height = right - left, bottom - top
    if needs_warp:
        x0, y0, x1, y1 = _source_window(matrix, window, width, height)
        used = (x1 - x0) * (y1 - y0)
        limits.check_output(
            output_width, output_height, used, warp=True, held_pixels=width * height - used
        )
        image = image[y0:y1, x0:x1]
        into_window = np.array([[1, 0, -left], [0, 1, -top], [0, 0, 1]], dtype=np.float64)
        from_source = np.array([[1, 0, x0], [0, 1, y0], [0, 0, 1]], dtype=np.float64)
        matrix = into_window @ matrix @ from_source
        if recipe.pixel_art:
            image = cast(
                Pixels,
                cv2.warpPerspective(
                    image, matrix, (output_width, output_height), flags=cv2.INTER_NEAREST
                ),
            )
        else:
            premult = image.astype(np.float32)
            premult[:, :, :3] *= premult[:, :, 3:4] / 255.0
            warped = cv2.warpPerspective(
                premult,
                matrix,
                (output_width, output_height),
                flags=cv2.INTER_CUBIC,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=(0, 0, 0, 0),
            )
            del premult
            alpha, rgb = warped[:, :, 3:4], warped[:, :, :3]
            np.clip(alpha, 0, 255, out=alpha)
            visible = alpha > 1e-5
            np.divide(rgb, alpha, out=rgb, where=visible)
            rgb *= 255
            rgb *= visible
            np.clip(warped, 0, 255, out=warped)
            np.rint(warped, out=warped)
            image = warped.astype(np.uint8)
    else:
        limits.check_output(output_width, output_height, width * height)
        image = image[top:bottom, left:right]
    return np.ascontiguousarray(image)


def suggest_crop(image: Pixels) -> Crop | None:
    """Largest axis-aligned fully opaque rectangle; never applied implicitly."""
    mask = image[:, :, 3] == 255
    height, width = mask.shape
    if mask.all():
        return None
    histogram = np.zeros(width + 1, dtype=int)
    best_area = 0
    best: tuple[int, int, int, int] | None = None
    for y, row in enumerate(mask):
        histogram[:width] = (histogram[:width] + 1) * row
        stack: list[int] = []
        for x in range(width + 1):
            while stack and histogram[stack[-1]] > histogram[x]:
                bar = stack.pop()
                left = stack[-1] + 1 if stack else 0
                h = int(histogram[bar])
                area = h * (x - left)
                if area > best_area:
                    best_area = area
                    best = (left, y - h + 1, x - left, h)
            stack.append(x)
    if best is None or best_area < width * height * 0.05:
        return None
    x, y, w, h = best
    return x / width, y / height, w / width, h / height
