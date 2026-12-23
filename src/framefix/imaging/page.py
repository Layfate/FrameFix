"""Find a page's four edges, score the evidence for each, then refine the corners.

Candidates come from contours and from straight lines, so a page is still found when
its outline is broken or one corner is outside the photo. Every candidate is judged
the same way: along all four sides there must be an edge, with a consistent change
from page to background across it.
"""

from __future__ import annotations

import itertools
import math
from typing import cast

import cv2
import numpy as np
from numpy.typing import NDArray

from framefix.domain import (
    CORNER_MARGIN,
    CancellationToken,
    Pixels,
    Quad,
    ValidationError,
    validate_quad,
)

Floats = NDArray[np.float64]
WORKING_EDGE = 1000
REFINE_EDGE = 2000
MAX_LINES = 24
MAX_CANDIDATES = 3000
SAMPLES = 40
SHEET_TOLERANCE = 14.0  # Lab distance that still counts as the same paper


def find_page(image: Pixels, *, token: CancellationToken) -> tuple[Quad | None, float]:
    """Return normalized TL/TR/BR/BL corners and a 0..0.99 confidence indicator."""
    height, width = image.shape[:2]
    if min(width, height) < 30:
        return None, 0.0
    working = shrink(image, WORKING_EDGE)
    # Transparent borders must not look like a page edge.
    colors = working[:, :, :3].copy()
    colors[working[:, :, 3] < 128] = 127
    lab = _without_text(colors)
    edges = color_edges(lab)
    token.check()
    quads = np.concatenate([_contour_quads(colors, lab, edges), _line_quads(edges)])
    quads = _plausible(quads, colors.shape[1], colors.shape[0])
    if not len(quads):
        return None, 0.0
    token.check()
    scores = _score(quads, lab, edges)
    area = _areas(quads) / (colors.shape[0] * colors.shape[1])
    # A page beats a picture printed on it when both outlines are equally clear.
    ranking = scores + 0.08 * np.minimum(area, 1)
    best = int(np.argmax(ranking))
    if _is_printed(quads[best], lab):
        around = _encloses(quads, quads[best]) & (area > 1.2 * area[best])
        if not around.any():
            return None, 0.0
        best = int(np.argmax(np.where(around, ranking, -1)))
    confidence = float(scores[best])
    if confidence < 0.4:
        return None, 0.0
    scale = np.array([(width - 1) / (colors.shape[1] - 1), (height - 1) / (colors.shape[0] - 1)])
    token.check()
    corners = _refine(image, quads[best] * scale)
    corners = _order(corners) / [width - 1, height - 1]
    quad = cast(Quad, tuple((float(x), float(y)) for x, y in corners))
    try:
        validate_quad(quad)
    except ValidationError:
        return None, 0.0
    return quad, min(0.99, confidence)


def shrink(image: Pixels, edge: int) -> Pixels:
    height, width = image.shape[:2]
    scale = min(1.0, edge / max(width, height))
    if scale == 1:
        return image
    size = (max(2, round(width * scale)), max(2, round(height * scale)))
    return cast(Pixels, cv2.resize(image, size, interpolation=cv2.INTER_AREA))


