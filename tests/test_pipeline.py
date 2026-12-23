import numpy as np
import pytest

from framefix.domain import CancellationToken, Cancelled, EditRecipe, ImageError
from framefix.imaging.geometry import fit_preview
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


@pytest.mark.parametrize("noise,sharp", [(0, 0.2), (0.7, 0), (0.25, 0.2)])
@pytest.mark.parametrize("hidden", [(255, 0, 0, 0), (120, 80, 80, 0)])
def test_cleanup_visible_result_is_independent_of_hidden_rgb(make_document, noise, sharp, hidden):
    red = np.full((20, 20, 4), hidden, np.uint8)
    green = np.full((20, 20, 4), [hidden[1], hidden[0], hidden[2], 0], np.uint8)
    red[5:15, 5:15] = green[5:15, 5:15] = [100, 100, 100, 255]
    recipe = EditRecipe(denoise_strength=noise, sharpen_strength=sharp)
    result_red = render(make_document(red), recipe)
    result_green = render(make_document(green), recipe)
    visible = red[:, :, 3] > 0
    np.testing.assert_array_equal(result_red[visible], result_green[visible])
    np.testing.assert_allclose(result_red[visible, :3], 100, atol=1)
    np.testing.assert_array_equal(result_red[:, :, 3], red[:, :, 3])


def photo_like(width=900, height=640, noise=10):
    rng = np.random.default_rng(5)
    y, x = np.mgrid[0:height, 0:width]
    base = np.dstack([120 + 60 * np.sin(x / 40), 110 + 50 * np.cos(y / 30), 90 + (x + y) % 97])
    pixels = np.clip(base + rng.normal(0, noise, base.shape), 0, 255).astype(np.uint8)
    return np.dstack([pixels, np.full((height, width), 255, np.uint8)])


@pytest.mark.parametrize(
    "recipe",
    [
        EditRecipe(),
        EditRecipe(denoise_strength=0.4, sharpen_strength=0.5),
        EditRecipe(rotation_degrees=11, denoise_strength=0.4, sharpen_strength=0.5),
        EditRecipe(
            corners=((0.1, 0.05), (0.9, 0.12), (1.02, 0.97), (0.04, 0.9)),
            rotation_degrees=-4,
            crop=(0.1, 0.1, 0.75, 0.8),
            denoise_strength=0.3,
        ),
        EditRecipe(rotation_degrees=30, pixel_art=True),
    ],
)
def test_a_region_shows_the_same_pixels_as_the_export(make_document, recipe):
    document = make_document(photo_like())
    full = render(document, recipe)
    height, width = full.shape[:2]
    for left, top, right, bottom in (
        (0, 0, 90, 70),
        (width // 2, height // 2 - 150, width // 2 + 120, height // 2 + 140),
        (width - 60, height - 80, width, height),
    ):
        part = render(document, recipe, region=(left, top, right, bottom))
        expected = full[top:bottom, left:right].astype(int)
        # Sampling positions are rounded separately, so allow a rare tiny difference.
        assert part.shape == expected.shape
        difference = np.abs(part.astype(int) - expected)
        assert np.mean(difference) < 0.05
        assert np.mean(difference > 3) < 0.001


def test_a_region_outside_the_result_is_refused(make_document):
    document = make_document(photo_like(60, 40))
    for region in ((0, 0, 61, 40), (-1, 0, 10, 10), (5, 5, 5, 9)):
        with pytest.raises(ImageError, match="region"):
            render(document, EditRecipe(), region=region)


@pytest.mark.parametrize("noise,denoise,sharpen", [(8, 0.25, 0.2), (18, 0.6, 0), (8, 0, 0.8)])
def test_preview_shows_about_as_much_noise_as_the_export(make_document, noise, denoise, sharpen):
    rng = np.random.default_rng(9)
    flat = np.clip(128 + rng.normal(0, noise, (900, 1200, 3)), 0, 255).astype(np.uint8)
    document = make_document(np.dstack([flat, np.full((900, 1200), 255, np.uint8)]))
    recipe = EditRecipe(denoise_strength=denoise, sharpen_strength=sharpen)
    preview = render(document, recipe, max_edge=420)
    export = fit_preview(render(document, recipe), 420)
    ratio = preview[:, :, 1].std() / export[:, :, 1].std()
    assert 0.6 < ratio < 1.7


def test_denoising_is_seamless_across_strips(make_document):
    from framefix.imaging import enhancement

    pixels = photo_like(120, 600)
    whole = render(make_document(pixels), EditRecipe(denoise_strength=0.5))
    original, enhancement.STRIP = enhancement.STRIP, 10_000
    try:
        single = render(make_document(pixels), EditRecipe(denoise_strength=0.5))
    finally:
        enhancement.STRIP = original
    np.testing.assert_array_equal(whole, single)
