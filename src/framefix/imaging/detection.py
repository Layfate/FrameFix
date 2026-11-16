"""Conservative line/contour proposals; analysis never mutates a recipe."""

from __future__ import annotations

import math

import cv2
import numpy as np

from framefix.domain import (
    CancellationToken,
    GeometrySuggestion,
    ImageDocument,
    Quad,
    ValidationError,
    validate_quad,
)
from framefix.imaging.geometry import fit_preview


def analyze(
    document: ImageDocument, intent: str = "photo", *, token: CancellationToken | None = None
) -> GeometrySuggestion:
    token = token or CancellationToken()
    token.check()
    if intent == "manual":
        return GeometrySuggestion(diagnostics="Manual mode: automatic geometry is off.")
    image = fit_preview(document.rgba, 1000)
    gray = cv2.cvtColor(image[:, :, :3], cv2.COLOR_RGB2GRAY)
    # Transparent borders must not become strong document/horizon edges.
    gray[image[:, :, 3] < 128] = 127
    height, width = gray.shape
    edge = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 50, 150)
    token.check()
    lines = cv2.HoughLinesP(
        edge,
        1,
        np.pi / 1800,
        threshold=40,
        minLineLength=max(30, int(min(width, height) * 0.2)),
        maxLineGap=15,
    )
    angles, weights = [], []
    if lines is not None:
        for x1, y1, x2, y2 in lines[:, 0]:
            angle = (math.degrees(math.atan2(float(y2 - y1), float(x2 - x1))) + 45) % 90 - 45
            if abs(angle) <= 15:
                angles.append(angle)
                weights.append(math.hypot(float(x2 - x1), float(y2 - y1)))
    angle, confidence = 0.0, 0.0
    if len(angles) >= 3:
        values, mass = np.asarray(angles), np.asarray(weights)
        order = np.argsort(values)
        middle = np.searchsorted(np.cumsum(mass[order]), mass.sum() / 2)
        median = values[order[middle]]
        consensus = np.abs(values - median) < 1.5
        angle = float(np.average(values[consensus], weights=mass[consensus]))
        confidence = float(
            min(0.99, mass[consensus].sum() / mass.sum() * min(1, len(values[consensus]) / 6))
        )
        if intent == "photo":
            # Broad scenes have many irrelevant edges; demand stronger agreement.
            confidence *= 0.9
    corners: Quad | None = None
    quad_confidence = 0.0
    if intent == "document" and min(width, height) >= 30:
        contours, _ = cv2.findContours(edge, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:30]:
            polygon = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
            if len(polygon) != 4 or not cv2.isContourConvex(polygon):
                continue
            area = abs(cv2.contourArea(polygon)) / (width * height)
            if not 0.15 <= area <= 0.94:
                continue
            points = polygon[:, 0].astype(np.float64)
            center = points.mean(axis=0)
            points = points[
                np.argsort(np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0]))
            ]
            points = np.roll(points, -int(np.argmin(points.sum(axis=1))), axis=0)
            normalized = points / [width - 1, height - 1]
            candidate: Quad = tuple(tuple(float(v) for v in p) for p in normalized)  # type: ignore[assignment]
            try:
                validate_quad(candidate)
            except ValidationError:
                continue
            lengths = [np.linalg.norm(points[(i + 1) % 4] - points[i]) for i in range(4)]
            if min(lengths) < min(width, height) * 0.12 or max(lengths) / min(lengths) > 6:
                continue
            cosines = []
            for i in range(4):
                a, b = points[(i - 1) % 4] - points[i], points[(i + 1) % 4] - points[i]
                cosines.append(abs(float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))))
            # Very acute shapes are usually scene structure, not a legible page.
            score = 0.65 + 0.25 * min(1, area / 0.5) - 0.25 * max(cosines)
            if score > quad_confidence:
                corners, quad_confidence = candidate, min(0.99, score)
    token.check()
    if quad_confidence >= 0.8:
        note = f"Document boundary proposed ({quad_confidence:.0%}). Review before applying."
    elif confidence >= 0.8:
        note = f"Rotation proposed: {angle:+.2f}° ({confidence:.0%}). Review before applying."
    else:
        note = "No reliable automatic correction. Adjust manually or choose Document mode."
    return GeometrySuggestion(angle, confidence, corners, quad_confidence, note)
