import numpy as np
import pytest

from framefix.domain import CancellationToken, Cancelled, EditRecipe
from framefix.imaging.pipeline import render


def test_zero_strength_is_pixel_identical(make_document):
    rng = np.random.default_rng(7)
    pixels = rng.integers(0, 256, (20, 30, 4), dtype=np.uint8)
    document = make_document(pixels)
    result = render(document, EditRecipe())
    np.testing.assert_array_equal(result, pixels)
    assert not document.rgba.flags.writeable


def test_cleanup_changes_rgb_but_preserves_alpha(make_document):
    rng = np.random.default_rng(3)
    image = np.clip(100 + rng.normal(0, 12, (50, 60, 4)), 0, 255).astype(np.uint8)
    result = render(make_document(image), EditRecipe(denoise_strength=0.7))
    assert result[:, :, :3].std() < image[:, :, :3].std()
    np.testing.assert_array_equal(result[:, :, 3], image[:, :, 3])


def test_sharpening_strength_changes_edge_without_overflow(make_document):
    image = np.full((20, 20, 4), 255, np.uint8)
    image[:, :10, :3] = 80
    image[:, 10:, :3] = 160
    result = render(make_document(image), EditRecipe(sharpen_strength=0.8))
    assert result[10, 9, 0] < 80
    assert result[10, 10, 0] > 160


def test_pixel_art_rotation_introduces_no_intermediate_colors(make_document):
    image = np.full((20, 20, 4), 255, np.uint8)
    image[:, :10, :3] = 0
    result = render(make_document(image), EditRecipe(rotation_degrees=10, pixel_art=True))
    assert set(np.unique(result[:, :, :3])) <= {0, 255}


def test_preview_and_export_crop_select_same_region(make_document):
    image = np.full((200, 400, 4), 255, np.uint8)
    image[:, :200, :3] = [30, 80, 120]
    recipe = EditRecipe(rotation_degrees=90, crop=(0, 0.5, 1, 0.5))
    doc = make_document(image)
    preview = render(doc, recipe, max_edge=100)
    full = render(doc, recipe)
    assert preview.shape[:2] == (50, 50)
    assert full.shape[:2] == (200, 200)
    np.testing.assert_array_equal(preview[25, 25], full[100, 100])


def test_cancellation_prevents_result(make_document):
    token = CancellationToken()
    token.cancel()
    with pytest.raises(Cancelled):
        render(make_document(np.zeros((10, 10, 4))), EditRecipe(), token=token)
