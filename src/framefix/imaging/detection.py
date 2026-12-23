"""Conservative line, text and page proposals; analysis never mutates a recipe."""

from __future__ import annotations

import math

import cv2
import numpy as np

from framefix.domain import CancellationToken, GeometrySuggestion, ImageDocument, Pixels
from framefix.imaging.page import WORKING_EDGE, Floats, color_edges, find_page, shrink, smooth_lab

LINE_LIMIT = 15.0  # degrees; larger tilts in a photo are usually intentional
TEXT_LIMIT = 45.0
ACCEPT = 0.8


def analyze(
    document: ImageDocument, intent: str = "photo", *, token: CancellationToken | None = None
) -> GeometrySuggestion:
    token = token or CancellationToken()
    token.check()
    if intent == "manual":
        return GeometrySuggestion(diagnostics="Manual mode: automatic geometry is off.")
    colors = _opaque_colors(document.rgba)
    angle, confidence = _line_angle(color_edges(smooth_lab(colors)))
    if intent == "photo":
        # Broad scenes have many irrelevant edges; demand stronger agreement.
        confidence *= 0.9
    token.check()
    corners, page_confidence = None, 0.0
    if intent == "document":
        if confidence < ACCEPT:
            text_angle, text_confidence = _text_angle(colors)
            if text_confidence > confidence:
                angle, confidence = text_angle, text_confidence
        token.check()
        corners, page_confidence = find_page(document.rgba, token=token)
    token.check()
    if page_confidence >= ACCEPT:
        note = f"Document boundary proposed ({page_confidence:.0%}). Review before applying."
    elif confidence >= ACCEPT:
        note = f"Rotation proposed: {angle:+.2f}° ({confidence:.0%}). Review before applying."
    elif intent == "document":
        note = "No reliable page or text found. Adjust the corners or rotation manually."
    else:
        note = "No reliable automatic correction. Adjust manually or choose Document mode."
    return GeometrySuggestion(angle, confidence, corners, page_confidence, note)


def _opaque_colors(rgba: Pixels) -> Pixels:
    image = shrink(rgba, WORKING_EDGE)
    colors = image[:, :, :3].copy()
    # Transparent borders must not become strong document/horizon edges.
    colors[image[:, :, 3] < 128] = 127
    return colors


def _line_angle(edges: Pixels) -> tuple[float, float]:
    """Length-weighted agreement among near-level and near-upright straight lines."""
    lines = cv2.HoughLinesP(
        edges,
        1,
        np.pi / 1800,
        threshold=40,
        minLineLength=max(30, int(min(edges.shape) * 0.2)),
        maxLineGap=15,
    )
    if lines is None:
        return 0.0, 0.0
    dx, dy = (lines[:, 0, 2:] - lines[:, 0, :2]).astype(np.float64).T
    angles = (np.degrees(np.arctan2(dy, dx)) + 45) % 90 - 45
    lengths = np.hypot(dx, dy)
    small = abs(angles) <= LINE_LIMIT
    angles, lengths = angles[small], lengths[small]
    if len(angles) < 3:
        return 0.0, 0.0
    order = np.argsort(angles)
    middle = np.searchsorted(np.cumsum(lengths[order]), lengths.sum() / 2)
    agree = abs(angles - angles[order[middle]]) < 1.5
    share = lengths[agree].sum() / lengths.sum()
    angle = float(np.average(angles[agree], weights=lengths[agree]))
    return angle, float(min(0.99, share * min(1, agree.sum() / 6)))


def _text_angle(colors: Pixels) -> tuple[float, float]:
    """Tilt at which dark strokes stack into the clearest rows of text."""
    gray = cv2.GaussianBlur(cv2.cvtColor(colors, cv2.COLOR_RGB2GRAY), (3, 3), 0)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    strokes = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, kernel)
    level, _ = cv2.threshold(strokes, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    y, x = np.nonzero(strokes > max(20.0, level))
    if len(x) < 500:
        return 0.0, 0.0
    if len(x) > 20_000:
        chosen = np.random.default_rng(0).choice(len(x), 20_000, replace=False)
        x, y = x[chosen], y[chosen]
    x, y = x - colors.shape[1] / 2, y - colors.shape[0] / 2
    angle, ratio = _clearest_rows(x, y)
    # Real text gives the same tilt everywhere; a pattern or a few objects do not.
    parts = [part for part in (x < 0, x >= 0, y < 0, y >= 0) if part.sum() >= 400]
    agree = sum(abs(_clearest_rows(x[part], y[part])[0] - angle) <= 1 for part in parts)
    if len(parts) < 2 or agree < len(parts) or abs(angle) > TEXT_LIMIT - 0.5:
        return 0.0, 0.0
    # Rows of text stand far above every other direction; clutter does not.
    return angle, float(np.clip(0.5 + 0.3 * (ratio - 1), 0, 0.95))


def _clearest_rows(x: Floats, y: Floats) -> tuple[float, float]:
    """The angle with the most distinct rows, and how far it beats other directions."""
    reach = float(np.hypot(x, y).max()) + 2

    def clarity(angle: float) -> float:
        radians = math.radians(angle)
        rows = y * math.cos(radians) - x * math.sin(radians) + reach
        counts = np.bincount((rows / 2).astype(int), minlength=int(reach) + 2).astype(np.float64)
        return float(np.square(np.diff(counts)).sum())

    coarse = np.arange(-TEXT_LIMIT, TEXT_LIMIT + 0.1, 0.5)
    scores = np.array([clarity(a) for a in coarse])
    best = float(coarse[scores.argmax()])
    fine = np.arange(best - 0.5, best + 0.51, 0.05)
    fine_scores = np.array([clarity(a) for a in fine])
    angle = float(fine[fine_scores.argmax()])
    away = scores[abs(coarse - angle) > 3]
    return angle, float(fine_scores.max()) / max(float(away.max()), 1e-6)
