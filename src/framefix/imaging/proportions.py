"""The true shape of a flat page, worked out from its four corners in a photo.

A tilted page looks shorter than it is. With a pinhole camera whose optical center is
the middle of the image, the corners fix the page's real proportions once the focal
length is known (Zhang and He, "Whiteboard scanning and image enhancement", 2007).
The corners also give the focal length, except when a page is tilted about one axis
only; then the photo's own metadata or a typical phone lens has to supply it.
"""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import NDArray

Floats = NDArray[np.float64]
FULL_FRAME_DIAGONAL = math.hypot(36, 24)  # millimetres
TYPICAL_LENS = 27.0  # 35 mm equivalent of a phone's main camera
PLAUSIBLE_LENS = (13.0, 120.0)


def page_ratio(
    corners: Floats, width: int, height: int, lens_mm: float | None = None
) -> tuple[float, bool]:
    """Return width / height and whether it rests on the typical-lens assumption.

    ``corners`` are TL, TR, BR, BL pixels of an uncropped ``width`` x ``height`` image.
    """
    tl, tr, br, bl = np.column_stack(
        [corners - [(width - 1) / 2, (height - 1) / 2], np.ones(4)]
    ).astype(np.float64)
    across_measured = max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl))
    down_measured = max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr))
    measured = float(across_measured / down_measured)
    diagonal = np.cross(tl, br)
    k2 = float(diagonal @ bl) / float(np.cross(tr, br) @ bl)
    k3 = float(diagonal @ tr) / float(np.cross(bl, br) @ tr)
    # Page axes in camera space, up to the unknown focal length and a common scale.
    across, down = k2 * tr - tl, k3 * bl - tl
    pixels_per_mm = math.hypot(width, height) / FULL_FRAME_DIAGONAL
    focal, assumed = _focal(across, down, pixels_per_mm), False
    if focal is None:
        focal = (lens_mm or TYPICAL_LENS) * pixels_per_mm
        # Without visible convergence the lens does not matter.
        assumed = lens_mm is None and max(abs(across[2]), abs(down[2])) > 0.03
    inverse = np.array([1 / focal, 1 / focal, 1])
    ratio = float(np.linalg.norm(across * inverse) / np.linalg.norm(down * inverse))
    if not math.isfinite(ratio) or not 1 / 3 <= ratio / measured <= 3:
        return measured, True
    return ratio, assumed


def _focal(across: Floats, down: Floats, pixels_per_mm: float) -> float | None:
    """Focal length that makes the page's sides perpendicular, when well determined."""
    if min(abs(across[2]), abs(down[2])) < 0.03:
        return None
    squared = -float(across[:2] @ down[:2]) / float(across[2] * down[2])
    if squared <= 0:
        return None
    focal = math.sqrt(squared)
    low, high = PLAUSIBLE_LENS
    return focal if low <= focal / pixels_per_mm <= high else None
