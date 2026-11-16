"""Alpha-aware cleanup with bounded float buffers."""

from __future__ import annotations

from typing import cast

import cv2
import numpy as np
from numpy.typing import NDArray

from framefix.domain import CancellationToken, Pixels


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


def cleanup(image: Pixels, noise: float, sharpness: float, token: CancellationToken) -> Pixels:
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
            # filtering before bilateral filtering. Hidden source RGB never participates.
            filled = _normalized_blur(rgb, alpha, 1.5)
            hidden = alpha == 0
            rgb[hidden] = filled[hidden]
            del filled
        rgb = cast(Pixels, cv2.bilateralFilter(rgb, 7, 60 * noise, 5))
    token.check()
    if sharpness:
        blur = (
            _normalized_blur(rgb, alpha, 1.0)
            if alpha is not None
            else cv2.GaussianBlur(rgb, (0, 0), 1.0)
        )
        amount = 1.5 * sharpness
        rgb = cast(Pixels, cv2.addWeighted(rgb, 1 + amount, blur, -amount, 0, dtype=cv2.CV_8U))
    output[:, :, :3] = rgb
    return output
