import cv2
import numpy as np
import pytest

from framefix.domain import EditRecipe
from framefix.imaging.detection import analyze


def test_blank_input_abstains(make_document):
    result = analyze(make_document(np.full((300, 400, 4), 255, np.uint8)), "photo")
    assert result.rotation_confidence < 0.8
    assert result.corners is None
    assert result.apply(EditRecipe()) == EditRecipe()


@pytest.mark.parametrize("angle", [-12, -6, 5, 13])
def test_known_document_skew_is_recovered(make_document, angle):
    image = np.full((600, 800, 4), 255, np.uint8)
    for y in range(100, 500, 28):
        cv2.line(image, (130, y), (650, y), (0, 0, 0, 255), 3)
    matrix = cv2.getRotationMatrix2D((400, 300), angle, 1)
    tilted = cv2.warpAffine(image, matrix, (800, 600), borderValue=(255, 255, 255, 255))
    result = analyze(make_document(tilted), "document")
    assert result.angle_degrees == pytest.approx(-angle, abs=0.5)
    assert result.rotation_confidence >= 0.8


def test_document_quad_only_in_document_mode(make_document):
    image = np.full((500, 600, 4), (25, 25, 25, 255), np.uint8)
    points = np.array([[90, 70], [510, 100], [480, 430], [70, 400]], np.int32)
    cv2.fillConvexPoly(image, points, (240, 240, 240, 255))
    doc = make_document(image)
    result = analyze(doc, "document")
    assert result.perspective_confidence >= 0.8
    detected = np.array(result.corners) * [599, 499]
    assert np.linalg.norm(detected - points, axis=1).mean() <= 3
    assert analyze(doc, "photo").corners is None


def test_perspective_suggestion_does_not_double_rotate():
    from framefix.domain import GeometrySuggestion

    corners = ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))
    result = GeometrySuggestion(8, 0.9, corners, 0.95).apply(EditRecipe())
    assert result.corners == corners
    assert result.rotation_degrees == 0
