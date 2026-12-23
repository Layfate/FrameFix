"""Fast accuracy gate; run scripts/evaluate.py for the full measurement."""

import cv2
import evaluate
import numpy as np
import pytest

from framefix.imaging.detection import analyze


@pytest.mark.parametrize("name", evaluate.SCENES)
def test_generated_scenes_have_no_wrong_proposals(name):
    score = evaluate.evaluate_type(name, count=2, seed=1)
    assert score.wrong == 0
    assert score.found == score.scenes


def test_repeating_objects_are_not_mistaken_for_tilted_text(make_document):
    rng = np.random.default_rng(4)
    image = np.full((700, 900, 4), 200, np.uint8)
    image[:, :, 3] = 255
    for _ in range(60):
        start = rng.integers(0, 900, 2)
        cv2.line(image, start, start + rng.integers(-90, 90, 2), (60, 50, 40, 255), 5)
    result = analyze(make_document(image), "document")
    assert result.rotation_confidence < 0.8
    assert result.perspective_confidence < 0.8


def test_page_with_one_corner_outside_the_photo_gets_an_outside_corner(make_document):
    image = np.full((600, 800, 4), (60, 50, 40, 255), np.uint8)
    page = np.array([[250, 60], [600, 130], [500, 620], [160, 540]], np.int32)
    cv2.fillConvexPoly(image, page, (240, 240, 235, 255))
    result = analyze(make_document(image), "document")
    assert result.perspective_confidence >= 0.8
    found = np.array(result.corners) * [799, 599]
    np.testing.assert_allclose(found, page, atol=3)
    assert found[2, 1] > 599
