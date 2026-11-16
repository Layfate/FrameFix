import numpy as np
import pytest

from framefix.domain import EditRecipe, ImageError, Limits
from framefix.imaging.geometry import geometry, suggest_crop


def test_rotation_90_is_counterclockwise():
    image = np.zeros((2, 3, 4), np.uint8)
    image[:, :, 3] = 255
    image[:, :, 0] = [[10, 20, 30], [40, 50, 60]]
    result = geometry(image, EditRecipe(rotation_degrees=90))
    np.testing.assert_array_equal(result, np.rot90(image))


def test_full_frame_perspective_preserves_dimensions():
    image = np.full((20, 30, 4), 255, np.uint8)
    recipe = EditRecipe(corners=((0, 0), (1, 0), (1, 1), (0, 1)))
    assert geometry(image, recipe).shape == (20, 30, 4)


def test_known_rectangle_perspective_and_crop():
    image = np.zeros((11, 21, 4), np.uint8)
    image[2:9, 4:17] = [200, 80, 40, 255]
    result = geometry(image, EditRecipe(corners=((0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8))))
    assert result.shape == (7, 13, 4)
    np.testing.assert_array_equal(result[3, 6], [200, 80, 40, 255])


def test_crop_coordinates_are_after_rotation():
    image = np.full((4, 6, 4), 255, np.uint8)
    image[:2, :3, 0] = 0
    result = geometry(image, EditRecipe(rotation_degrees=90, crop=(0, 0.5, 0.5, 0.5)))
    assert result.shape == (3, 2, 4)
    assert np.all(result[:, :, 0] == 0)


def test_transparent_hidden_color_does_not_bleed_into_warp():
    image = np.zeros((30, 30, 4), np.uint8)
    image[:, :, 0] = 255  # invisible red surrounding an opaque white square
    image[8:22, 8:22] = 255
    result = geometry(image, EditRecipe(rotation_degrees=17))
    visible = result[:, :, 3] > 5
    assert np.max(np.abs(result[visible, 0].astype(int) - result[visible, 1])) <= 1


def test_render_budget_checked_before_warp():
    image = np.full((100, 100, 4), 255, np.uint8)
    with pytest.raises(ImageError, match="budget"):
        geometry(image, EditRecipe(rotation_degrees=45), limits=Limits(max_render_bytes=100))


def test_suggested_crop_contains_only_valid_transformed_pixels():
    image = np.full((100, 140, 4), 255, np.uint8)
    rotated = geometry(image, EditRecipe(rotation_degrees=12))
    crop = suggest_crop(rotated)
    assert crop is not None
    cropped = geometry(rotated, EditRecipe(crop=crop))
    assert np.all(cropped[:, :, 3] == 255)


def test_warp_application_allocations_fit_the_accepted_budget():
    import tracemalloc

    image = np.full((750, 1000, 4), 255, np.uint8)
    budget = 64 * 1024 * 1024
    tracemalloc.start()
    try:
        result = geometry(
            image, EditRecipe(rotation_degrees=7), limits=Limits(max_render_bytes=budget)
        )
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert result.size > 0
    # Input was allocated before tracing. This bounds predictable application-owned
    # buffers, not OpenCV's untraced native allocator or the whole process RSS.
    assert peak + image.nbytes <= budget