def smooth_lab(colors: Pixels) -> NDArray[np.float32]:
    lab = cv2.cvtColor(colors.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
    return cast(NDArray[np.float32], cv2.GaussianBlur(lab, (0, 0), 1.5))


def _without_text(colors: Pixels) -> NDArray[np.float32]:
    """Smooth Lab image with thin dark strokes closed, leaving large shapes."""
    size = max(5, round(max(colors.shape[:2]) * 0.015) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
    smooth = cv2.GaussianBlur(colors, (5, 5), 0)
    return smooth_lab(cast(Pixels, cv2.morphologyEx(smooth, cv2.MORPH_CLOSE, kernel)))


def color_edges(lab: NDArray[np.float32]) -> Pixels:
    """Canny on the strongest Lab channel, with thresholds set by the image's own noise."""
    dx = cv2.Sobel(lab, cv2.CV_32F, 1, 0)
    dy = cv2.Sobel(lab, cv2.CV_32F, 0, 1)
    strongest = np.argmax(dx * dx + dy * dy, axis=2)[:, :, None]
    x = np.take_along_axis(dx, strongest, 2)[:, :, 0]
    y = np.take_along_axis(dy, strongest, 2)[:, :, 0]
    high = max(6.0, 3.5 * float(np.median(np.hypot(x, y))))
    # Canny needs integers; keep a fraction of a level so faint edges survive.
    return cast(
        Pixels,
        cv2.Canny(
            np.clip(x * 16, -32000, 32000).astype(np.int16),
            np.clip(y * 16, -32000, 32000).astype(np.int16),
            high * 16 * 0.4,
            high * 16,
            L2gradient=True,
        ),
    )


def _contour_quads(colors: Pixels, lab: NDArray[np.float32], edges: Pixels) -> Floats:
    gray = cv2.cvtColor(colors, cv2.COLOR_RGB2GRAY)
    lightness = lab[:, :, 0]
    span = max(float(np.ptp(lightness)), 1e-6)
    light = ((lightness - lightness.min()) * (255 / span)).astype(np.uint8)
    _, mask = cv2.threshold(light, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    maps = [
        cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 50, 150),
        cv2.dilate(edges, np.ones((3, 3), np.uint8)),
        mask,
        cv2.bitwise_not(mask),
    ]
    quads = []
    smallest = 0.05 * gray.size
    for shape in maps:
        contours, _ = cv2.findContours(shape, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        large = [c for c in map(cv2.convexHull, contours) if cv2.contourArea(c) >= smallest]
        for contour in sorted(large, key=cv2.contourArea, reverse=True)[:20]:
            length = cv2.arcLength(contour, True)
            for tolerance in (0.015, 0.03, 0.05):
                polygon = cv2.approxPolyDP(contour, tolerance * length, True)
                if len(polygon) == 4:
                    quads.append(polygon[:, 0].astype(np.float64))
                    break
    return np.array(quads, np.float64).reshape(-1, 4, 2)


def _line_quads(edges: Pixels) -> Floats:
    """Quadrilaterals from every sensible pair of opposite lines."""
    height, width = edges.shape
    empty = np.empty((0, 4, 2), np.float64)
    segments = cv2.HoughLinesP(
        edges,
        1,
        np.pi / 720,
        threshold=40,
        minLineLength=int(min(width, height) * 0.12),
        maxLineGap=12,
    )
    if segments is None:
        return empty
    lines = _merge_lines(segments[:, 0].astype(np.float64), math.hypot(width, height))
    count = len(lines)
    if count < 4:
        return empty
    nx, ny, offset = lines.T
    # Intersection of n1.p = c1 and n2.p = c2 for every pair of lines.
    cross = np.outer(nx, ny) - np.outer(ny, nx)
    with np.errstate(divide="ignore", invalid="ignore"):
        x = (np.outer(offset, ny) - np.outer(ny, offset)) / cross
        y = (np.outer(nx, offset) - np.outer(offset, nx)) / cross
    points = np.stack([x, y], axis=2)
    parallel = math.sin(math.radians(35))
    opposite = [p for p in itertools.combinations(range(count), 2) if abs(cross[p]) < parallel]
    if len(opposite) < 2:
        return empty
    pairs = np.array(opposite)
    first, second = np.triu_indices(len(pairs), 1)
    a, b = pairs[first].T
    c, d = pairs[second].T
    corners = [abs(cross[a, c]), abs(cross[a, d]), abs(cross[b, c]), abs(cross[b, d])]
    keep = np.min(corners, axis=0) > math.sin(math.radians(40))
    a, b, c, d = a[keep], b[keep], c[keep], d[keep]
    quads = np.stack([points[a, c], points[a, d], points[b, d], points[b, c]], axis=1)
    quads = _plausible(quads, width, height)
    if len(quads) > MAX_CANDIDATES:
        near = (cv2.dilate(edges, np.ones((9, 9), np.uint8)) > 0).astype(np.float32)
        positions, _ = _side_samples(quads, 16)
        hits = np.nan_to_num(_lookup(near[:, :, None], positions)[..., 0])
        quads = quads[np.argsort(-hits.mean(axis=2).min(axis=1))[:MAX_CANDIDATES]]
    return quads


def _merge_lines(segments: Floats, reach: float) -> Floats:
    """Combine segments on the same line; return unit normals and offsets, longest first."""
    delta = segments[:, 2:] - segments[:, :2]
    lengths = np.hypot(delta[:, 0], delta[:, 1])
    normals = np.stack([-delta[:, 1], delta[:, 0]], axis=1) / lengths[:, None]
    offsets = (normals * (segments[:, 2:] + segments[:, :2]) / 2).sum(axis=1)
    ends = np.stack([segments[:, :2], segments[:, 2:]])
    remaining = np.ones(len(segments), bool)
    merged = []
    for index in np.argsort(-lengths):
        if not remaining[index]:
            continue
        aligned = abs(normals @ normals[index]) > math.cos(math.radians(2.5))
        distance = abs(ends @ normals[index] - offsets[index]).max(axis=0)
        group = remaining & aligned & (distance < reach * 0.006)
        remaining &= ~group
        merged.append((*normals[index], offsets[index], lengths[group].sum()))
    ranked = sorted(merged, key=lambda line: -line[3])[:MAX_LINES]
    return np.array(ranked, np.float64)[:, :3]


def _clockwise(quads: Floats) -> Floats:
    delta = quads - quads.mean(axis=1, keepdims=True)
    order = np.argsort(np.arctan2(delta[..., 1], delta[..., 0]), axis=1)
    return np.take_along_axis(quads, order[:, :, None], axis=1)


def _order(points: Floats) -> Floats:
    """Clockwise corners starting from the one nearest the top left."""
    points = _clockwise(points[None])[0]
    return np.roll(points, -int(np.argmin(points.sum(axis=1))), axis=0)


def _areas(quads: Floats) -> Floats:
    following = np.roll(quads, -1, axis=1)
    cross = quads[..., 0] * following[..., 1] - quads[..., 1] * following[..., 0]
    return cast(Floats, abs(cross.sum(axis=1)) / 2)


def _corner_cosines(quads: Floats) -> Floats:
    a, b = np.roll(quads, 1, axis=1) - quads, np.roll(quads, -1, axis=1) - quads
    lengths = np.linalg.norm(a, axis=2) * np.linalg.norm(b, axis=2)
    return cast(Floats, abs((a * b).sum(axis=2)) / np.maximum(lengths, 1e-9))


def _plausible(quads: Floats, width: int, height: int) -> Floats:
    """Clockwise, convex quads of a sensible size with at most one corner out of frame."""
    size = np.array([width - 1, height - 1])
    margin = CORNER_MARGIN * 0.6 * size
    with np.errstate(invalid="ignore"):
        near = ((quads >= -margin) & (quads <= size + margin)).all(axis=(1, 2))
    quads = _clockwise(quads[near])
    sides = np.roll(quads, -1, axis=1) - quads
    following = np.roll(sides, -1, axis=1)
    convex = (sides[..., 0] * following[..., 1] - sides[..., 1] * following[..., 0] > 0).all(axis=1)
    lengths = np.linalg.norm(sides, axis=2)
    area = _areas(quads) / (width * height)
    outside = ((quads < -2) | (quads > size + 2)).any(axis=2).sum(axis=1)
    return quads[
        convex
        & (area >= 0.08)
        & (area <= 0.94)
        & (outside <= 1)
        & (lengths.min(axis=1) >= min(width, height) * 0.12)
        & (lengths.max(axis=1) <= lengths.min(axis=1) * 6)
        & (_corner_cosines(quads).max(axis=1) < 0.7)
    ]


def _side_samples(quads: Floats, count: int) -> tuple[Floats, Floats]:
    """Points along each side, away from the corners, and each side's inward normal."""
    following = np.roll(quads, -1, axis=1)
    steps = np.linspace(0.04, 0.96, count)[None, None, :, None]
    positions = quads[:, :, None] * (1 - steps) + following[:, :, None] * steps
    delta = following - quads
    normals = np.stack([-delta[..., 1], delta[..., 0]], axis=2)
    normals /= np.maximum(np.linalg.norm(delta, axis=2, keepdims=True), 1e-9)
    return positions, normals


def _lookup(values: NDArray[np.float32], positions: Floats) -> NDArray[np.float32]:
    """Nearest pixels at (x, y) positions; NaN outside the image."""
    height, width = values.shape[:2]
    x, y = np.rint(positions[..., 0]).astype(int), np.rint(positions[..., 1]).astype(int)
    outside = (x < 0) | (y < 0) | (x >= width) | (y >= height)
    found = values[np.clip(y, 0, height - 1), np.clip(x, 0, width - 1)]
    found[outside] = np.nan
    return found


def _score(quads: Floats, lab: NDArray[np.float32], edges: Pixels) -> Floats:
    positions, normals = _side_samples(quads, SAMPLES)
    offset = normals[:, :, None] * 6
    near = (cv2.dilate(edges, np.ones((9, 9), np.uint8)) > 0).astype(np.float32)
    on_edge = _lookup(near[:, :, None], positions)[..., 0]
    inside = _lookup(lab, positions + offset)
    step = inside - _lookup(lab, positions - offset)
    visible = np.isfinite(step[..., 0]) & np.isfinite(on_edge)
    seen = np.maximum(visible.sum(axis=2), 1)
    step = np.where(visible[..., None], step, 0)
    typical = step.sum(axis=2) / seen[..., None]
    contrast = np.linalg.norm(typical, axis=2)[..., None]
    along = (step * typical[:, :, None]).sum(axis=3) / np.maximum(contrast, 1e-6)
    # One side much fainter than the others is a line on the desk, not the page's edge.
    usual = np.median(contrast, axis=1, keepdims=True)
    consistent = along > np.maximum(np.maximum(1.5, 0.25 * contrast), 0.2 * usual)
    support = (visible & (on_edge > 0) & consistent).sum(axis=2) / seen
    support = np.where(visible.mean(axis=2) >= 0.6, support, 0)
    # Strong slant is possible, but usually means scene structure rather than a page.
    slant = np.maximum(_corner_cosines(quads).max(axis=1) - 0.35, 0)
    # A line printed on the page is not its edge: the paper carries on past the line's
    # ends, or the color changes the opposite way from the page's real edges.
    inside = np.where(visible[..., None], inside, np.nan).reshape(len(quads), -1, 3)
    paper = np.nan_to_num(np.nanmedian(inside, axis=1, keepdims=True))
    same = np.linalg.norm(np.nan_to_num(inside) - paper, axis=2).reshape(visible.shape) < 8
    continues = (visible & same & (np.linalg.norm(step, axis=3) < 3)).sum(axis=2) / seen
    opposed = ((typical * np.median(typical, axis=1, keepdims=True)).sum(axis=2) < 0).any(axis=1)
    overrun = (_overrun(quads, typical, lab, near) > 0.7).any(axis=1)
    doubt = slant + continues.max(axis=1) + 0.3 * opposed + 0.3 * overrun
    return cast(Floats, 0.6 * support.min(axis=1) + 0.4 * support.mean(axis=1) - doubt)


def _overrun(
    quads: Floats, typical: Floats, lab: NDArray[np.float32], near: NDArray[np.float32]
) -> Floats:
    """How clearly both neighbors of each side carry on past it; a page's edges stop."""
    ahead = np.roll(quads, -1, axis=1)
    steps = np.linspace(0.03, 0.12, 10)[None, None, :, None]
    _, normals = _side_samples(quads, 2)
    offset = normals[:, :, None] * 6

    def beyond(corner: Floats, direction: Floats) -> Floats:
        positions = corner[:, :, None] + direction[:, :, None] * steps
        step = _lookup(lab, positions + offset) - _lookup(lab, positions - offset)
        contrast = np.linalg.norm(typical, axis=2)[..., None]
        along = (step * typical[:, :, None]).sum(axis=3) / np.maximum(contrast, 1e-6)
        edge = _lookup(near[:, :, None], positions)[..., 0]
        # Comparisons with NaN, outside the photo, count as no evidence.
        return cast(Floats, ((edge > 0) & (along > 0.5 * contrast)).mean(axis=2))

    past_end = beyond(ahead, ahead - quads)
    past_start = beyond(quads, quads - ahead)
    # Side i sits between the end of side i-1 and the start of side i+1.
    return np.minimum(np.roll(past_end, 1, axis=1), np.roll(past_start, -1, axis=1))


def _is_printed(quad: Floats, lab: NDArray[np.float32]) -> bool:
    """Whether a box lies on a lighter sheet that has edges of its own.

    A desk usually runs out of the photo on most sides; a sheet of paper does not.
    """
    positions, normals = _side_samples(quad[None], SAMPLES)
    offset = normals[:, :, None] * 6
    around = _lookup(lab, positions - offset).reshape(-1, 3)
    around = around[np.isfinite(around[:, 0])]
    within = _lookup(lab, positions + offset).reshape(-1, 3)
    if not len(around):
        return False
    sheet = np.median(around, axis=0)
    if sheet[0] <= np.nanmedian(within[:, 0]):
        return False
    alike = np.linalg.norm(lab - sheet, axis=2) < SHEET_TOLERANCE
    if np.mean(np.linalg.norm(around - sheet, axis=1) < SHEET_TOLERANCE) < 0.75:
        return False
    _, labels = cv2.connectedComponents(alike.astype(np.uint8))
    beside = _lookup(labels[:, :, None].astype(np.float32), positions - offset).ravel()
    beside = beside[np.isfinite(beside) & (beside > 0)]
    region = labels == int(np.bincount(beside.astype(np.int64)).argmax())
    borders = (region[0], region[-1], region[:, 0], region[:, -1])
    return sum(float(border.mean()) > 0.05 for border in borders) <= 2


def _encloses(quads: Floats, inner: Floats) -> NDArray[np.bool_]:
    """Which clockwise quads contain every corner of another one."""
    sides = (np.roll(quads, -1, axis=1) - quads)[:, :, None]
    reach = inner[None, None] - quads[:, :, None]
    cross = sides[..., 0] * reach[..., 1] - sides[..., 1] * reach[..., 0]
    return cast(NDArray[np.bool_], (cross > 0).all(axis=(1, 2)))


def _refine(image: Pixels, corners: Floats) -> Floats:
    """Fit each side to the strongest color change near it, at higher resolution."""
    height, width = image.shape[:2]
    larger = shrink(image, REFINE_EDGE)
    limit = np.array([larger.shape[1] - 1, larger.shape[0] - 1])
    scale = limit / [width - 1, height - 1]
    quad = corners * scale
    reach = max(4, round(max(larger.shape[:2]) * 0.008))
    lab = cv2.cvtColor(larger[:, :, :3].astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
    lab = cv2.GaussianBlur(lab, (0, 0), max(1.0, reach / 8))
    positions, normals = _side_samples(quad[None], 120)
    offsets = np.arange(-reach, reach + 1)
    lines = []
    for points, normal in zip(positions[0], normals[0], strict=True):
        grid = points[:, None] + normal * offsets[None, :, None]
        visible = ((grid >= 0) & (grid <= limit)).all(axis=(1, 2))
        if visible.sum() < 20:
            return corners
        grid = grid[visible].astype(np.float32)
        profile = cv2.remap(lab, grid[..., 0], grid[..., 1], cv2.INTER_LINEAR)
        change = np.median(profile[:, -3:].mean(axis=1) - profile[:, :3].mean(axis=1), axis=0)
        signal = profile @ (change / max(float(np.linalg.norm(change)), 1e-6))
        slope = np.gradient(signal, axis=1)
        peak = np.clip(slope.argmax(axis=1), 1, len(offsets) - 2)
        rows = np.arange(len(peak))
        before, at, after = (slope[rows, peak + shift] for shift in (-1, 0, 1))
        curve = np.minimum(before - 2 * at + after, -1e-6)
        subpixel = np.clip(0.5 * (before - after) / curve, -1, 1)
        line = _robust_line(points[visible] + normal * (offsets[peak] + subpixel)[:, None])
        if line is None:
            return corners
        lines.append(line)
    refined = []
    for side in range(4):
        (n1, c1), (n2, c2) = lines[side - 1], lines[side]
        matrix = np.stack([n1, n2])
        if abs(np.linalg.det(matrix)) < 0.2:
            return corners
        refined.append(np.linalg.solve(matrix, [c1, c2]))
    result = np.array(refined)
    if np.linalg.norm(result - quad, axis=1).max() > reach * 2:
        return corners
    return cast(Floats, result / scale)


def _robust_line(points: Floats) -> tuple[Floats, float] | None:
    kept = points
    normal, offset = np.zeros(2), 0.0
    for _ in range(4):
        vx, vy, x, y = cv2.fitLine(kept.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        normal = np.array([-vy, vx], np.float64)
        offset = float(normal @ [x, y])
        distance = abs(points @ normal - offset)
        kept = points[distance <= max(1.0, 2.5 * float(np.median(distance)))]
        if len(kept) < 12:
            return None
    return normal, offset
