"""Alpha-aware cleanup with bounded float buffers.

``scale`` is the size of the pixels being cleaned relative to the export. Shrinking a
photo averages its noise away, so a preview needs weaker, smaller filters to show what
the export will look like.
"""

from __future__ import annotations

from typing import cast

import cv2
import numpy as np
from numpy.typing import NDArray

from framefix.domain import CancellationToken, Pixels

STRIP = 256  # rows cleaned between cancellation checks
DENOISE_REACH = 9  # half the search window plus half the patch
NOISE_FALLOFF = 0.6  # how fast noise fades as a photo shrinks; measured, 1 is ideal noise
CLEANUP_REACH = 24  # farthest pixel that can influence a cleaned one


def _normalized_blur(rgb: Pixels, alpha: NDArray[np.float32], sigma: float) -> Pixels:
    weighted = rgb.astype(np.float32)
    weighted *= alpha[:, :, None]
    blurred = cv2.GaussianBlur(weighted, (0, 0), sigma)
    del weighted
    weights = cv2.GaussianBlur(alpha, (0, 0), sigma)[:, :, None]
    np.divide(blurred, weights, out=blurred, where=weights > 1e-6)
    np.clip(blurred, 0, 255, out=blurred)
    np.rint(blurred, out=blurred)
    return blurred.astype(np.uint8)


def _odd(value: float) -> int:
    return max(3, 2 * round((value - 1) / 2) + 1)


def _denoise(rgb: Pixels, strength: float, scale: float, token: CancellationToken) -> Pixels:
    """Average similar patches for brightness; follow its edges when smoothing color."""
    patch, search, color_size = _odd(5 * scale), _odd(15 * scale), _odd(9 * scale)
    level = strength * scale**NOISE_FALLOFF
    output = np.empty_like(rgb)
    height = rgb.shape[0]
    for top in range(0, height, STRIP):
        token.check()
        bottom = min(height, top + STRIP)
        start, end = max(0, top - DENOISE_REACH), min(height, bottom + DENOISE_REACH)
        strip = cv2.cvtColor(rgb[start:end], cv2.COLOR_RGB2YCrCb)
        color = cv2.bilateralFilter(strip, color_size, 60 * level, 5 * scale)
        color[:, :, 0] = cv2.fastNlMeansDenoising(
            np.ascontiguousarray(strip[:, :, 0]), None, 16 * level, patch, search
        )
        cleaned = cv2.cvtColor(color, cv2.COLOR_YCrCb2RGB)
        output[top:bottom] = cleaned[top - start : bottom - start]
    return output


def cleanup(
    image: Pixels, noise: float, sharpness: float, token: CancellationToken, scale: float = 1.0
) -> Pixels:
    if not noise and not sharpness:
        return image
    output = image.copy()
    rgb = image[:, :, :3].copy()
    alpha: NDArray[np.float32] | None = None
    if not np.all(image[:, :, 3] == 255):
        alpha = image[:, :, 3].astype(np.float32)
        alpha /= 255
    if noise:
        if alpha is not None:
            # Extend visible colors into hidden pixels using normalized premultiplied
            # filtering before denoising. Hidden source RGB never participates.
            filled = _normalized_blur(rgb, alpha, 1.5)
            hidden = alpha == 0
            rgb[hidden] = filled[hidden]
            del filled
        rgb = _denoise(rgb, noise, scale, token)
    token.check()
    if sharpness:
        blur = (
            _normalized_blur(rgb, alpha, scale)
            if alpha is not None
            else cv2.GaussianBlur(rgb, (0, 0), scale)
        )
        amount = 1.5 * sharpness
        rgb = cast(Pixels, cv2.addWeighted(rgb, 1 + amount, blur, -amount, 0, dtype=cv2.CV_8U))
    output[:, :, :3] = rgb
    return output
